from __future__ import annotations

import hashlib
import hmac
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

import app.api.rule_packs.iperammortamento_runner as runner_boundary
import app.api.rule_packs.iperammortamento_runner_cli as runner_cli
from app.models.candidate import CandidatePreparationOutcome, PublicationCandidate
from app.models.rules import EvaluationContext, RuleResult
from app.models.runner import (
    AggregateTestCaseResult,
    RuleResultMismatchField,
    RuleTestCaseResult,
    TestCaseStatus,
    TestRunBlockingReasonCode,
    TestRunFinding,
    TestRunOutcome,
    TestRunOutcomeStatus,
    TestRunReport,
    TestRunReportStatus,
    build_coverage,
)
from app.api.rule_packs.candidate import load_declared_candidate_documents
from app.api.rule_packs.candidate_hashes import artifact_set_sha256, candidate_record_sha256
from app.api.rule_packs.canonical import editorial_rule_projection, semantic_sha256
from app.api.rule_packs.iperammortamento_candidate_snapshot import (
    build_iperammortamento_candidate_snapshot,
    validate_iperammortamento_candidate_snapshot_outcome,
)
from app.api.rule_packs.iperammortamento_runner import (
    IperammortamentoRunnerEnvelope,
    IperammortamentoRunnerError,
    IperammortamentoRunnerReasonCode,
    execution_vector_record_projection,
    execution_vector_record_sha256,
    execution_vector_sha256,
    run_iperammortamento_candidate_snapshot,
)
from app.api.rule_packs.runner_hashes import (
    test_report_record_sha256 as report_record_sha256,
)
from app.api.rule_packs.runner_hashes import (
    test_report_sha256 as report_sha256,
)
from app.api.rule_packs.validator import validate_draft_rule_pack
from app.rules.engine import aggregate_results

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
PACK_ROOT = (
    REPOSITORY_ROOT
    / "rule-packs"
    / "it"
    / "national"
    / "iperammortamento-2026-2028"
)
CANDIDATE_ID = "IT.NAT.IPERAMM2026.CANDIDATE.001"
CANDIDATE_CREATED_AT = "2026-08-17T11:30:00Z"
ACTOR = "YEPA_RESEARCH_GIANLUCA_LAMMINO"
CANDIDATE_SHA256 = "f7b0cc2b05db6ebff3609e723d2ab0d6ceccdc423db139125c5ea6caf46c3232"
ARTIFACT_SET_SHA256 = "1ad5625d3e1a7991ebfa11b14aee6dd2ea00a4718289d1cf9969f26d7d2ff75d"
EXPECTED_TEST_REPORT_SHA256 = (
    "8948b9021c06da459b7ece3109fc1e361007f39bf5ae6efc7382d77685ceeea7"
)
EXPECTED_EXECUTION_VECTOR_SHA256 = (
    "5f0eb10058335a7d9f515a09fde2c2f62a8175743d0237a45fc41dd7a502e904"
)
RUN_ID = "IT.NAT.IPERAMM2026.RUN.001"
EXECUTED_AT = "2026-08-17T11:31:00Z"
RUN_METADATA = {
    "expected_candidate_id": CANDIDATE_ID,
    "expected_candidate_sha256": CANDIDATE_SHA256,
    "run_id": RUN_ID,
    "executed_at": EXECUTED_AT,
    "executed_by": ACTOR,
}


@pytest.fixture(scope="module")
def candidate_outcome() -> CandidatePreparationOutcome:
    draft = validate_draft_rule_pack(PACK_ROOT)
    documents = load_declared_candidate_documents(PACK_ROOT, draft)
    outcome = build_iperammortamento_candidate_snapshot(
        draft,
        documents,
        candidate_id=CANDIDATE_ID,
        created_at=CANDIDATE_CREATED_AT,
        created_by=ACTOR,
    )
    assert outcome.candidate is not None
    assert outcome.candidate.candidate_sha256 == CANDIDATE_SHA256
    return outcome


@pytest.fixture(scope="module")
def successful_envelope(
    candidate_outcome: CandidatePreparationOutcome,
) -> IperammortamentoRunnerEnvelope:
    return run_iperammortamento_candidate_snapshot(candidate_outcome, **RUN_METADATA)


def _candidate_cli_args() -> tuple[str, ...]:
    return (
        "--pack-root",
        str(PACK_ROOT),
        "--candidate-id",
        CANDIDATE_ID,
        "--created-at",
        CANDIDATE_CREATED_AT,
        "--created-by",
        ACTOR,
    )


def _runner_cli_args(**changes: str) -> tuple[str, ...]:
    values = {**RUN_METADATA, **changes}
    return (
        "--expected-candidate-id",
        values["expected_candidate_id"],
        "--expected-candidate-sha256",
        values["expected_candidate_sha256"],
        "--run-id",
        values["run_id"],
        "--executed-at",
        values["executed_at"],
        "--executed-by",
        values["executed_by"],
    )


def _stdin(monkeypatch: pytest.MonkeyPatch, payload: bytes) -> None:
    monkeypatch.setattr(
        runner_cli.sys,
        "stdin",
        io.TextIOWrapper(io.BytesIO(payload), encoding="utf-8"),
    )


def _outcome_json(outcome: CandidatePreparationOutcome) -> bytes:
    return outcome.model_dump_json(warnings="error").encode("utf-8")


def _assert_error(
    raised: pytest.ExceptionInfo[IperammortamentoRunnerError],
    code: IperammortamentoRunnerReasonCode,
) -> None:
    assert raised.value.code is code
    assert str(raised.value) == runner_boundary.RUNNER_MESSAGES[code]


def _constructed_outcome(
    source: CandidatePreparationOutcome, *, candidate=None, report=None
) -> CandidatePreparationOutcome:
    return CandidatePreparationOutcome.model_construct(
        candidate=source.candidate if candidate is None else candidate,
        report=source.report if report is None else report,
    )


def _rehash_report(report: TestRunReport, **changes: object) -> TestRunReport:
    values = report.model_dump(mode="python", exclude={"test_report_sha256"})
    values.update(changes)
    digest = report_record_sha256(**values)
    return TestRunReport(**values, test_report_sha256=digest)


def _coherently_changed_candidate(
    outcome: CandidatePreparationOutcome,
) -> CandidatePreparationOutcome:
    candidate = outcome.candidate
    assert candidate is not None
    original = candidate.rules[0]
    changed_rule = original.rule.model_copy(
        update={"title": original.rule.title + " Changed."}
    )
    changed_semantic = semantic_sha256(
        editorial_rule_projection(
            rule=changed_rule,
            measure_id=original.measure_id,
            interpretation_id=original.interpretation_id,
            interpretation_version=original.interpretation_version,
        )
    )
    changed_snapshot = type(original)(
        **{
            **original.model_dump(mode="python"),
            "rule": changed_rule,
            "semantic_sha256": changed_semantic,
        }
    )
    changed_artifacts = tuple(
        item.model_copy(update={"semantic_sha256": changed_semantic})
        if item.source_file == original.source_file
        else item
        for item in candidate.artifacts
    )
    changed_artifact_set = artifact_set_sha256(changed_artifacts)
    values = {
        name: getattr(candidate, name)
        for name in type(candidate).model_fields
        if name != "candidate_sha256"
    }
    values.update(
        rules=(changed_snapshot, *candidate.rules[1:]),
        artifacts=changed_artifacts,
        artifact_set_sha256=changed_artifact_set,
    )
    digest = candidate_record_sha256(
        schema_version=values["schema_version"],
        candidate_contract_version=values["candidate_contract_version"],
        status=values["status"],
        candidate_id=values["candidate_id"],
        created_at=values["created_at"],
        created_by=values["created_by"],
        pack_id=values["pack_id"],
        pack_version=values["pack_version"],
        measure_id=values["measure_id"],
        measure_version=values["measure_version"],
        draft_pack_semantic_sha256=values["draft_pack_semantic_sha256"],
        artifact_set_sha256_value=changed_artifact_set,
        rules=values["rules"],
        test_suites=values["test_suites"],
    )
    changed = PublicationCandidate(**values, candidate_sha256=digest)
    return CandidatePreparationOutcome(report=outcome.report, candidate=changed)


def _failed_report(report: TestRunReport) -> TestRunReport:
    original = report.rule_case_results[0]
    expected_payload = original.expected_result.model_dump(mode="json")
    expected_payload["message"] = expected_payload["message"] + " Changed."
    expected = RuleResult.model_validate_json(json.dumps(expected_payload))
    failed = RuleTestCaseResult(
        **{
            **original.model_dump(mode="python"),
            "status": TestCaseStatus.FAILED,
            "expected_result": expected,
            "mismatch_fields": (RuleResultMismatchField.MESSAGE,),
        }
    )
    rule_results = (failed, *report.rule_case_results[1:])
    coverage = build_coverage(
        report.candidate_rules,
        rule_results,
        report.aggregate_case_results,
    )
    return _rehash_report(
        report,
        status=TestRunReportStatus.FAILED,
        passed_case_count=127,
        failed_case_count=1,
        rule_case_results=rule_results,
        coverage=coverage,
    )


def _tampered_aggregate_nested_report(
    report: TestRunReport, mutation: str
) -> TestRunReport:
    case_index, rule_index, target = next(
        (case_index, rule_index, result)
        for case_index, case in enumerate(report.aggregate_case_results)
        for rule_index, result in enumerate(case.rule_results)
        if result.observed is not None
    )
    changes: dict[str, object]
    if mutation == "message":
        changes = {"message": target.message + " Changed."}
    elif mutation == "observed":
        donor = next(
            result
            for case in report.aggregate_case_results
            for result in case.rule_results
            if result.observed is not None and result.observed != target.observed
        )
        changes = {"observed": donor.observed}
    elif mutation == "evidence":
        changes = {
            "used_evidence_ids": tuple(
                sorted((*target.used_evidence_ids, "ZZZ.TAMPERED.EVIDENCE"))
            )
        }
    elif mutation == "normative_reference":
        reference = target.normative_references[0].model_copy(
            update={"locator": target.normative_references[0].locator + " Changed."}
        )
        changes = {
            "normative_references": (reference, *target.normative_references[1:])
        }
    else:
        changes = {"expected": None}
    changed_result = RuleResult(
        **{**target.model_dump(mode="python"), **changes}
    )
    original_case = report.aggregate_case_results[case_index]
    nested_results = tuple(
        changed_result if index == rule_index else result
        for index, result in enumerate(original_case.rule_results)
    )
    changed_case = AggregateTestCaseResult(
        **{**original_case.model_dump(mode="python"), "rule_results": nested_results}
    )
    aggregate_results_ = tuple(
        changed_case if index == case_index else case
        for index, case in enumerate(report.aggregate_case_results)
    )
    return _rehash_report(
        report,
        aggregate_case_results=aggregate_results_,
        coverage=build_coverage(
            report.candidate_rules, report.rule_case_results, aggregate_results_
        ),
    )


def _completed(report: TestRunReport) -> TestRunOutcome:
    return TestRunOutcome(
        status=TestRunOutcomeStatus.COMPLETED,
        test_report=report,
        blocking_findings=(),
    )


def test_public_validator_and_nominal_runner_are_golden(
    candidate_outcome: CandidatePreparationOutcome,
    successful_envelope: IperammortamentoRunnerEnvelope,
) -> None:
    validated = validate_iperammortamento_candidate_snapshot_outcome(candidate_outcome)
    assert validated == candidate_outcome
    candidate = successful_envelope.candidate
    report = successful_envelope.test_report
    assert candidate == validated.candidate
    assert candidate.candidate_sha256 == CANDIDATE_SHA256
    assert candidate.artifact_set_sha256 == ARTIFACT_SET_SHA256
    assert report.status is TestRunReportStatus.PASSED
    assert len(report.candidate_rules) == 17
    assert len(report.candidate_suites) == 18
    assert report.total_case_count == report.passed_case_count == 128
    assert report.failed_case_count == 0
    assert report.coverage.summary.direct_coverage_basis_points == 10_000
    assert report.coverage.summary.execution_coverage_basis_points == 10_000
    assert report.candidate_id == candidate.candidate_id
    assert report.candidate_sha256 == candidate.candidate_sha256
    assert (report.run_id, report.executed_at, report.executed_by) == (
        RUN_ID,
        EXECUTED_AT,
        ACTOR,
    )
    assert report.test_report_sha256 == EXPECTED_TEST_REPORT_SHA256
    assert execution_vector_sha256(report) == EXPECTED_EXECUTION_VECTOR_SHA256
    assert report_sha256(report) == report.test_report_sha256


def test_runner_is_called_exactly_once(
    candidate_outcome: CandidatePreparationOutcome, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_runner = runner_boundary.run_candidate_tests
    calls = 0

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real_runner(*args, **kwargs)

    monkeypatch.setattr(runner_boundary, "run_candidate_tests", counted)
    run_iperammortamento_candidate_snapshot(candidate_outcome, **RUN_METADATA)
    assert calls == 1


def test_boundary_is_deterministic_and_metadata_changes_report_hash(
    candidate_outcome: CandidatePreparationOutcome,
    successful_envelope: IperammortamentoRunnerEnvelope,
) -> None:
    second = run_iperammortamento_candidate_snapshot(candidate_outcome, **RUN_METADATA)
    assert second == successful_envelope
    assert second.model_dump_json() == successful_envelope.model_dump_json()
    for field, changed in (
        ("run_id", "IT.NAT.IPERAMM2026.RUN.002"),
        ("executed_at", "2026-08-17T11:32:00Z"),
        ("executed_by", "YEPA_RESEARCH_SECOND_OPERATOR"),
    ):
        alternate = run_iperammortamento_candidate_snapshot(
            candidate_outcome, **{**RUN_METADATA, field: changed}
        )
        assert alternate.candidate == successful_envelope.candidate
        assert alternate.test_report.test_report_sha256 != (
            successful_envelope.test_report.test_report_sha256
        )
        assert execution_vector_sha256(alternate.test_report) == (
            EXPECTED_EXECUTION_VECTOR_SHA256
        )


def test_execution_vector_projection_is_complete_and_direct_sensitive(
    successful_envelope: IperammortamentoRunnerEnvelope,
) -> None:
    report = successful_envelope.test_report
    projection = execution_vector_record_projection(
        rule_case_results=report.rule_case_results,
        aggregate_case_results=report.aggregate_case_results,
    )
    assert projection["rule_case_results"] == tuple(
        item.model_dump(mode="python") for item in report.rule_case_results
    )
    assert projection["aggregate_case_results"] == tuple(
        item.model_dump(mode="python") for item in report.aggregate_case_results
    )

    target = report.rule_case_results[0]
    changed_actual = target.actual_result.model_copy(
        update={"message": target.actual_result.message + " Changed."}
    )
    changed_case = target.model_copy(update={"actual_result": changed_actual})
    changed_results = (changed_case, *report.rule_case_results[1:])
    assert execution_vector_record_sha256(
        rule_case_results=changed_results,
        aggregate_case_results=report.aggregate_case_results,
    ) != execution_vector_sha256(report)


@pytest.mark.parametrize(
    ("changes", "code"),
    (
        (
            {"expected_candidate_id": "OTHER.CANDIDATE"},
            IperammortamentoRunnerReasonCode.CANDIDATE_ID_MISMATCH,
        ),
        (
            {"expected_candidate_sha256": "0" * 64},
            IperammortamentoRunnerReasonCode.CANDIDATE_SHA256_MISMATCH,
        ),
        (
            {"expected_candidate_id": "bad id"},
            IperammortamentoRunnerReasonCode.EXPECTED_CANDIDATE_ID_INVALID,
        ),
        (
            {"expected_candidate_sha256": "A" * 64},
            IperammortamentoRunnerReasonCode.EXPECTED_CANDIDATE_SHA256_INVALID,
        ),
        (
            {"run_id": "bad id"},
            IperammortamentoRunnerReasonCode.RUN_METADATA_INVALID,
        ),
        (
            {"executed_at": "2026-08-17T13:31:00+02:00"},
            IperammortamentoRunnerReasonCode.RUN_METADATA_INVALID,
        ),
    ),
)
def test_anchor_and_metadata_fail_before_runner(
    candidate_outcome: CandidatePreparationOutcome,
    monkeypatch: pytest.MonkeyPatch,
    changes: dict[str, str],
    code: IperammortamentoRunnerReasonCode,
) -> None:
    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise AssertionError("runner must not be called")

    monkeypatch.setattr(runner_boundary, "run_candidate_tests", forbidden)
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(
            candidate_outcome, **{**RUN_METADATA, **changes}
        )
    _assert_error(raised, code)
    assert calls == 0


@pytest.mark.parametrize(
    "mutation",
    (
        "outcome",
        "preparation",
        "status",
        "hash",
        "identity",
        "version",
        "artifact",
        "rule",
        "suite",
        "case",
    ),
)
def test_tampered_candidate_outcome_fails_before_runner(
    candidate_outcome: CandidatePreparationOutcome,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    candidate = candidate_outcome.candidate
    assert candidate is not None
    if mutation == "outcome":
        supplied: object = object()
    elif mutation == "preparation":
        changed_report = candidate_outcome.report.model_construct(
            **{**candidate_outcome.report.__dict__, "status": "BLOCKED"}
        )
        supplied = _constructed_outcome(candidate_outcome, report=changed_report)
    else:
        changes: dict[str, object] = {}
        if mutation == "status":
            changes["status"] = "NOT_READY"
        elif mutation == "hash":
            changes["candidate_sha256"] = "0" * 64
        elif mutation == "identity":
            changes["pack_id"] = "OTHER.PACK"
        elif mutation == "version":
            changes["measure_version"] = "OTHER_BASELINE"
        elif mutation == "artifact":
            artifact = candidate.artifacts[0].model_construct(
                **{**candidate.artifacts[0].__dict__, "source_sha256": "0" * 64}
            )
            changes["artifacts"] = (artifact, *candidate.artifacts[1:])
        elif mutation == "rule":
            rule = candidate.rules[0].model_construct(
                **{**candidate.rules[0].__dict__, "source_sha256": "0" * 64}
            )
            changes["rules"] = (rule, *candidate.rules[1:])
        elif mutation == "suite":
            suite = candidate.test_suites[0].model_construct(
                **{**candidate.test_suites[0].__dict__, "semantic_sha256": "0" * 64}
            )
            changes["test_suites"] = (suite, *candidate.test_suites[1:])
        else:
            suite = candidate.test_suites[0]
            case = suite.test_cases[0].model_construct(
                **{**suite.test_cases[0].__dict__, "semantic_sha256": "0" * 64}
            )
            changed_suite = suite.model_construct(
                **{**suite.__dict__, "test_cases": (case, *suite.test_cases[1:])}
            )
            changes["test_suites"] = (changed_suite, *candidate.test_suites[1:])
        tampered = candidate.model_construct(**{**candidate.__dict__, **changes})
        supplied = _constructed_outcome(candidate_outcome, candidate=tampered)

    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise AssertionError("runner must not be called")

    monkeypatch.setattr(runner_boundary, "run_candidate_tests", forbidden)
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(supplied, **RUN_METADATA)  # type: ignore[arg-type]
    _assert_error(raised, IperammortamentoRunnerReasonCode.INPUT_OUTCOME_INCOHERENT)
    assert calls == 0


def test_coherent_alternate_artifact_set_is_rejected_before_runner(
    candidate_outcome: CandidatePreparationOutcome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    changed_outcome = _coherently_changed_candidate(candidate_outcome)
    changed = changed_outcome.candidate
    assert changed is not None
    assert changed.artifact_set_sha256 != ARTIFACT_SET_SHA256
    assert changed.candidate_sha256 != CANDIDATE_SHA256

    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise AssertionError("runner must not be called")

    monkeypatch.setattr(runner_boundary, "run_candidate_tests", forbidden)
    metadata = {**RUN_METADATA, "expected_candidate_sha256": changed.candidate_sha256}
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(changed_outcome, **metadata)
    _assert_error(raised, IperammortamentoRunnerReasonCode.INPUT_OUTCOME_INCOHERENT)
    assert calls == 0


def test_runner_exception_is_sanitized_after_one_call(
    candidate_outcome: CandidatePreparationOutcome, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0

    def failing(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise RuntimeError("sensitive facts and path")

    monkeypatch.setattr(runner_boundary, "run_candidate_tests", failing)
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(candidate_outcome, **RUN_METADATA)
    _assert_error(raised, IperammortamentoRunnerReasonCode.RUNNER_EXECUTION_FAILED)
    assert calls == 1


def test_blocked_and_failed_runner_have_specific_reasons(
    candidate_outcome: CandidatePreparationOutcome,
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    blocked = TestRunOutcome(
        status=TestRunOutcomeStatus.BLOCKED,
        test_report=None,
        blocking_findings=(
            TestRunFinding(
                reason_code=TestRunBlockingReasonCode.TEST_EXECUTION_ERROR,
                message="test execution failed structurally",
            ),
        ),
    )
    monkeypatch.setattr(runner_boundary, "run_candidate_tests", lambda *a, **k: blocked)
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(candidate_outcome, **RUN_METADATA)
    _assert_error(raised, IperammortamentoRunnerReasonCode.RUN_BLOCKED)

    failed = _failed_report(successful_envelope.test_report)
    monkeypatch.setattr(
        runner_boundary, "run_candidate_tests", lambda *a, **k: _completed(failed)
    )
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(candidate_outcome, **RUN_METADATA)
    _assert_error(raised, IperammortamentoRunnerReasonCode.REPORT_NOT_PASSED)


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("candidate_id", "OTHER.CANDIDATE"),
        ("candidate_sha256", "1" * 64),
        ("pack_id", "OTHER.PACK"),
        ("pack_version", "9.9.9"),
        ("measure_id", "OTHER.MEASURE"),
        ("measure_version", "OTHER_BASELINE"),
    ),
)
def test_valid_rehashed_report_identity_mismatch_is_rejected(
    candidate_outcome: CandidatePreparationOutcome,
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    value: str,
) -> None:
    changed = _rehash_report(successful_envelope.test_report, **{field: value})
    calls = 0

    def substituted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return _completed(changed)

    monkeypatch.setattr(runner_boundary, "run_candidate_tests", substituted)
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(candidate_outcome, **RUN_METADATA)
    _assert_error(
        raised, IperammortamentoRunnerReasonCode.CANDIDATE_REPORT_BINDING_MISMATCH
    )


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("run_id", "IT.NAT.IPERAMM2026.RUN.999"),
        ("executed_at", "2026-08-17T11:32:00Z"),
        ("executed_by", "YEPA_RESEARCH_SECOND_OPERATOR"),
    ),
)
def test_valid_rehashed_report_run_metadata_mismatch_is_rejected(
    candidate_outcome: CandidatePreparationOutcome,
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    value: str,
) -> None:
    changed = _rehash_report(successful_envelope.test_report, **{field: value})
    calls = 0

    def substituted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return _completed(changed)

    monkeypatch.setattr(runner_boundary, "run_candidate_tests", substituted)
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(candidate_outcome, **RUN_METADATA)
    _assert_error(raised, IperammortamentoRunnerReasonCode.RUN_METADATA_BINDING_MISMATCH)
    assert calls == 1


def test_coordinated_direct_expected_result_tampering_is_rejected(
    candidate_outcome: CandidatePreparationOutcome,
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report = successful_envelope.test_report
    target = report.rule_case_results[0]
    changed_result = RuleResult(
        **{
            **target.expected_result.model_dump(mode="python"),
            "message": target.expected_result.message + " Changed.",
        }
    )
    changed_case = RuleTestCaseResult(
        **{
            **target.model_dump(mode="python"),
            "actual_result": changed_result,
            "expected_result": changed_result,
            "status": TestCaseStatus.PASSED,
            "mismatch_fields": (),
        }
    )
    rule_results = (changed_case, *report.rule_case_results[1:])
    changed = _rehash_report(
        report,
        rule_case_results=rule_results,
        coverage=build_coverage(
            report.candidate_rules, rule_results, report.aggregate_case_results
        ),
    )
    calls = 0

    def substituted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return _completed(changed)

    monkeypatch.setattr(runner_boundary, "run_candidate_tests", substituted)
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(candidate_outcome, **RUN_METADATA)
    _assert_error(
        raised, IperammortamentoRunnerReasonCode.EXPECTED_RESULT_BINDING_MISMATCH
    )
    assert calls == 1


def test_compatible_direct_expected_result_substitution_is_rejected(
    candidate_outcome: CandidatePreparationOutcome,
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report = successful_envelope.test_report
    target = report.rule_case_results[0]
    donor = next(
        item
        for item in report.rule_case_results[1:]
        if (item.rule_id, item.rule_version) == (target.rule_id, target.rule_version)
        and item.expected_result != target.expected_result
    )
    substituted_result = RuleResult(
        **{
            **donor.expected_result.model_dump(mode="python"),
            "evaluation_id": target.test_case_id,
            "as_of": target.expected_result.as_of,
        }
    )
    substituted_case = RuleTestCaseResult(
        **{
            **target.model_dump(mode="python"),
            "actual_result": substituted_result,
            "expected_result": substituted_result,
            "status": TestCaseStatus.PASSED,
            "mismatch_fields": (),
        }
    )
    rule_results = (substituted_case, *report.rule_case_results[1:])
    changed = _rehash_report(
        report,
        rule_case_results=rule_results,
        coverage=build_coverage(
            report.candidate_rules, rule_results, report.aggregate_case_results
        ),
    )
    calls = 0

    def substituted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return _completed(changed)

    monkeypatch.setattr(runner_boundary, "run_candidate_tests", substituted)
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(candidate_outcome, **RUN_METADATA)
    _assert_error(
        raised, IperammortamentoRunnerReasonCode.EXPECTED_RESULT_BINDING_MISMATCH
    )
    assert calls == 1


def test_coordinated_aggregate_expected_result_substitution_is_rejected(
    candidate_outcome: CandidatePreparationOutcome,
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report = successful_envelope.test_report
    target = report.aggregate_case_results[0]
    donor = next(
        item
        for item in report.aggregate_case_results[1:]
        if item.actual_result != target.actual_result
    )
    retargeted_rules = tuple(
        RuleResult(
            **{
                **item.model_dump(mode="python"),
                "evaluation_id": target.test_case_id,
                "as_of": target.actual_result.as_of,
            }
        )
        for item in donor.rule_results
    )
    substituted_result = aggregate_results(
        retargeted_rules,
        EvaluationContext(
            evaluation_id=target.test_case_id,
            as_of=target.actual_result.as_of,
        ),
    )
    substituted_case = AggregateTestCaseResult(
        **{
            **target.model_dump(mode="python"),
            "actual_result": substituted_result,
            "expected_result": substituted_result,
            "rule_results": retargeted_rules,
            "status": TestCaseStatus.PASSED,
            "mismatch_fields": (),
        }
    )
    aggregate_cases = (substituted_case, *report.aggregate_case_results[1:])
    changed = _rehash_report(
        report,
        aggregate_case_results=aggregate_cases,
        coverage=build_coverage(
            report.candidate_rules, report.rule_case_results, aggregate_cases
        ),
    )
    calls = 0

    def substituted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return _completed(changed)

    monkeypatch.setattr(runner_boundary, "run_candidate_tests", substituted)
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(candidate_outcome, **RUN_METADATA)
    _assert_error(
        raised, IperammortamentoRunnerReasonCode.EXPECTED_RESULT_BINDING_MISMATCH
    )
    assert calls == 1


@pytest.mark.parametrize(
    "mutation",
    ("message", "observed", "evidence", "normative_reference", "expected"),
)
def test_aggregate_nested_result_tampering_hits_execution_vector_golden(
    candidate_outcome: CandidatePreparationOutcome,
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    original = successful_envelope.test_report
    changed = _tampered_aggregate_nested_report(original, mutation)
    assert changed.status is TestRunReportStatus.PASSED
    assert changed.total_case_count == changed.passed_case_count == 128
    assert changed.failed_case_count == 0
    assert changed.coverage.summary.direct_coverage_basis_points == 10_000
    assert changed.coverage.summary.execution_coverage_basis_points == 10_000
    assert tuple(
        (case.actual_result, case.expected_result, case.mismatch_fields)
        for case in changed.aggregate_case_results
    ) == tuple(
        (case.actual_result, case.expected_result, case.mismatch_fields)
        for case in original.aggregate_case_results
    )
    assert changed.test_report_sha256 != original.test_report_sha256
    assert execution_vector_sha256(changed) != EXPECTED_EXECUTION_VECTOR_SHA256

    calls = 0

    def substituted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return _completed(changed)

    monkeypatch.setattr(runner_boundary, "run_candidate_tests", substituted)
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(candidate_outcome, **RUN_METADATA)
    _assert_error(raised, IperammortamentoRunnerReasonCode.EXECUTION_VECTOR_MISMATCH)
    assert calls == 1


def test_report_catalog_and_golden_metric_mutations_are_rejected(
    candidate_outcome: CandidatePreparationOutcome,
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report = successful_envelope.test_report
    target_suite = report.candidate_suites[0]
    changed_hash = hashlib.sha256(b"changed-suite").hexdigest()
    changed_suite = target_suite.model_copy(
        update={"suite_semantic_sha256": changed_hash}
    )
    changed_results = tuple(
        item.model_copy(update={"suite_semantic_sha256": changed_hash})
        if item.suite_id == target_suite.suite_id
        else item
        for item in report.aggregate_case_results
    )
    changed_rule_results = tuple(
        item.model_copy(update={"suite_semantic_sha256": changed_hash})
        if item.suite_id == target_suite.suite_id
        else item
        for item in report.rule_case_results
    )
    catalog_changed = _rehash_report(
        report,
        candidate_suites=(changed_suite, *report.candidate_suites[1:]),
        rule_case_results=changed_rule_results,
        aggregate_case_results=changed_results,
    )
    monkeypatch.setattr(
        runner_boundary,
        "run_candidate_tests",
        lambda *a, **k: _completed(catalog_changed),
    )
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(candidate_outcome, **RUN_METADATA)
    _assert_error(
        raised, IperammortamentoRunnerReasonCode.CANDIDATE_REPORT_BINDING_MISMATCH
    )

    removed_suite = report.candidate_suites[0]
    rule_results = tuple(
        item for item in report.rule_case_results if item.suite_id != removed_suite.suite_id
    )
    aggregate_results = tuple(
        item
        for item in report.aggregate_case_results
        if item.suite_id != removed_suite.suite_id
    )
    suites = report.candidate_suites[1:]
    total = len(rule_results) + len(aggregate_results)
    coverage = build_coverage(report.candidate_rules, rule_results, aggregate_results)
    reduced = _rehash_report(
        report,
        candidate_suites=suites,
        total_case_count=total,
        passed_case_count=total,
        rule_case_results=rule_results,
        aggregate_case_results=aggregate_results,
        coverage=coverage,
    )
    monkeypatch.setattr(
        runner_boundary, "run_candidate_tests", lambda *a, **k: _completed(reduced)
    )
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(candidate_outcome, **RUN_METADATA)
    _assert_error(raised, IperammortamentoRunnerReasonCode.REPORT_GOLDEN_MISMATCH)


@pytest.mark.parametrize("mutation", ("foreign", "substituted", "hash"))
def test_incoherent_runner_outcome_is_rejected(
    candidate_outcome: CandidatePreparationOutcome,
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    if mutation == "foreign":
        supplied: object = object()
    elif mutation == "substituted":
        supplied = TestRunOutcome.model_construct(
            status=TestRunOutcomeStatus.COMPLETED,
            test_report=object(),
            blocking_findings=(),
        )
    else:
        report = successful_envelope.test_report.model_construct(
            **{
                **successful_envelope.test_report.__dict__,
                "test_report_sha256": "0" * 64,
            }
        )
        supplied = TestRunOutcome.model_construct(
            status=TestRunOutcomeStatus.COMPLETED,
            test_report=report,
            blocking_findings=(),
        )
    calls = 0

    def substituted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return supplied

    monkeypatch.setattr(runner_boundary, "run_candidate_tests", substituted)
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(candidate_outcome, **RUN_METADATA)
    _assert_error(raised, IperammortamentoRunnerReasonCode.RUN_OUTCOME_INCOHERENT)
    assert calls == 1


def test_cli_nominal_is_pure_canonical_json(
    candidate_outcome: CandidatePreparationOutcome,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary,
) -> None:
    payload = _outcome_json(candidate_outcome)
    _stdin(monkeypatch, payload)
    assert runner_cli.main(_runner_cli_args()) == 0
    first = capsysbinary.readouterr()
    assert first.err == b""
    assert first.out.endswith(b"\n")
    raw = json.loads(first.out)
    assert set(raw) == {"candidate", "test_report"}
    assert raw["candidate"]["candidate_sha256"] == CANDIDATE_SHA256
    assert raw["test_report"]["status"] == "PASSED"
    assert first.out == runner_cli._canonical_json(raw)

    _stdin(monkeypatch, payload)
    assert runner_cli.main(_runner_cli_args()) == 0
    second = capsysbinary.readouterr()
    assert second.err == b""
    assert second.out == first.out


def test_real_subprocess_pipe_candidate_cli_to_runner_cli() -> None:
    with subprocess.Popen(
        [
            sys.executable,
            "-m",
            "app.api.rule_packs.iperammortamento_candidate_snapshot_cli",
            *_candidate_cli_args(),
        ],
        cwd=REPOSITORY_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as candidate:
        assert candidate.stdout is not None
        runner = subprocess.run(
            [
                sys.executable,
                "-m",
                "app.api.rule_packs.iperammortamento_runner_cli",
                *_runner_cli_args(),
            ],
            cwd=REPOSITORY_ROOT,
            stdin=candidate.stdout,
            capture_output=True,
            check=False,
            timeout=60,
        )
        candidate.stdout.close()
        candidate_stderr = candidate.stderr.read() if candidate.stderr is not None else b""
        if candidate.stderr is not None:
            candidate.stderr.close()
        assert candidate.wait(timeout=60) == 0
    assert candidate_stderr == b""
    assert runner.returncode == 0
    assert runner.stderr == b""
    output = json.loads(runner.stdout)
    assert output["candidate"]["candidate_sha256"] == CANDIDATE_SHA256
    assert output["test_report"]["total_case_count"] == 128


@pytest.mark.parametrize(
    "payload",
    (
        b"",
        b"\xef\xbb\xbf{}",
        b"\xff",
        b"[]",
        b"{} trailing",
        b'{"candidate":{},"report":{},"extra":1}',
        b'{"candidate":{"candidate_id":"one","candidate_id":"two"},"report":{}}',
        b'{"candidate":NaN,"report":{}}',
        b'{"candidate":Infinity,"report":{}}',
        b'{"candidate":-Infinity,"report":{}}',
        b'{"candidate":1.5,"report":{}}',
        b'{"candidate":1e3,"report":{}}',
        b'"scalar"',
        b"1",
        b"true",
        b"null",
        pytest.param(
            b'{"candidate":' + b"9" * 5_000 + b',"report":{}}',
            id="pathological-integer",
        ),
        pytest.param(
            b'{"candidate":[' + b"0," * 20_000 + b'0],"report":{}}',
            id="expansive-array",
        ),
    ),
)
def test_cli_rejects_hostile_json_with_static_error(
    monkeypatch: pytest.MonkeyPatch, capsysbinary, payload: bytes
) -> None:
    _stdin(monkeypatch, payload)
    assert runner_cli.main(_runner_cli_args()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (runner_cli.STATIC_ERROR + "\n").encode()
    assert str(PACK_ROOT).encode() not in captured.err


def test_cli_rejects_oversized_and_deep_json(monkeypatch, capsysbinary) -> None:
    _stdin(monkeypatch, b"x" * (runner_cli.MAX_STDIN_BYTES + 1))
    assert runner_cli.main(_runner_cli_args()) == 1
    assert capsysbinary.readouterr().err == (runner_cli.STATIC_ERROR + "\n").encode()

    deep = (b'{"candidate":' + b"[" * 2_000 + b"0" + b"]" * 2_000 + b',"report":{}}')
    _stdin(monkeypatch, deep)
    assert runner_cli.main(_runner_cli_args()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (runner_cli.STATIC_ERROR + "\n").encode()


def test_cli_accepts_exact_limit_and_trailing_whitespace_and_rejects_one_more_byte(
    candidate_outcome: CandidatePreparationOutcome,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary,
) -> None:
    payload = _outcome_json(candidate_outcome)
    exact = payload + b" " * (runner_cli.MAX_STDIN_BYTES - len(payload))
    assert len(exact) == runner_cli.MAX_STDIN_BYTES
    _stdin(monkeypatch, exact)
    assert runner_cli.main(_runner_cli_args()) == 0
    accepted = capsysbinary.readouterr()
    assert accepted.err == b""
    assert json.loads(accepted.out)["test_report"]["status"] == "PASSED"

    _stdin(monkeypatch, exact + b" ")
    assert runner_cli.main(_runner_cli_args()) == 1
    rejected = capsysbinary.readouterr()
    assert rejected.out == b""
    assert rejected.err == (runner_cli.STATIC_ERROR + "\n").encode()


@pytest.mark.parametrize(
    "args",
    (
        (),
        ("--expected-candidate-id", "bad id"),
        _runner_cli_args(expected_candidate_sha256="A" * 64),
        _runner_cli_args(executed_at="not-a-timestamp"),
    ),
)
def test_cli_rejects_missing_and_malformed_arguments(
    candidate_outcome, monkeypatch, capsysbinary, args
) -> None:
    _stdin(monkeypatch, _outcome_json(candidate_outcome))
    expected_code = 1 if len(args) < 10 else 2
    assert runner_cli.main(args) == expected_code
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    expected = runner_cli.STATIC_ERROR if expected_code == 1 else runner_cli.STATIC_BLOCKED
    assert captured.err == (expected + "\n").encode()


class _RecordingBuffer:
    def __init__(self, mode: str) -> None:
        self.mode = mode
        self.calls = 0

    def write(self, payload: bytes) -> int:
        self.calls += 1
        if self.mode == "exception":
            raise OSError("transport unavailable")
        return len(payload) - 1

    def flush(self) -> None:
        pass


class _BinaryStdout:
    def __init__(self, buffer: _RecordingBuffer) -> None:
        self.buffer = buffer


@pytest.mark.parametrize("mode", ("exception", "short"))
def test_stdout_transport_uses_one_write(monkeypatch, mode: str) -> None:
    buffer = _RecordingBuffer(mode)
    monkeypatch.setattr(runner_cli.sys, "stdout", _BinaryStdout(buffer))
    with pytest.raises(OSError):
        runner_cli._write_stdout(b"{}\n")
    assert buffer.calls == 1


@pytest.mark.parametrize("mode", ("exception", "short"))
def test_main_handles_stdout_exception_and_short_write_without_retry(
    candidate_outcome: CandidatePreparationOutcome,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary,
    mode: str,
) -> None:
    _stdin(monkeypatch, _outcome_json(candidate_outcome))
    buffer = _RecordingBuffer(mode)
    monkeypatch.setattr(runner_cli.sys, "stdout", _BinaryStdout(buffer))
    assert runner_cli.main(_runner_cli_args()) == 1
    captured = capsysbinary.readouterr()
    assert captured.err == (runner_cli.STATIC_ERROR + "\n").encode()
    assert buffer.calls == 1


@pytest.mark.parametrize("mode", ("exception", "short"))
def test_main_transport_failure_with_unavailable_stderr_has_no_retry(
    candidate_outcome, monkeypatch, mode: str
) -> None:
    class BrokenStderr:
        def write(self, value: str) -> int:
            del value
            raise OSError("stderr unavailable")

    _stdin(monkeypatch, _outcome_json(candidate_outcome))
    buffer = _RecordingBuffer(mode)
    monkeypatch.setattr(runner_cli.sys, "stdout", _BinaryStdout(buffer))
    monkeypatch.setattr(runner_cli.sys, "stderr", BrokenStderr())
    assert runner_cli.main(_runner_cli_args()) == 1
    assert buffer.calls == 1


@pytest.mark.parametrize("failure", (KeyboardInterrupt(), SystemExit(7)))
def test_cli_does_not_intercept_process_control_exceptions(
    candidate_outcome, monkeypatch, failure: BaseException
) -> None:
    _stdin(monkeypatch, _outcome_json(candidate_outcome))

    def interrupted(*args, **kwargs):
        raise failure

    monkeypatch.setattr(runner_cli, "run_iperammortamento_candidate_snapshot", interrupted)
    with pytest.raises(type(failure)):
        runner_cli.main(_runner_cli_args())


def test_cli_does_not_write_files(
    candidate_outcome, monkeypatch, capsysbinary, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    _stdin(monkeypatch, _outcome_json(candidate_outcome))
    assert runner_cli.main(_runner_cli_args()) == 0
    assert capsysbinary.readouterr().err == b""
    assert tuple(tmp_path.iterdir()) == ()


def test_candidate_anchor_uses_constant_time_comparison() -> None:
    source = Path(runner_boundary.__file__).read_text(encoding="utf-8")
    assert "hmac.compare_digest(candidate.candidate_sha256" in source
    assert hmac.compare_digest(CANDIDATE_SHA256, CANDIDATE_SHA256)
