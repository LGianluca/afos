from __future__ import annotations

import codecs
import hashlib
import io
import json
from collections.abc import Iterable
from pathlib import Path

import pytest
from pydantic import ValidationError

import app.rule_packs.piemonte_publication_approval as approval_module
import app.rule_packs.piemonte_publication_approval_cli as cli_module
from app.models.approval import ApprovalDecision
from app.models.approval_governance import (
    ActorKind,
    ApprovalGovernanceOutcomeStatus,
    ApprovalRecordV1,
    ApprovalRecordV1Status,
    AssuranceLevel,
    AutomatedReviewEvidenceV0,
    AutomatedReviewFinding,
    GovernanceProfile,
    GovernanceRole,
    HumanApprovalAttestationV0,
)
from app.models.piemonte_publication_approval import FinalReviewPacketV0
from app.models.publication_readiness import PublicationReadinessStatus
from app.models.rule_pack_test import EditorialRuleTestSuiteV0
from app.rule_packs.approval_governance_hashes import (
    approval_record_v1_record_sha256,
    automated_review_evidence_record_sha256,
    human_approval_attestation_record_sha256,
)
from app.rule_packs.candidate import (
    load_declared_candidate_documents,
    prepare_candidate,
)
from app.rule_packs.loader import parse_editorial_yaml
from app.rule_packs.piemonte_publication_approval import (
    PublicationApprovalInputError,
    build_piemonte_automated_review_evidence,
    build_piemonte_final_review_packet,
    build_piemonte_human_approval_attestation,
    evaluate_piemonte_publication_approval,
    render_piemonte_human_verification_markdown,
)
from app.rule_packs.piemonte_publication_approval_cli import (
    MAX_STDIN_BYTES,
    _read_bounded_stdin,
)
from app.rule_packs.piemonte_publication_approval_cli import (
    main as cli_main,
)
from app.rule_packs.piemonte_publication_approval_hashes import (
    final_review_packet_record_sha256,
)
from app.rule_packs.piemonte_publication_readiness import (
    build_piemonte_publication_policy,
    build_piemonte_publication_readiness,
)
from app.rule_packs.publication_policy import evaluate_publication_policy
from app.rule_packs.runner import run_candidate_tests
from app.rule_packs.validator import validate_draft_rule_pack

PACK_ROOT = (
    Path(__file__).resolve().parents[3]
    / "rule-packs"
    / "it"
    / "piemonte"
    / "voucher-digitalizzazione-pmi-2026"
)
METADATA = {
    "candidate_id": "PIEMONTE.VDPMI2026.CANDIDATE.001",
    "candidate_created_at": "2026-08-02T10:00:00Z",
    "candidate_created_by": "YEPA_RESEARCH_GIANLUCA_LAMMINO",
    "run_id": "PIEMONTE.VDPMI2026.RUN.001",
    "executed_at": "2026-08-02T10:05:00Z",
    "executed_by": "YEPA_RESEARCH_GIANLUCA_LAMMINO",
    "evaluation_id": "PIEMONTE.VDPMI2026.POLICY-EVALUATION.001",
    "evaluated_at": "2026-08-02T10:10:00Z",
    "evaluated_by": "YEPA_RESEARCH_GIANLUCA_LAMMINO",
}


def _tree_digest(root: Path, files: Iterable[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(
        files,
        key=lambda path: path.relative_to(root).as_posix(),
    ):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


@pytest.fixture(scope="module")
def chain():
    draft = validate_draft_rule_pack(PACK_ROOT)
    documents = load_declared_candidate_documents(PACK_ROOT, draft)
    assert draft.manifest is not None
    by_path = {item.source_file: item.content for item in documents}
    suites = tuple(
        EditorialRuleTestSuiteV0.model_validate(
            parse_editorial_yaml(by_path[item.path], source_file=item.path)
        )
        for item in draft.manifest.test_vector_files
    )
    readiness = build_piemonte_publication_readiness(draft, documents, suites, **METADATA).bundle
    candidate = prepare_candidate(
        draft,
        documents,
        candidate_id=METADATA["candidate_id"],
        created_at=METADATA["candidate_created_at"],
        created_by=METADATA["candidate_created_by"],
    ).candidate
    assert candidate is not None
    report = run_candidate_tests(
        candidate,
        run_id=METADATA["run_id"],
        executed_at=METADATA["executed_at"],
        executed_by=METADATA["executed_by"],
    ).test_report
    assert report is not None
    policy = build_piemonte_publication_policy()
    evaluation = evaluate_publication_policy(
        candidate,
        report,
        policy,
        evaluation_id=METADATA["evaluation_id"],
        evaluated_at=METADATA["evaluated_at"],
        evaluated_by=METADATA["evaluated_by"],
    ).evaluation
    assert evaluation is not None
    packet = build_piemonte_final_review_packet(
        readiness,
        candidate,
        report,
        policy,
        evaluation,
        packet_id="PIEMONTE.VDPMI2026.FINAL-REVIEW.001",
        prepared_at="2026-08-02T10:15:00Z",
        prepared_by="YEPA_RESEARCH_LLM_REVIEWER",
    )
    return candidate, report, policy, evaluation, readiness, packet


def evidence(packet, findings=(), **changes):
    values = {
        "evidence_id": "PIEMONTE.VDPMI2026.AUTOMATED-EVIDENCE.001",
        "reviewer_id": "YEPA_RESEARCH_LLM_REVIEWER",
        "actor_kind": ActorKind.AUTOMATED_SYSTEM,
        "system_id": "AFOS_REVIEW_PIPELINE",
        "model_id": "synthetic-test-model",
        "assessment": ApprovalDecision.APPROVE,
        "generated_at": "2026-08-02T10:20:00Z",
    }
    values.update(changes)
    return build_piemonte_automated_review_evidence(packet, findings, **values)


def human(packet, automated, **changes):
    values = {
        "attestation_id": "PIEMONTE.VDPMI2026.HUMAN-ATTESTATION.001",
        "actor_id": "YEPA_RESEARCH_GIANLUCA_LAMMINO",
        "actor_kind": ActorKind.HUMAN,
        "role": GovernanceRole.ACCOUNTABLE_PUBLISHER,
        "decision": ApprovalDecision.APPROVE,
        "attested_at": "2026-08-02T10:30:00Z",
        "decision_record_id": "PIEMONTE.VDPMI2026.APPROVAL-DECISION.001",
    }
    values.update(changes)
    return build_piemonte_human_approval_attestation(packet, automated, **values)


def approve(chain, automated, attestation, *, packet_override=None):
    candidate, report, policy, evaluation, readiness, packet = chain
    return evaluate_piemonte_publication_approval(
        candidate,
        report,
        policy,
        evaluation,
        readiness,
        packet if packet_override is None else packet_override,
        automated,
        attestation,
        approval_record_id="PIEMONTE.VDPMI2026.APPROVAL.001",
        recorded_at="2026-08-02T10:35:00Z",
        recorded_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
    )


def test_real_piemonte_packet_is_deterministic_complete_and_golden(chain) -> None:
    candidate, report, policy, evaluation, readiness, packet = chain
    replay = build_piemonte_final_review_packet(
        readiness,
        candidate,
        report,
        policy,
        evaluation,
        packet_id=packet.packet_id,
        prepared_at=packet.prepared_at,
        prepared_by=packet.prepared_by,
    )
    assert replay == packet
    assert packet.packet_sha256 == (
        "56f8c967b1153deda31c161a189907f4fff0ec8bdbfd107fd96015a41308f299"
    )
    assert packet.readiness_status is PublicationReadinessStatus.READY_FOR_HUMAN_REVIEW
    assert len(packet.rules) == len(packet.editorial_decision_references) == 12
    assert all(
        item.lifecycle_status.value == "APPROVED" for item in packet.editorial_decision_references
    )
    assert (
        packet.declared_case_count,
        packet.completed_case_count,
        packet.passed_case_count,
        packet.failed_case_count,
        packet.blocked_case_count,
    ) == (49, 49, 49, 0, 0)
    assert (packet.direct_coverage_basis_points, packet.execution_coverage_basis_points) == (
        10_000,
        10_000,
    )
    assert packet.findings == ()
    assert len(packet.warnings) == 2
    assert packet.governance_profile is GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER
    assert packet.required_assurance is AssuranceLevel.HUMAN_CONFIRMED
    values = packet.model_dump(mode="python", exclude={"packet_sha256"})
    values["rules"] = list(values["rules"])
    with pytest.raises(ValidationError):
        FinalReviewPacketV0(
            **values,
            packet_sha256=final_review_packet_record_sha256(**values),
        )


def test_automated_evidence_supports_findings_and_exact_packet_binding(chain) -> None:
    packet = chain[-1]
    finding = AutomatedReviewFinding(
        finding_id="REVIEW.NOTE.001", summary="Check <source> against *record*."
    )
    automated = evidence(packet, (finding,))
    assert automated.assessment is ApprovalDecision.APPROVE
    assert automated.findings == (finding,)
    assert automated.final_review_packet_sha256 == packet.packet_sha256
    assert automated.actor_kind is ActorKind.AUTOMATED_SYSTEM
    for changes in (
        {"reviewer_id": "OTHER_REVIEWER"},
        {"actor_kind": ActorKind.HUMAN},
    ):
        with pytest.raises(PublicationApprovalInputError):
            evidence(packet, **changes)


def test_evidence_from_another_packet_cannot_be_human_confirmed(chain) -> None:
    packet = chain[-1]
    payload = packet.model_dump(mode="python", exclude={"packet_sha256"})
    payload["packet_id"] = "PIEMONTE.VDPMI2026.FINAL-REVIEW.OTHER"
    other = FinalReviewPacketV0(
        **payload, packet_sha256=final_review_packet_record_sha256(**payload)
    )
    with pytest.raises(PublicationApprovalInputError):
        human(other, evidence(packet))


def test_legacy_optional_defaults_cannot_bypass_piemonte_binding(chain) -> None:
    packet = chain[-1]
    bound = evidence(packet)
    evidence_values = bound.model_dump(mode="python", exclude={"evidence_sha256"})
    evidence_values.pop("final_review_packet_id")
    evidence_values.pop("final_review_packet_sha256")
    unbound = AutomatedReviewEvidenceV0(
        **evidence_values,
        evidence_sha256=automated_review_evidence_record_sha256(**evidence_values),
    )
    with pytest.raises(PublicationApprovalInputError):
        human(packet, unbound)

    attestation = human(packet, bound)
    human_values = attestation.model_dump(mode="python", exclude={"attestation_sha256"})
    human_values.pop("automated_evidence_id")
    human_values.pop("automated_evidence_sha256")
    unbound_human = HumanApprovalAttestationV0(
        **human_values,
        attestation_sha256=human_approval_attestation_record_sha256(**human_values),
    )
    assert approve(chain, bound, unbound_human).approval_record is None


def test_human_confirmation_is_explicit_and_identity_bound(chain) -> None:
    packet = chain[-1]
    automated = evidence(packet)
    rejection = human(packet, automated, decision=ApprovalDecision.REJECT)
    assert rejection.decision is ApprovalDecision.REJECT
    assert rejection.automated_evidence_sha256 == automated.evidence_sha256
    for changes in (
        {"actor_id": "OTHER_HUMAN"},
        {"actor_kind": ActorKind.AUTOMATED_SYSTEM},
        {"role": GovernanceRole.MEASURE_OWNER},
    ):
        with pytest.raises(PublicationApprovalInputError):
            human(packet, automated, **changes)
    negative = evidence(packet, assessment=ApprovalDecision.REJECT)
    with pytest.raises(PublicationApprovalInputError):
        human(packet, negative, decision=ApprovalDecision.APPROVE)
    negative_rejection = human(packet, negative, decision=ApprovalDecision.REJECT)
    assert approve(chain, negative, negative_rejection).approval_record is None


def test_causal_timestamps_are_enforced(chain) -> None:
    packet = chain[-1]
    with pytest.raises(PublicationApprovalInputError):
        evidence(packet, generated_at="2026-08-02T10:14:59Z")
    automated = evidence(packet)
    with pytest.raises(PublicationApprovalInputError):
        human(packet, automated, attested_at="2026-08-02T10:19:59Z")
    values = packet.model_dump(mode="python", exclude={"packet_sha256"})
    values["prepared_at"] = "2026-08-02T10:09:00Z"
    with pytest.raises(ValidationError):
        FinalReviewPacketV0(
            **values,
            packet_sha256=final_review_packet_record_sha256(**values),
        )


def test_only_full_human_confirmed_chain_produces_approval(chain) -> None:
    packet = chain[-1]
    automated = evidence(packet)
    approved = approve(chain, automated, human(packet, automated))
    assert approved.status is ApprovalGovernanceOutcomeStatus.COMPLETED
    assert approved.approval_record is not None
    assert approved.approval_record.status is ApprovalRecordV1Status.APPROVED
    assert approved.approval_record.assurance_level is AssuranceLevel.HUMAN_CONFIRMED
    assert approved.approval_record.final_review_packet_id == packet.packet_id
    assert approved.approval_record.final_review_packet_sha256 == packet.packet_sha256
    assert automated.evidence_sha256 == (
        "cfcb50764066d3579e46514eb707c36b8ab0182fce471072e67be74edadc0fdb"
    )
    assert approved.approval_record.human_attestations[0].attestation_sha256 == (
        "c85f277b22bf8072ac5b882d82f8e87377c61eac28c3215b92a17279fe9d3396"
    )
    assert approved.approval_record.approval_record_sha256 == (
        "e4a13dadd1b50d19e64fd6313bed90e974eb3615fc704c17a451c85bd132baf4"
    )
    assert (
        ApprovalRecordV1.model_validate_json(approved.approval_record.model_dump_json())
        == approved.approval_record
    )
    for attestation in (None, human(packet, automated, decision=ApprovalDecision.REJECT)):
        blocked = approve(chain, automated, attestation)
        assert blocked.status is ApprovalGovernanceOutcomeStatus.BLOCKED
        assert blocked.approval_record is None


def test_record_isolately_rejects_packet_evidence_and_attestation_tampering(chain) -> None:
    packet = chain[-1]
    automated = evidence(packet)
    record = approve(chain, automated, human(packet, automated)).approval_record
    assert record is not None
    raw = record.model_dump(mode="python")
    for field in (
        "final_review_packet_sha256",
        "automated_review_evidence",
        "human_attestations",
    ):
        changed = dict(raw)
        if field == "final_review_packet_sha256":
            changed[field] = "0" * 64
        elif field == "automated_review_evidence":
            item = dict(changed[field][0])
            item["final_review_packet_sha256"] = "0" * 64
            item["evidence_sha256"] = automated_review_evidence_record_sha256(
                **{key: value for key, value in item.items() if key != "evidence_sha256"}
            )
            changed[field] = (item,)
        else:
            item = dict(changed[field][0])
            item["automated_evidence_sha256"] = "0" * 64
            changed[field] = (item,)
        values = {key: value for key, value in changed.items() if key != "approval_record_sha256"}
        changed["approval_record_sha256"] = approval_record_v1_record_sha256(**values)
        with pytest.raises(ValidationError):
            ApprovalRecordV1.model_validate(changed)


def test_approval_calls_generic_boundary_once_and_converts_hostile_exception(
    chain, monkeypatch
) -> None:
    packet = chain[-1]
    automated = evidence(packet)
    attestation = human(packet, automated)
    calls = {"packet": 0, "approval": 0}
    real_packet_builder = approval_module.build_piemonte_final_review_packet

    def counted_packet(*args, **kwargs):
        calls["packet"] += 1
        return real_packet_builder(*args, **kwargs)

    def hostile(*args, **kwargs):
        calls["approval"] += 1
        raise RuntimeError("SECRET hostile detail")

    monkeypatch.setattr(approval_module, "build_piemonte_final_review_packet", counted_packet)
    monkeypatch.setattr(approval_module, "evaluate_approval_governance", hostile)
    outcome = approve(chain, automated, attestation)
    assert calls == {"packet": 1, "approval": 1}
    assert outcome.status is ApprovalGovernanceOutcomeStatus.BLOCKED
    assert outcome.approval_record is None
    assert "SECRET" not in outcome.model_dump_json()


def test_tampering_model_construct_subclass_and_recalculation_fail_closed(chain) -> None:
    packet = chain[-1]
    raw = packet.model_dump(mode="python")
    raw["candidate_sha256"] = "0" * 64
    with pytest.raises(ValidationError):
        FinalReviewPacketV0.model_validate(raw)
    without_hash = {key: value for key, value in raw.items() if key != "packet_sha256"}
    coherent = FinalReviewPacketV0(
        **without_hash,
        packet_sha256=final_review_packet_record_sha256(**without_hash),
    )
    automated = evidence(coherent)
    blocked = approve(
        chain,
        automated,
        human(coherent, automated),
        packet_override=coherent,
    )
    assert blocked.status is ApprovalGovernanceOutcomeStatus.BLOCKED
    assert blocked.approval_record is None
    constructed = FinalReviewPacketV0.model_construct(
        **{**packet.model_dump(mode="python"), "candidate_sha256": "0" * 64}
    )
    with pytest.raises(PublicationApprovalInputError):
        evidence(constructed)

    class PacketSubclass(FinalReviewPacketV0):
        pass

    subclass = PacketSubclass.model_validate(packet.model_dump(mode="python"))
    with pytest.raises(PublicationApprovalInputError):
        evidence(subclass)
    valid_evidence = evidence(packet)
    constructed_evidence = AutomatedReviewEvidenceV0.model_construct(
        **{**valid_evidence.model_dump(mode="python"), "reviewer_id": "HOSTILE"}
    )
    with pytest.raises(PublicationApprovalInputError):
        human(packet, constructed_evidence)
    valid_human = human(packet, valid_evidence)
    constructed_human = HumanApprovalAttestationV0.model_construct(
        **{**valid_human.model_dump(mode="python"), "actor_id": "HOSTILE"}
    )
    assert approve(chain, valid_evidence, constructed_human).approval_record is None

    class EvidenceSubclass(AutomatedReviewEvidenceV0):
        pass

    evidence_subclass = EvidenceSubclass.model_validate(valid_evidence.model_dump(mode="python"))
    with pytest.raises(PublicationApprovalInputError):
        human(packet, evidence_subclass)


def test_renderer_is_pure_escaped_and_does_not_claim_human_review(chain) -> None:
    packet = chain[-1]
    automated = evidence(
        packet,
        (AutomatedReviewFinding(finding_id="NOTE.001", summary="<script>|*unsafe*"),),
        assessment=ApprovalDecision.REJECT,
    )
    rendered = render_piemonte_human_verification_markdown(packet, automated)
    assert "<script>" not in rendered
    assert "&lt;script&gt;\\|\\*unsafe\\*" in rendered
    assert "did not recommend approval" in rendered
    assert "No human confirmation is recorded" in rendered
    assert "SINGLE\\_ACCOUNTABLE\\_PUBLISHER" in rendered
    assert "YEPA\\_RESEARCH\\_LLM\\_REVIEWER" in rendered
    assert "YEPA\\_RESEARCH\\_GIANLUCA\\_LAMMINO" in rendered
    with pytest.raises(ValidationError):
        AutomatedReviewFinding(finding_id="NOTE.HEADING", summary="safe\n# False human approval")


class _BinaryStdin:
    def __init__(self, payload: bytes, chunk_size: int | None = None) -> None:
        self.buffer = self
        self._stream = io.BytesIO(payload)
        self._chunk_size = chunk_size

    def read(self, size: int = -1) -> bytes:
        if self._chunk_size is not None:
            size = min(size, self._chunk_size)
        return self._stream.read(size)


def _payload(**values) -> bytes:
    return json.dumps(
        {
            key: value.model_dump(mode="json") if hasattr(value, "model_dump") else value
            for key, value in values.items()
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()


def test_all_cli_commands_emit_only_expected_artifact_and_call_once(
    chain, monkeypatch, capsys
) -> None:
    candidate, report, policy, evaluation, readiness, packet = chain
    packet_calls = 0
    real_packet_builder = cli_module.build_piemonte_final_review_packet

    def counted_packet(*args, **kwargs):
        nonlocal packet_calls
        packet_calls += 1
        return real_packet_builder(*args, **kwargs)

    monkeypatch.setattr(cli_module, "build_piemonte_final_review_packet", counted_packet)
    calls = {"automated": 0, "render": 0, "human": 0, "approval": 0}

    def counted(name, target):
        def wrapper(*args, **kwargs):
            calls[name] += 1
            return target(*args, **kwargs)

        return wrapper

    monkeypatch.setattr(
        cli_module,
        "build_piemonte_automated_review_evidence",
        counted("automated", cli_module.build_piemonte_automated_review_evidence),
    )
    monkeypatch.setattr(
        cli_module,
        "render_piemonte_human_verification_markdown",
        counted("render", cli_module.render_piemonte_human_verification_markdown),
    )
    monkeypatch.setattr(
        cli_module,
        "build_piemonte_human_approval_attestation",
        counted("human", cli_module.build_piemonte_human_approval_attestation),
    )
    monkeypatch.setattr(
        cli_module,
        "evaluate_piemonte_publication_approval",
        counted("approval", cli_module.evaluate_piemonte_publication_approval),
    )
    monkeypatch.setattr(
        "sys.stdin",
        _BinaryStdin(
            _payload(
                readiness=readiness,
                candidate=candidate,
                test_report=report,
                policy=policy,
                policy_evaluation=evaluation,
            ),
            chunk_size=17,
        ),
    )
    assert (
        cli_main(
            (
                "packet",
                "--packet-id",
                packet.packet_id,
                "--prepared-at",
                packet.prepared_at,
                "--prepared-by",
                packet.prepared_by,
            )
        )
        == 0
    )
    assert FinalReviewPacketV0.model_validate_json(capsys.readouterr().out) == packet
    assert packet_calls == 1

    monkeypatch.setattr(
        "sys.stdin", _BinaryStdin(_payload(packet=packet, findings=[]), chunk_size=11)
    )
    assert (
        cli_main(
            (
                "automated-evidence",
                "--evidence-id",
                "PIEMONTE.VDPMI2026.AUTOMATED-EVIDENCE.001",
                "--reviewer-id",
                "YEPA_RESEARCH_LLM_REVIEWER",
                "--actor-kind",
                "AUTOMATED_SYSTEM",
                "--system-id",
                "AFOS_REVIEW_PIPELINE",
                "--model-id",
                "synthetic-test-model",
                "--assessment",
                "APPROVE",
                "--generated-at",
                "2026-08-02T10:20:00Z",
            )
        )
        == 0
    )
    automated = AutomatedReviewEvidenceV0.model_validate_json(capsys.readouterr().out)

    monkeypatch.setattr("sys.stdin", _BinaryStdin(_payload(packet=packet, evidence=automated)))
    assert cli_main(("render",)) == 0
    rendered = capsys.readouterr().out
    assert rendered.startswith("# Piemonte publication verification\n")
    assert rendered.count("# Piemonte publication verification") == 1

    monkeypatch.setattr("sys.stdin", _BinaryStdin(_payload(packet=packet, evidence=automated)))
    assert (
        cli_main(
            (
                "human-attestation",
                "--attestation-id",
                "PIEMONTE.VDPMI2026.HUMAN-ATTESTATION.001",
                "--actor-id",
                "YEPA_RESEARCH_GIANLUCA_LAMMINO",
                "--actor-kind",
                "HUMAN",
                "--role",
                "ACCOUNTABLE_PUBLISHER",
                "--decision",
                "APPROVE",
                "--attested-at",
                "2026-08-02T10:30:00Z",
                "--decision-record-id",
                "PIEMONTE.VDPMI2026.APPROVAL-DECISION.001",
            )
        )
        == 0
    )
    attestation = HumanApprovalAttestationV0.model_validate_json(capsys.readouterr().out)

    monkeypatch.setattr(
        "sys.stdin",
        _BinaryStdin(
            _payload(
                candidate=candidate,
                test_report=report,
                policy=policy,
                policy_evaluation=evaluation,
                readiness=readiness,
                packet=packet,
                evidence=automated,
                human_attestation=attestation,
            ),
            chunk_size=23,
        ),
    )
    assert (
        cli_main(
            (
                "approval",
                "--approval-record-id",
                "PIEMONTE.VDPMI2026.APPROVAL.001",
                "--recorded-at",
                "2026-08-02T10:35:00Z",
                "--recorded-by",
                "YEPA_RESEARCH_GIANLUCA_LAMMINO",
            )
        )
        == 0
    )
    approval_output = json.loads(capsys.readouterr().out)
    assert approval_output["status"] == "COMPLETED"
    assert approval_output["approval_record"]["final_review_packet_sha256"] == (
        packet.packet_sha256
    )
    assert calls == {"automated": 1, "render": 1, "human": 1, "approval": 1}


def test_invalid_cli_input_makes_zero_boundary_calls(monkeypatch, capsys) -> None:
    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise AssertionError

    monkeypatch.setattr(cli_module, "build_piemonte_final_review_packet", forbidden)
    monkeypatch.setattr("sys.stdin", _BinaryStdin(b"{}", chunk_size=1))
    assert (
        cli_main(
            (
                "packet",
                "--packet-id",
                "PACKET.001",
                "--prepared-at",
                "2026-08-02T10:15:00Z",
                "--prepared-by",
                "REVIEWER.001",
            )
        )
        == 1
    )
    assert calls == 0
    assert capsys.readouterr().err == "piemonte publication approval input error\n"

    monkeypatch.setattr(cli_module, "build_piemonte_human_approval_attestation", forbidden)
    monkeypatch.setattr("sys.stdin", _BinaryStdin(b'{"packet":{},"evidence":null}'))
    assert (
        cli_main(
            (
                "human-attestation",
                "--attestation-id",
                "A.001",
                "--actor-id",
                "YEPA_RESEARCH_GIANLUCA_LAMMINO",
                "--actor-kind",
                "HUMAN",
                "--role",
                "ACCOUNTABLE_PUBLISHER",
                "--decision",
                "APPROVE",
                "--attested-at",
                "2026-08-02T10:30:00Z",
                "--decision-record-id",
                "D.001",
            )
        )
        == 1
    )
    assert calls == 0
    assert capsys.readouterr().err == "piemonte publication approval input error\n"


def test_bounded_stdin_accepts_exact_limit_and_chunked_stream(monkeypatch) -> None:
    exact = b"{}" + b" " * (MAX_STDIN_BYTES - 2)
    monkeypatch.setattr("sys.stdin", _BinaryStdin(exact, chunk_size=7))
    assert _read_bounded_stdin() == exact
    monkeypatch.setattr("sys.stdin", _BinaryStdin(exact + b"x", chunk_size=7))
    with pytest.raises(ValueError):
        _read_bounded_stdin()


def test_approval_cli_uses_distinct_blocked_exit_without_partial_artifact(
    chain, monkeypatch, capsys
) -> None:
    candidate, report, policy, evaluation, readiness, packet = chain
    automated = evidence(packet)
    monkeypatch.setattr(
        "sys.stdin",
        _BinaryStdin(
            _payload(
                candidate=candidate,
                test_report=report,
                policy=policy,
                policy_evaluation=evaluation,
                readiness=readiness,
                packet=packet,
                evidence=automated,
                human_attestation=None,
            )
        ),
    )
    result = cli_main(
        (
            "approval",
            "--approval-record-id",
            "PIEMONTE.VDPMI2026.APPROVAL.001",
            "--recorded-at",
            "2026-08-02T10:35:00Z",
            "--recorded-by",
            "YEPA_RESEARCH_GIANLUCA_LAMMINO",
        )
    )
    output = json.loads(capsys.readouterr().out)
    assert result == 2
    assert output["status"] == "BLOCKED"
    assert output["approval_record"] is None


@pytest.mark.parametrize(
    "payload",
    (
        codecs.BOM_UTF8 + b"{}",
        b'{"packet":NaN,"findings":[]}',
        b'{"packet":Infinity,"findings":[]}',
        b'{"packet":1e999,"findings":[]}',
        b'{"packet":{},"packet":{},"findings":[]}',
        b'{"packet":{},"findings":[]}{}',
        b"x" * (MAX_STDIN_BYTES + 1),
    ),
    ids=("bom", "nan", "infinity", "overflow", "duplicate", "trailing", "oversized"),
)
def test_cli_rejects_hostile_or_unbounded_json(monkeypatch, capsys, payload) -> None:
    monkeypatch.setattr("sys.stdin", _BinaryStdin(payload))
    result = cli_main(
        (
            "automated-evidence",
            "--evidence-id",
            "E.001",
            "--reviewer-id",
            "YEPA_RESEARCH_LLM_REVIEWER",
            "--actor-kind",
            "AUTOMATED_SYSTEM",
            "--system-id",
            "SYSTEM.001",
            "--assessment",
            "APPROVE",
            "--generated-at",
            "2026-08-02T10:20:00Z",
        )
    )
    assert result == 1
    assert capsys.readouterr().err == "piemonte publication approval input error\n"


def test_real_pack_tree_is_byte_for_byte_unchanged_and_has_no_outputs() -> None:
    files = tuple(path for path in PACK_ROOT.rglob("*") if path.is_file())
    assert _tree_digest(PACK_ROOT, files) == (
        "405be35574101e6dcb3fe821efc461c2305f57c953148d047841e564896c3b93"
    )
    forbidden = ("approval", "attestation", "evidence", "release", "registry", "executable")
    assert not any(any(word in path.name.lower() for word in forbidden) for path in files)


def test_tree_digest_ignores_native_path_and_input_order_but_detects_byte_changes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    readme = tmp_path / "README.md"
    manifest = tmp_path / "manifest.yaml"
    readme.write_bytes(b"readme\n")
    manifest.write_bytes(b"manifest\n")

    def fail_native_path_order(_left: Path, _right: Path) -> bool:
        raise AssertionError("tree digest must not compare Path objects")

    monkeypatch.setattr(type(readme), "__lt__", fail_native_path_order)
    forward_digest = _tree_digest(tmp_path, (readme, manifest))
    assert _tree_digest(tmp_path, (manifest, readme)) == forward_digest

    manifest.write_bytes(b"manifest changed\n")
    assert _tree_digest(tmp_path, (manifest, readme)) != forward_digest
