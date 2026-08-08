from __future__ import annotations

import argparse
import hmac
import json
import os
import re
import sys
from pathlib import Path
from threading import Lock

import afos_api.rule_packs.piemonte_publication_readiness as readiness_workflow
from afos_api.rule_packs import (
    load_declared_candidate_documents,
    parse_editorial_yaml,
    validate_draft_rule_pack,
)
from afos_api.rule_packs.candidate_models import (
    CandidateBoundaryStatus,
    CandidatePreparationOutcome,
    CandidatePreparationStatus,
    PublicationCandidate,
)
from afos_api.rule_packs.loader import LoadedEditorialDocument
from afos_api.rule_packs.models import DraftRulePackValidation
from afos_api.rule_packs.publication_policy_models import (
    PublicationPolicyDecision,
    PublicationPolicyEvaluation,
    PublicationPolicyOutcome,
    PublicationPolicyOutcomeStatus,
    PublicationPolicyV0,
)
from afos_api.rule_packs.publication_readiness_models import (
    PublicationReadinessBundleV0,
    PublicationReadinessOutcome,
    PublicationReadinessStatus,
)
from afos_api.rule_packs.runner_models import (
    TestRunOutcome,
    TestRunOutcomeStatus,
    TestRunReport,
    TestRunReportStatus,
)
from afos_api.rule_packs.test_models import (
    EditorialRuleTestSuiteV0,
    validate_utc_timestamp,
)

MAX_STDOUT_BYTES = 1024 * 1024
MAX_ARGV_ITEMS = 32
MAX_PATH_CHARS = 1024
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
STATIC_ERROR = "piemonte publication artifacts input error"
STATIC_BLOCKED = "piemonte publication artifacts blocked"
_CAPTURE_LOCK = Lock()


class _CliInputError(ValueError):
    pass


class _CliBlockedError(ValueError):
    pass


class _StaticArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise _CliInputError("invalid command line")


def _parser() -> argparse.ArgumentParser:
    parser = _StaticArgumentParser(
        prog="python -m afos_api.rule_packs.piemonte_publication_artifacts_cli",
        add_help=False,
    )
    parser.add_argument("--pack-root", required=True)
    parser.add_argument("--candidate-id", required=True)
    parser.add_argument("--candidate-created-at", required=True)
    parser.add_argument("--candidate-created-by", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--executed-at", required=True)
    parser.add_argument("--executed-by", required=True)
    parser.add_argument("--evaluation-id", required=True)
    parser.add_argument("--evaluated-at", required=True)
    parser.add_argument("--evaluated-by", required=True)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        bounded_argv = _bounded_argv(argv)
        args = _parser().parse_args(bounded_argv)
        pack_root = _validate_arguments(args)
        _validate_causal_timestamps(
            args.candidate_created_at,
            args.executed_at,
            args.evaluated_at,
        )
        output = _canonical_json(_build_envelope(args, pack_root))
    except _CliBlockedError:
        _write_error(STATIC_BLOCKED)
        return 2
    except Exception:
        _write_error(STATIC_ERROR)
        return 1

    try:
        _write_stdout(output)
    except Exception:
        # A transport can fail after accepting a byte prefix. Emitting a diagnostic
        # here would concatenate two channels in common redirection setups.
        return 1
    return 0


def _build_envelope(args: argparse.Namespace, pack_root: Path) -> dict[str, object]:
    supplied_draft: object = validate_draft_rule_pack(pack_root)
    draft = _input_round_trip(DraftRulePackValidation, supplied_draft)
    if draft.manifest is None:
        raise _CliInputError("manifest is unavailable")
    supplied_documents: object = load_declared_candidate_documents(pack_root, draft)
    documents = _validate_documents(supplied_documents)
    document_map = {item.source_file: item.content for item in documents}
    suites = tuple(
        EditorialRuleTestSuiteV0.model_validate(
            parse_editorial_yaml(
                document_map[declaration.path],
                source_file=declaration.path,
            )
        )
        for declaration in draft.manifest.test_vector_files
    )

    supplied_readiness, captured = _run_readiness_once(draft, documents, suites, args)

    readiness = _exact_round_trip(PublicationReadinessOutcome, supplied_readiness)
    candidate_outcome = _exact_round_trip(
        CandidatePreparationOutcome, captured.get("candidate_outcome")
    )
    run_outcome = _exact_round_trip(TestRunOutcome, captured.get("run_outcome"))
    policy = _exact_round_trip(PublicationPolicyV0, captured.get("policy"))
    policy_outcome = _exact_round_trip(PublicationPolicyOutcome, captured.get("policy_outcome"))
    if (
        readiness.bundle.status is not PublicationReadinessStatus.READY_FOR_HUMAN_REVIEW
        or candidate_outcome.report.status is not CandidatePreparationStatus.READY
        or candidate_outcome.candidate is None
        or run_outcome.status is not TestRunOutcomeStatus.COMPLETED
        or run_outcome.test_report is None
        or run_outcome.test_report.status is not TestRunReportStatus.PASSED
        or policy_outcome.status is not PublicationPolicyOutcomeStatus.COMPLETED
        or policy_outcome.evaluation is None
        or policy_outcome.evaluation.decision is not PublicationPolicyDecision.SATISFIED
    ):
        raise _CliBlockedError("upstream workflow is blocked")

    bundle = _exact_round_trip(PublicationReadinessBundleV0, readiness.bundle)
    candidate = _exact_round_trip(PublicationCandidate, candidate_outcome.candidate)
    report = _exact_round_trip(TestRunReport, run_outcome.test_report)
    evaluation = _exact_round_trip(PublicationPolicyEvaluation, policy_outcome.evaluation)
    _validate_export_chain(
        args,
        draft,
        documents,
        bundle,
        candidate,
        report,
        policy,
        evaluation,
    )

    return {
        "readiness": bundle.model_dump(mode="json", warnings="error"),
        "candidate": candidate.model_dump(mode="json", warnings="error"),
        "test_report": report.model_dump(mode="json", warnings="error"),
        "policy": policy.model_dump(mode="json", warnings="error"),
        "policy_evaluation": evaluation.model_dump(mode="json", warnings="error"),
    }


def _run_readiness_once(draft, documents, suites, args):
    with _CAPTURE_LOCK:
        captured: dict[str, object] = {}
        counts = {"candidate": 0, "runner": 0, "policy": 0, "evaluation": 0}
        original_candidate = readiness_workflow.prepare_candidate
        original_runner = readiness_workflow.run_candidate_tests
        original_policy = readiness_workflow.build_piemonte_publication_policy
        original_evaluation = readiness_workflow.evaluate_publication_policy

        def capture_candidate(*call_args, **call_kwargs):
            _single_call(counts, "candidate")
            outcome = original_candidate(*call_args, **call_kwargs)
            captured["candidate_outcome"] = _exact_round_trip(CandidatePreparationOutcome, outcome)
            return captured["candidate_outcome"]

        def capture_runner(*call_args, **call_kwargs):
            _single_call(counts, "runner")
            outcome = original_runner(*call_args, **call_kwargs)
            captured["run_outcome"] = _exact_round_trip(TestRunOutcome, outcome)
            return captured["run_outcome"]

        def capture_policy(*call_args, **call_kwargs):
            _single_call(counts, "policy")
            policy = original_policy(*call_args, **call_kwargs)
            captured["policy"] = _exact_round_trip(PublicationPolicyV0, policy)
            return captured["policy"]

        def capture_evaluation(*call_args, **call_kwargs):
            _single_call(counts, "evaluation")
            outcome = original_evaluation(*call_args, **call_kwargs)
            captured["policy_outcome"] = _exact_round_trip(PublicationPolicyOutcome, outcome)
            return captured["policy_outcome"]

        readiness_workflow.prepare_candidate = capture_candidate  # type: ignore[assignment]
        readiness_workflow.run_candidate_tests = capture_runner  # type: ignore[assignment]
        readiness_workflow.build_piemonte_publication_policy = (  # type: ignore[assignment]
            capture_policy
        )
        readiness_workflow.evaluate_publication_policy = (  # type: ignore[assignment]
            capture_evaluation
        )
        try:
            supplied_readiness: object = readiness_workflow.build_piemonte_publication_readiness(
                draft,
                documents,
                suites,
                candidate_id=args.candidate_id,
                candidate_created_at=args.candidate_created_at,
                candidate_created_by=args.candidate_created_by,
                run_id=args.run_id,
                executed_at=args.executed_at,
                executed_by=args.executed_by,
                evaluation_id=args.evaluation_id,
                evaluated_at=args.evaluated_at,
                evaluated_by=args.evaluated_by,
            )
        finally:
            readiness_workflow.prepare_candidate = original_candidate
            readiness_workflow.run_candidate_tests = original_runner
            readiness_workflow.build_piemonte_publication_policy = original_policy
            readiness_workflow.evaluate_publication_policy = original_evaluation
        return supplied_readiness, captured


def _bounded_argv(argv: tuple[str, ...] | None) -> tuple[str, ...]:
    supplied: object = sys.argv[1:] if argv is None else argv
    expected_type = list if argv is None else tuple
    if type(supplied) is not expected_type or len(supplied) > MAX_ARGV_ITEMS:
        raise _CliInputError("argument vector is invalid")
    if any(type(item) is not str or len(item) > MAX_PATH_CHARS for item in supplied):
        raise _CliInputError("argument token is invalid")
    return tuple(supplied)


def _validate_arguments(args: argparse.Namespace) -> Path:
    if type(args.pack_root) is not str or not 1 <= len(args.pack_root) <= MAX_PATH_CHARS:
        raise _CliInputError("rule pack root is invalid")
    if any(ord(character) < 32 or ord(character) == 127 for character in args.pack_root):
        raise _CliInputError("rule pack root is invalid")
    identifiers = (
        args.candidate_id,
        args.candidate_created_by,
        args.run_id,
        args.executed_by,
        args.evaluation_id,
        args.evaluated_by,
    )
    if any(
        type(value) is not str or IDENTIFIER_RE.fullmatch(value) is None for value in identifiers
    ):
        raise _CliInputError("metadata is invalid")
    timestamps = (
        args.candidate_created_at,
        args.executed_at,
        args.evaluated_at,
    )
    if any(type(value) is not str or len(value) != 20 for value in timestamps):
        raise _CliInputError("timestamp is invalid")
    root = Path(args.pack_root)
    if not os.path.lexists(root) or not root.is_dir():
        raise _CliInputError("rule pack root is unavailable")
    return root


def _validate_documents(value: object) -> tuple[LoadedEditorialDocument, ...]:
    if type(value) is not tuple or len(value) != 25:
        raise _CliInputError("document catalog is invalid")
    if any(type(item) is not LoadedEditorialDocument for item in value):
        raise _CliInputError("document catalog is invalid")
    for item in value:
        if (
            type(item.source_file) is not str
            or type(item.content) is not bytes
            or type(item.source_sha256) is not str
        ):
            raise _CliInputError("document catalog is invalid")
    return value


def _validate_causal_timestamps(
    candidate_created_at: str,
    executed_at: str,
    evaluated_at: str,
) -> None:
    try:
        timestamps = tuple(
            validate_utc_timestamp(value)
            for value in (candidate_created_at, executed_at, evaluated_at)
        )
    except (TypeError, ValueError):
        raise _CliInputError("timestamp is invalid") from None
    if timestamps != tuple(sorted(timestamps)):
        raise _CliInputError("timestamps are not causally ordered")


def _single_call(counts: dict[str, int], name: str) -> None:
    counts[name] += 1
    if counts[name] > 1:
        raise _CliInputError("upstream boundary was called more than once")


def _input_round_trip(model_type, value):
    if type(value) is not model_type:
        raise _CliInputError("input boundary outcome type is invalid")
    try:
        rebuilt = model_type.model_validate_json(value.model_dump_json(warnings="error"))
    except Exception:
        raise _CliInputError("input boundary outcome is incoherent") from None
    if rebuilt != value:
        raise _CliInputError("input boundary outcome is not normalized")
    return rebuilt


def _exact_round_trip(model_type, value):
    if type(value) is not model_type:
        raise _CliBlockedError("upstream outcome type is invalid")
    try:
        rebuilt = model_type.model_validate_json(value.model_dump_json(warnings="error"))
    except Exception:
        raise _CliBlockedError("upstream outcome is incoherent") from None
    if rebuilt != value:
        raise _CliBlockedError("upstream outcome is not normalized")
    return rebuilt


def _validate_export_chain(
    args,
    draft,
    documents,
    bundle,
    candidate,
    report,
    policy,
    evaluation,
) -> None:
    manifest = draft.manifest
    if manifest is None:
        raise _CliBlockedError("manifest is unavailable")
    manifest_identity = (
        manifest.pack_id,
        manifest.pack_version,
        manifest.measure_id,
        manifest.measure_version,
    )
    if any(
        identity != manifest_identity
        for identity in (
            (
                candidate.pack_id,
                candidate.pack_version,
                candidate.measure_id,
                candidate.measure_version,
            ),
            (
                report.pack_id,
                report.pack_version,
                report.measure_id,
                report.measure_version,
            ),
            (
                evaluation.pack_id,
                evaluation.pack_version,
                evaluation.measure_id,
                evaluation.measure_version,
            ),
            (
                bundle.pack_id,
                bundle.pack_version,
                bundle.measure_id,
                bundle.measure_version,
            ),
        )
    ):
        raise _CliBlockedError("export identity does not match")

    if (
        candidate.candidate_id != args.candidate_id
        or candidate.created_at != args.candidate_created_at
        or candidate.created_by != args.candidate_created_by
        or report.run_id != args.run_id
        or report.executed_at != args.executed_at
        or report.executed_by != args.executed_by
        or evaluation.evaluation_id != args.evaluation_id
        or evaluation.evaluated_at != args.evaluated_at
        or evaluation.evaluated_by != args.evaluated_by
    ):
        raise _CliBlockedError("export metadata does not match")

    if not (candidate.created_at <= report.executed_at <= evaluation.evaluated_at):
        raise _CliBlockedError("export timestamps are incoherent")

    expected_pack_sha = draft.report.pack_semantic_sha256
    document_hashes = tuple(sorted((item.source_file, item.source_sha256) for item in documents))
    candidate_hashes = tuple(
        sorted((item.source_file, item.source_sha256) for item in candidate.artifacts)
    )
    manifest_source_sha = dict(document_hashes).get("manifest.yaml")
    if (
        expected_pack_sha is None
        or candidate.draft_pack_semantic_sha256 != expected_pack_sha
        or bundle.draft_pack_semantic_sha256 != expected_pack_sha
        or candidate_hashes != document_hashes
        or bundle.manifest_source_sha256 != manifest_source_sha
    ):
        raise _CliBlockedError("export source binding does not match")

    candidate_rule_catalog = tuple(
        (
            item.rule.id,
            item.rule.rule_version,
            item.source_file,
            item.source_sha256,
            item.semantic_sha256,
        )
        for item in candidate.rules
    )
    draft_rule_catalog = tuple(
        (
            item.rule.id,
            item.rule.rule_version,
            item.source_file,
            item.source_sha256,
            item.semantic_sha256,
        )
        for item in draft.compiled_rules
    )
    report_rule_catalog = tuple(
        (item.rule_id, item.rule_version) for item in report.candidate_rules
    )
    if candidate_rule_catalog != draft_rule_catalog or report_rule_catalog != tuple(
        (item[0], item[1]) for item in candidate_rule_catalog
    ):
        raise _CliBlockedError("export rule catalog does not match")

    candidate_suite_catalog = tuple(
        (
            item.kind.value,
            item.suite.suite_id,
            item.semantic_sha256,
            tuple((case.test_case_id, case.semantic_sha256) for case in item.test_cases),
        )
        for item in candidate.test_suites
    )
    report_suite_catalog = tuple(
        (
            item.kind.value,
            item.suite_id,
            item.suite_semantic_sha256,
            tuple((case.test_case_id, case.semantic_sha256) for case in item.test_cases),
        )
        for item in report.candidate_suites
    )
    if candidate_suite_catalog != report_suite_catalog:
        raise _CliBlockedError("export suite catalog does not match")

    hash_pairs = (
        (report.candidate_sha256, candidate.candidate_sha256),
        (evaluation.candidate_sha256, candidate.candidate_sha256),
        (evaluation.test_report_sha256, report.test_report_sha256),
        (evaluation.policy_sha256, policy.policy_sha256),
        (bundle.candidate_sha256, candidate.candidate_sha256),
        (bundle.test_report_sha256, report.test_report_sha256),
        (bundle.policy_sha256, policy.policy_sha256),
        (bundle.policy_evaluation_sha256, evaluation.policy_evaluation_sha256),
    )
    if any(
        left is None or right is None or not hmac.compare_digest(left, right)
        for left, right in hash_pairs
    ):
        raise _CliBlockedError("export digest binding does not match")

    if (
        report.candidate_id != candidate.candidate_id
        or evaluation.candidate_id != candidate.candidate_id
        or evaluation.test_run_id != report.run_id
        or evaluation.policy != policy
        or candidate.status is not CandidateBoundaryStatus.READY_FOR_TEST
        or report.status is not TestRunReportStatus.PASSED
        or evaluation.decision is not PublicationPolicyDecision.SATISFIED
        or evaluation.violations
        or bundle.status is not PublicationReadinessStatus.READY_FOR_HUMAN_REVIEW
        or bundle.findings
        or bundle.test_report_passed is not True
        or bundle.publication_policy_satisfied is not True
        or (
            report.total_case_count,
            report.passed_case_count,
            report.failed_case_count,
        )
        != (49, 49, 0)
        or (
            bundle.declared_rule_count,
            bundle.declared_suite_count,
            bundle.declared_case_count,
            bundle.official_completed_case_count,
            bundle.official_passed_case_count,
            bundle.official_failed_case_count,
            bundle.official_blocked_case_count,
            bundle.official_direct_coverage_basis_points,
            bundle.official_execution_coverage_basis_points,
        )
        != (12, 12, 49, 49, 49, 0, 0, 10_000, 10_000)
        or report.coverage.summary.direct_coverage_basis_points != 10_000
        or report.coverage.summary.execution_coverage_basis_points != 10_000
    ):
        raise _CliBlockedError("export readiness evidence is incoherent")


def _canonical_json(value: dict[str, object]) -> bytes:
    encoded = (
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8", errors="strict")
    if len(encoded) > MAX_STDOUT_BYTES:
        raise _CliInputError("serialized envelope exceeds the byte limit")
    return encoded


def _write_stdout(payload: bytes) -> None:
    stream = sys.stdout.buffer
    written = stream.write(payload)
    if written != len(payload):
        raise OSError("stdout short write")
    stream.flush()


def _write_error(message: str) -> None:
    try:
        sys.stderr.write(message + "\n")
    except Exception:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
