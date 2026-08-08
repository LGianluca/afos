from __future__ import annotations

import argparse
import codecs
import json
import math
import sys

from afos_api.rule_packs.approval_governance_models import (
    ActorKind,
    AutomatedReviewEvidenceV0,
    AutomatedReviewFinding,
    GovernanceRole,
    HumanApprovalAttestationV0,
)
from afos_api.rule_packs.approval_models import ApprovalDecision
from afos_api.rule_packs.candidate_models import PublicationCandidate
from afos_api.rule_packs.piemonte_publication_approval import (
    build_piemonte_automated_review_evidence,
    build_piemonte_final_review_packet,
    build_piemonte_human_approval_attestation,
    evaluate_piemonte_publication_approval,
    render_piemonte_human_verification_markdown,
)
from afos_api.rule_packs.piemonte_publication_approval_models import FinalReviewPacketV0
from afos_api.rule_packs.publication_policy_models import (
    PublicationPolicyEvaluation,
    PublicationPolicyV0,
)
from afos_api.rule_packs.publication_readiness_models import PublicationReadinessBundleV0
from afos_api.rule_packs.runner_models import TestRunReport

MAX_STDIN_BYTES = 1024 * 1024
STATIC_ERROR = "piemonte publication approval input error"


class _CliInputError(ValueError):
    pass


class _StaticArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise _CliInputError("invalid command line")


def _parser() -> argparse.ArgumentParser:
    parser = _StaticArgumentParser(
        prog="python -m afos_api.rule_packs.piemonte_publication_approval_cli"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    packet = commands.add_parser("packet")
    packet.add_argument("--packet-id", required=True)
    packet.add_argument("--prepared-at", required=True)
    packet.add_argument("--prepared-by", required=True)

    automated = commands.add_parser("automated-evidence")
    automated.add_argument("--evidence-id", required=True)
    automated.add_argument("--reviewer-id", required=True)
    automated.add_argument("--actor-kind", required=True)
    automated.add_argument("--system-id", required=True)
    automated.add_argument("--model-id")
    automated.add_argument("--assessment", required=True)
    automated.add_argument("--generated-at", required=True)

    human = commands.add_parser("human-attestation")
    human.add_argument("--attestation-id", required=True)
    human.add_argument("--actor-id", required=True)
    human.add_argument("--actor-kind", required=True)
    human.add_argument("--role", required=True)
    human.add_argument("--decision", required=True)
    human.add_argument("--attested-at", required=True)
    human.add_argument("--decision-record-id", required=True)

    approval = commands.add_parser("approval")
    approval.add_argument("--approval-record-id", required=True)
    approval.add_argument("--recorded-at", required=True)
    approval.add_argument("--recorded-by", required=True)
    commands.add_parser("render")
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
        if args.command == "packet":
            raw = _read_object(
                {"readiness", "candidate", "test_report", "policy", "policy_evaluation"}
            )
            packet = build_piemonte_final_review_packet(
                _model(PublicationReadinessBundleV0, raw["readiness"]),
                _model(PublicationCandidate, raw["candidate"]),
                _model(TestRunReport, raw["test_report"]),
                _model(PublicationPolicyV0, raw["policy"]),
                _model(PublicationPolicyEvaluation, raw["policy_evaluation"]),
                packet_id=args.packet_id,
                prepared_at=args.prepared_at,
                prepared_by=args.prepared_by,
            )
            output = _json(packet)
            completed = True
        elif args.command == "automated-evidence":
            raw = _read_object({"packet", "findings"})
            packet = _model(FinalReviewPacketV0, raw["packet"])
            raw_findings = raw["findings"]
            if type(raw_findings) is not list or len(raw_findings) > 20:
                raise _CliInputError("finding catalog is invalid")
            findings = tuple(_model(AutomatedReviewFinding, item) for item in raw_findings)
            evidence = build_piemonte_automated_review_evidence(
                packet,
                findings,
                evidence_id=args.evidence_id,
                reviewer_id=args.reviewer_id,
                actor_kind=ActorKind(args.actor_kind),
                system_id=args.system_id,
                model_id=args.model_id,
                assessment=ApprovalDecision(args.assessment),
                generated_at=args.generated_at,
            )
            output = _json(evidence)
            completed = True
        elif args.command == "human-attestation":
            packet, evidence = _packet_and_evidence()
            attestation = build_piemonte_human_approval_attestation(
                packet,
                evidence,
                attestation_id=args.attestation_id,
                actor_id=args.actor_id,
                actor_kind=ActorKind(args.actor_kind),
                role=GovernanceRole(args.role),
                decision=ApprovalDecision(args.decision),
                attested_at=args.attested_at,
                decision_record_id=args.decision_record_id,
            )
            output = _json(attestation)
            completed = True
        elif args.command == "approval":
            raw = _read_object(
                {
                    "candidate",
                    "test_report",
                    "policy",
                    "policy_evaluation",
                    "readiness",
                    "packet",
                    "evidence",
                    "human_attestation",
                }
            )
            candidate = _model(PublicationCandidate, raw["candidate"])
            report = _model(TestRunReport, raw["test_report"])
            policy = _model(PublicationPolicyV0, raw["policy"])
            evaluation = _model(PublicationPolicyEvaluation, raw["policy_evaluation"])
            readiness = _model(PublicationReadinessBundleV0, raw["readiness"])
            packet = _model(FinalReviewPacketV0, raw["packet"])
            evidence = (
                None
                if raw["evidence"] is None
                else _model(AutomatedReviewEvidenceV0, raw["evidence"])
            )
            human = (
                None
                if raw["human_attestation"] is None
                else _model(HumanApprovalAttestationV0, raw["human_attestation"])
            )
            outcome = evaluate_piemonte_publication_approval(
                candidate,
                report,
                policy,
                evaluation,
                readiness,
                packet,
                evidence,
                human,
                approval_record_id=args.approval_record_id,
                recorded_at=args.recorded_at,
                recorded_by=args.recorded_by,
            )
            output = _json(outcome)
            completed = outcome.approval_record is not None
        else:
            packet, evidence = _packet_and_evidence()
            output = render_piemonte_human_verification_markdown(packet, evidence)
            completed = True
    except Exception:
        print(STATIC_ERROR, file=sys.stderr)
        return 1
    try:
        print(output, end="" if output.endswith("\n") else "\n")
    except Exception:
        print(STATIC_ERROR, file=sys.stderr)
        return 1
    return 0 if completed else 2


def _packet_and_evidence():
    raw = _read_object({"packet", "evidence"})
    return (
        _model(FinalReviewPacketV0, raw["packet"]),
        _model(AutomatedReviewEvidenceV0, raw["evidence"]),
    )


def _read_object(keys: set[str]) -> dict[str, object]:
    payload = _read_bounded_stdin()
    if payload.startswith(codecs.BOM_UTF8):
        raise _CliInputError("UTF-8 BOM is forbidden")
    raw = json.loads(
        payload.decode("utf-8", errors="strict"),
        object_pairs_hook=_unique_object,
        parse_constant=_reject_non_finite,
        parse_float=_finite_float,
    )
    if type(raw) is not dict or set(raw) != keys:
        raise _CliInputError("stdin shape is invalid")
    return raw


def _read_bounded_stdin() -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = sys.stdin.buffer.read(min(64 * 1024, MAX_STDIN_BYTES + 1 - total))
        if type(chunk) is not bytes:
            raise _CliInputError("stdin must be bytes")
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_STDIN_BYTES:
            raise _CliInputError("stdin is too large")
        chunks.append(chunk)
    return b"".join(chunks)


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if type(key) is not str or key in result:
            raise _CliInputError("duplicate JSON key")
        result[key] = value
    return result


def _reject_non_finite(value: str) -> object:
    del value
    raise _CliInputError("non-finite JSON number")


def _finite_float(value: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise _CliInputError("non-finite JSON number")
    return result


def _model(model_type, raw):
    return model_type.model_validate_json(
        json.dumps(raw, ensure_ascii=False, allow_nan=False)
    )


def _json(value) -> str:
    return json.dumps(
        value.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


if __name__ == "__main__":
    raise SystemExit(main())
