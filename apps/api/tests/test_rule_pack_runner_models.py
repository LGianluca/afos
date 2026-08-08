from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from rule_pack_builders import (
    passing_aggregate_test_suite,
    prepared_candidate,
    valid_rule_test_suite,
)

from afos_api.rule_packs import run_candidate_tests
from afos_api.rule_packs.runner_hashes import test_report_record_sha256 as report_record_sha256
from afos_api.rule_packs.runner_models import (
    BLOCKING_MESSAGES,
    AggregateTestCaseResult,
    RuleResultMismatchField,
    TestCaseStatus,
    TestRunBlockingReasonCode,
    TestRunFinding,
    TestRunFindingSeverity,
    TestRunOutcome,
    TestRunOutcomeStatus,
    TestRunReport,
    TestRunReportStatus,
    aggregate_result_mismatches,
    build_coverage,
)
from afos_api.rules import EvaluationContext, aggregate_results


def completed_report(tmp_path: Path) -> TestRunReport:
    candidate = prepared_candidate(tmp_path / "pack")
    outcome = run_candidate_tests(
        candidate,
        run_id="run-models",
        executed_at="2026-07-31T12:00:00Z",
        executed_by="tester-id",
    )
    assert outcome.test_report is not None
    return outcome.test_report


def rehash(payload: dict) -> dict:
    changed = copy.deepcopy(payload)
    changed.pop("test_report_sha256", None)
    changed["test_report_sha256"] = report_record_sha256(**changed)
    return changed


def test_models_are_frozen_strict_and_extra_forbidden(tmp_path: Path) -> None:
    report = completed_report(tmp_path)
    with pytest.raises(ValidationError):
        report.run_id = "changed"  # type: ignore[misc]
    payload = report.model_dump(mode="json")
    payload["unexpected"] = True
    with pytest.raises(ValidationError):
        TestRunReport.model_validate(payload)


def test_outcome_rejects_completed_without_report_and_blocked_with_report(
    tmp_path: Path,
) -> None:
    report = completed_report(tmp_path)
    finding = TestRunFinding(
        reason_code=TestRunBlockingReasonCode.TEST_EXECUTION_ERROR,
        message=BLOCKING_MESSAGES[TestRunBlockingReasonCode.TEST_EXECUTION_ERROR],
    )
    with pytest.raises(ValidationError):
        TestRunOutcome(
            status=TestRunOutcomeStatus.COMPLETED,
            test_report=None,
            blocking_findings=(),
        )
    with pytest.raises(ValidationError):
        TestRunOutcome(
            status=TestRunOutcomeStatus.BLOCKED,
            test_report=report,
            blocking_findings=(finding,),
        )


def test_finding_requires_closed_code_static_message_and_error_severity() -> None:
    code = TestRunBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT
    finding = TestRunFinding(reason_code=code, message=BLOCKING_MESSAGES[code])
    assert finding.severity is TestRunFindingSeverity.ERROR
    with pytest.raises(ValidationError):
        TestRunFinding(reason_code=code, message="dynamic user payload")
    with pytest.raises(ValidationError):
        TestRunFinding.model_validate(
            {"reason_code": "UNKNOWN_CODE", "message": "unknown", "severity": "ERROR"}
        )


@pytest.mark.parametrize(
    "mutation",
    (
        "passed-status-with-failure",
        "failed-status-without-failure",
        "counter",
        "coverage",
        "duplicate-case",
        "unknown-suite",
        "wrong-rule",
    ),
)
def test_hash_coherent_report_attacks_are_rejected(tmp_path: Path, mutation: str) -> None:
    report = completed_report(tmp_path)
    payload = report.model_dump(mode="json")
    if mutation == "passed-status-with-failure":
        payload["rule_case_results"][0]["status"] = "FAILED"
        payload["rule_case_results"][0]["mismatch_fields"] = ["message"]
        payload["rule_case_results"][0]["expected_result"]["message"] = "other"
    elif mutation == "failed-status-without-failure":
        payload["status"] = "FAILED"
    elif mutation == "counter":
        payload["passed_case_count"] = 0
        payload["failed_case_count"] = 1
    elif mutation == "coverage":
        payload["coverage"]["summary"]["direct_coverage_basis_points"] = 0
    elif mutation == "duplicate-case":
        payload["rule_case_results"].append(copy.deepcopy(payload["rule_case_results"][0]))
        payload["total_case_count"] = 2
        payload["passed_case_count"] = 2
    elif mutation == "unknown-suite":
        payload["rule_case_results"][0]["suite_id"] = "missing-suite"
    else:
        payload["rule_case_results"][0]["rule_id"] = "IT.PIE.TEST.999"
    with pytest.raises(ValidationError):
        TestRunReport.model_validate_json(json.dumps(rehash(payload)))


def test_hash_coherent_global_declared_case_duplicate_is_rejected(
    tmp_path: Path,
) -> None:
    report = completed_report(tmp_path)
    payload = report.model_dump(mode="json")
    duplicate_suite = copy.deepcopy(payload["candidate_suites"][0])
    duplicate_suite["suite_id"] = "suite-z"
    payload["candidate_suites"] = sorted(
        [*payload["candidate_suites"], duplicate_suite],
        key=lambda item: (item["kind"], item["suite_id"]),
    )
    payload["rule_case_results"] = [copy.deepcopy(payload["rule_case_results"][0])]
    payload["total_case_count"] = 1
    payload["passed_case_count"] = 1
    payload["failed_case_count"] = 0
    payload["coverage"] = copy.deepcopy(payload["coverage"])
    with pytest.raises(ValidationError, match="globally unique"):
        TestRunReport.model_validate_json(json.dumps(rehash(payload)))


@pytest.mark.parametrize("value", ("", "   ", "\t", "\n"))
def test_hash_coherent_blank_measure_version_is_rejected(tmp_path: Path, value: str) -> None:
    payload = completed_report(tmp_path).model_dump(mode="json")
    payload["measure_version"] = value
    with pytest.raises(ValidationError):
        TestRunReport.model_validate_json(json.dumps(rehash(payload)))


def test_non_blank_measure_version_preserves_whitespace(tmp_path: Path) -> None:
    payload = completed_report(tmp_path).model_dump(mode="json")
    payload["measure_version"] = "  version 1  "
    rebuilt = TestRunReport.model_validate_json(json.dumps(rehash(payload)))
    assert rebuilt.measure_version == "  version 1  "


def test_hash_coherent_incomplete_aggregate_rule_results_are_rejected(
    tmp_path: Path,
) -> None:
    rule_ids = ("IT.PIE.TEST.001", "IT.PIE.TEST.002")
    candidate = prepared_candidate(
        tmp_path / "pack",
        suites={
            "rules.yaml": valid_rule_test_suite(),
            "aggregate.yaml": passing_aggregate_test_suite(rule_ids),
        },
        second_rule=True,
    )
    report = run_candidate_tests(
        candidate,
        run_id="run-aggregate-attack",
        executed_at="2026-07-31T12:00:00Z",
        executed_by="tester-id",
    ).test_report
    assert report is not None
    original = report.aggregate_case_results[0]
    remaining = original.rule_results[:1]
    context = EvaluationContext(
        evaluation_id=original.actual_result.evaluation_id,
        as_of=original.actual_result.as_of,
    )
    manipulated_actual = aggregate_results(remaining, context)
    mismatches = aggregate_result_mismatches(manipulated_actual, original.expected_result)
    manipulated_case = AggregateTestCaseResult(
        suite_id=original.suite_id,
        test_case_id=original.test_case_id,
        test_case_semantic_sha256=original.test_case_semantic_sha256,
        suite_semantic_sha256=original.suite_semantic_sha256,
        status=TestCaseStatus.FAILED,
        actual_result=manipulated_actual,
        expected_result=original.expected_result,
        rule_results=remaining,
        mismatch_fields=mismatches,
    )
    values = {
        name: getattr(report, name)
        for name in TestRunReport.model_fields
        if name != "test_report_sha256"
    }
    values.update(
        status=TestRunReportStatus.FAILED,
        passed_case_count=1,
        failed_case_count=1,
        aggregate_case_results=(manipulated_case,),
        coverage=build_coverage(
            report.candidate_rules,
            report.rule_case_results,
            (manipulated_case,),
        ),
    )
    digest = report_record_sha256(**values)
    with pytest.raises(ValidationError, match="candidate rule identities"):
        TestRunReport(**values, test_report_sha256=digest)


def test_case_result_rejects_contradictory_status_and_mismatches(tmp_path: Path) -> None:
    result = completed_report(tmp_path).rule_case_results[0]
    payload = result.model_dump(mode="json")
    payload["status"] = TestCaseStatus.FAILED.value
    payload["mismatch_fields"] = []
    with pytest.raises(ValidationError):
        type(result).model_validate_json(json.dumps(payload))

    payload = result.model_dump(mode="json")
    payload["mismatch_fields"] = [RuleResultMismatchField.MESSAGE.value]
    with pytest.raises(ValidationError):
        type(result).model_validate_json(json.dumps(payload))


def test_case_result_rejects_unordered_mismatch_fields(tmp_path: Path) -> None:
    suite = valid_rule_test_suite()
    expected = suite["cases"][0]["expected_result"]  # type: ignore[index]
    expected.update(
        state="FAIL",
        reason_code="PREDICATE_NOT_SATISFIED",
        message="Requirement not satisfied.",
    )
    candidate = prepared_candidate(tmp_path / "pack", suites={"rules.yaml": suite})
    report = run_candidate_tests(
        candidate,
        run_id="run-failed",
        executed_at="2026-07-31T12:00:00Z",
        executed_by="tester-id",
    ).test_report
    assert report is not None
    result = report.rule_case_results[0]
    payload = result.model_dump(mode="json")
    payload["mismatch_fields"].reverse()
    with pytest.raises(ValidationError, match="ordered"):
        type(result).model_validate_json(json.dumps(payload))


def test_report_rejects_tampered_hash_and_noncanonical_timestamp(tmp_path: Path) -> None:
    report = completed_report(tmp_path)
    payload = report.model_dump(mode="json")
    payload["test_report_sha256"] = "0" * 64
    with pytest.raises(ValidationError, match="hash mismatch"):
        TestRunReport.model_validate_json(json.dumps(payload))

    payload = report.model_dump(mode="json")
    payload["executed_at"] = "2026-07-31T12:00:00+00:00"
    with pytest.raises(ValidationError):
        TestRunReport.model_validate_json(json.dumps(rehash(payload)))


def test_report_json_round_trip_revalidates_everything(tmp_path: Path) -> None:
    report = completed_report(tmp_path)
    assert TestRunReport.model_validate_json(report.model_dump_json()) == report
