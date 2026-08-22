from __future__ import annotations

import copy
from pathlib import Path

import pytest
from pydantic import ValidationError
from rule_pack_builders import (
    prepared_candidate,
    prepared_candidate_with_rule_count,
    valid_aggregate_test_suite,
    valid_evidence,
    valid_rule_test_suite,
)

from app.models.candidate import PublicationCandidate
from app.models.rules import BindingLevel, LifecycleStatus, RuleResult
from app.models.runner import (
    AggregateResultMismatchField,
    RuleResultMismatchField,
    TestCaseStatus,
    TestRunBlockingReasonCode,
    TestRunOutcomeStatus,
    TestRunReportStatus,
)
from app.api.rule_packs import run_candidate_tests


def execute(candidate, **changes):
    metadata = {
        "run_id": "run-001",
        "executed_at": "2026-07-31T11:00:00Z",
        "executed_by": "tester-id",
    }
    metadata.update(changes)
    return run_candidate_tests(candidate, **metadata)


def aggregate_suite(*, rule_ids: tuple[str, ...] = ("IT.PIE.TEST.001",)):
    suite = valid_aggregate_test_suite()
    rule_case = valid_rule_test_suite()["cases"][0]  # type: ignore[index]
    case = suite["cases"][0]  # type: ignore[index]
    case["facts"] = copy.deepcopy(rule_case["facts"])  # type: ignore[index]
    expected = case["expected_result"]  # type: ignore[index]
    expected["total_rules"] = len(rule_ids)  # type: ignore[index]
    expected["counts"]["passed"] = len(rule_ids)  # type: ignore[index]
    expected["evaluated_rule_ids"] = list(rule_ids)  # type: ignore[index]
    expected["applicable_rule_ids"] = list(rule_ids)  # type: ignore[index]
    return suite


def test_rule_case_passes_and_preserves_complete_results(tmp_path: Path) -> None:
    candidate = prepared_candidate(tmp_path / "pack")
    original = candidate.model_dump(mode="json")
    outcome = execute(candidate)
    assert outcome.status is TestRunOutcomeStatus.COMPLETED
    assert outcome.test_report is not None
    report = outcome.test_report
    assert report.status is TestRunReportStatus.PASSED
    assert (report.total_case_count, report.passed_case_count, report.failed_case_count) == (
        1,
        1,
        0,
    )
    result = report.rule_case_results[0]
    assert result.status is TestCaseStatus.PASSED
    assert result.mismatch_fields == ()
    assert result.actual_result == result.expected_result
    assert candidate.model_dump(mode="json") == original
    assert candidate.rules[0].rule.lifecycle_status is LifecycleStatus.DRAFT
    assert candidate.rules[0].rule.binding_level is BindingLevel.UNVALIDATED


def test_runner_enforces_requirement_evidence_policy(tmp_path: Path) -> None:
    candidate = prepared_candidate(
        tmp_path / "pack",
        rule_changes={
            "requirement_evidence_policy": {
                "allowed_qualifications": [
                    {"source_type": "DOCUMENT", "extraction_method": "HUMAN_VERIFIED"}
                ]
            }
        },
    )
    outcome = execute(candidate)
    assert outcome.status is TestRunOutcomeStatus.COMPLETED
    report = outcome.test_report
    assert report is not None and report.status is TestRunReportStatus.FAILED
    result = report.rule_case_results[0]
    assert result.actual_result.state.value == "UNKNOWN"
    assert result.actual_result.reason_code.value == "EVIDENCE_NOT_QUALIFIED"
    assert result.actual_result.used_evidence_ids == ("ev-001",)


def test_runner_preserves_legacy_behavior_without_policy(tmp_path: Path) -> None:
    outcome = execute(prepared_candidate(tmp_path / "pack"))
    assert outcome.test_report is not None
    result = outcome.test_report.rule_case_results[0]
    assert result.actual_result.state.value == "PASS"
    assert result.actual_result.reason_code.value == "PREDICATE_SATISFIED"


def test_rule_case_mismatch_is_failed_not_blocked(tmp_path: Path) -> None:
    suite = valid_rule_test_suite()
    expected = suite["cases"][0]["expected_result"]  # type: ignore[index]
    expected.update(
        state="FAIL",
        reason_code="PREDICATE_NOT_SATISFIED",
        message="Requirement not satisfied.",
    )
    candidate = prepared_candidate(tmp_path / "pack", suites={"rules.yaml": suite})
    outcome = execute(candidate)
    assert outcome.status is TestRunOutcomeStatus.COMPLETED
    report = outcome.test_report
    assert report is not None and report.status is TestRunReportStatus.FAILED
    result = report.rule_case_results[0]
    assert result.status is TestCaseStatus.FAILED
    assert result.mismatch_fields == (
        RuleResultMismatchField.MESSAGE,
        RuleResultMismatchField.REASON_CODE,
        RuleResultMismatchField.STATE,
    )


def test_aggregate_case_passes_and_keeps_ordered_rule_results(tmp_path: Path) -> None:
    suites = {
        "rules.yaml": valid_rule_test_suite(),
        "aggregate.yaml": aggregate_suite(),
    }
    candidate = prepared_candidate(tmp_path / "pack", suites=suites)
    report = execute(candidate).test_report
    assert report is not None and report.status is TestRunReportStatus.PASSED
    result = report.aggregate_case_results[0]
    assert result.status is TestCaseStatus.PASSED
    assert result.actual_result == result.expected_result
    assert tuple(item.rule_id for item in result.rule_results) == ("IT.PIE.TEST.001",)


def test_aggregate_mismatch_is_failed_not_blocked(tmp_path: Path) -> None:
    suites = {
        "rules.yaml": valid_rule_test_suite(),
        "aggregate.yaml": valid_aggregate_test_suite(),
    }
    candidate = prepared_candidate(tmp_path / "pack", suites=suites)
    outcome = execute(candidate)
    assert outcome.status is TestRunOutcomeStatus.COMPLETED
    result = outcome.test_report.aggregate_case_results[0]  # type: ignore[union-attr]
    assert result.status is TestCaseStatus.FAILED
    assert AggregateResultMismatchField.AGGREGATE_STATE in result.mismatch_fields
    assert AggregateResultMismatchField.AGGREGATE_REASON_CODE in result.mismatch_fields


def test_direct_and_execution_coverage_are_separate(tmp_path: Path) -> None:
    ids = ("IT.PIE.TEST.001", "IT.PIE.TEST.002")
    candidate = prepared_candidate(
        tmp_path / "pack",
        suites={
            "rules.yaml": valid_rule_test_suite(),
            "aggregate.yaml": aggregate_suite(rule_ids=ids),
        },
        second_rule=True,
    )
    report = execute(candidate).test_report
    assert report is not None
    summary = report.coverage.summary
    assert summary.directly_covered_rule_ids == ("IT.PIE.TEST.001",)
    assert summary.directly_uncovered_rule_ids == ("IT.PIE.TEST.002",)
    assert summary.execution_covered_rule_ids == ids
    assert summary.execution_uncovered_rule_ids == ()
    assert summary.direct_coverage_basis_points == 5_000
    assert summary.execution_coverage_basis_points == 10_000
    second = report.coverage.per_rule[1]
    assert second.direct_case_count == 0
    assert second.aggregate_case_count == 1
    assert second.actual_rule_states
    assert second.actual_reason_codes


def test_multiple_suites_and_cases_have_deterministic_order(tmp_path: Path) -> None:
    first = valid_rule_test_suite()
    first["suite_id"] = "suite-z"
    second = valid_rule_test_suite()
    second["suite_id"] = "suite-a"
    case = second["cases"][0]  # type: ignore[index]
    case["test_case_id"] = "case-a"  # type: ignore[index]
    case["evaluation_context"]["evaluation_id"] = "case-a"  # type: ignore[index]
    case["expected_result"]["evaluation_id"] = "case-a"  # type: ignore[index]
    observation = case["facts"]["facts"][0]["observations"][0]  # type: ignore[index]
    observation["evidence"]["evidence_id"] = "ev-a"  # type: ignore[index]
    observation["value"]["value"] = "IT-99"  # type: ignore[index]
    expected = case["expected_result"]  # type: ignore[index]
    expected.update(
        state="FAIL",
        reason_code="PREDICATE_NOT_SATISFIED",
        message="Requirement not satisfied.",
        observed={"type": "string", "value": "IT-99"},
        used_evidence_ids=["ev-a"],
    )
    candidate = prepared_candidate(
        tmp_path / "pack",
        suites={"z.yaml": first, "a.yaml": second},
    )
    report = execute(candidate).test_report
    assert report is not None
    assert tuple(item.suite_id for item in report.rule_case_results) == (
        "suite-a",
        "suite-z",
    )
    assert report.status is TestRunReportStatus.PASSED


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("run_id", "invalid run"),
        ("executed_by", "invalid actor"),
        ("executed_at", "2026-07-31T11:00:00+00:00"),
        ("executed_at", "2026-07-31T11:00:00.000Z"),
    ),
)
def test_invalid_run_metadata_blocks(tmp_path: Path, field: str, value: str) -> None:
    outcome = execute(prepared_candidate(tmp_path / field), **{field: value})
    assert outcome.status is TestRunOutcomeStatus.BLOCKED
    assert outcome.test_report is None
    assert outcome.blocking_findings[0].reason_code is (
        TestRunBlockingReasonCode.RUN_METADATA_INVALID
    )


def test_candidate_hash_tampering_and_constructed_candidate_block(tmp_path: Path) -> None:
    candidate = prepared_candidate(tmp_path / "pack")
    tampered = PublicationCandidate.model_construct(
        **{**candidate.__dict__, "candidate_sha256": "0" * 64}
    )
    outcome = execute(tampered)
    assert outcome.status is TestRunOutcomeStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is (
        TestRunBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT
    )

    constructed = PublicationCandidate.model_construct(**{**candidate.__dict__, "rules": ()})
    assert execute(constructed).status is TestRunOutcomeStatus.BLOCKED


def test_non_ready_constructed_candidate_uses_specific_finding(tmp_path: Path) -> None:
    candidate = prepared_candidate(tmp_path / "pack")
    constructed = PublicationCandidate.model_construct(**{**candidate.__dict__, "status": "DRAFT"})
    outcome = execute(constructed)
    assert outcome.blocking_findings[0].reason_code is (
        TestRunBlockingReasonCode.CANDIDATE_NOT_READY
    )


def test_foreign_object_without_status_is_input_incoherent() -> None:
    outcome = execute(object())  # type: ignore[arg-type]
    assert outcome.status is TestRunOutcomeStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is (
        TestRunBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT
    )


def test_hostile_status_property_is_sanitized() -> None:
    marker = "SECRET hostile status marker"

    class Hostile:
        @property
        def status(self):
            raise RuntimeError(marker)

    outcome = execute(Hostile())  # type: ignore[arg-type]
    assert outcome.blocking_findings[0].reason_code is (
        TestRunBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT
    )
    assert marker not in outcome.model_dump_json()


def test_hostile_candidate_serialization_is_sanitized() -> None:
    marker = "SECRET serialization marker"

    class Hostile:
        status = "READY_FOR_TEST"

        def model_dump_json(self):
            raise RuntimeError(marker)

    outcome = execute(Hostile())  # type: ignore[arg-type]
    assert outcome.blocking_findings[0].reason_code is (
        TestRunBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT
    )
    assert marker not in outcome.model_dump_json()


def test_same_path_applicability_blocks_before_execution(tmp_path: Path) -> None:
    candidate = prepared_candidate(
        tmp_path / "pack",
        rule_changes={
            "applicability": {
                "mode": "predicate",
                "fact_path": "operating_unit.region_code",
                "operator": "equals",
                "expected": {"type": "string", "value": "IT-21"},
            }
        },
    )
    outcome = execute(candidate)
    assert outcome.status is TestRunOutcomeStatus.BLOCKED
    assert outcome.test_report is None
    assert outcome.blocking_findings[0].reason_code is (
        TestRunBlockingReasonCode.SAME_PATH_APPLICABILITY_UNSUPPORTED
    )


def test_different_path_predicate_applicability_executes(tmp_path: Path) -> None:
    suite = valid_rule_test_suite()
    case = suite["cases"][0]  # type: ignore[index]
    case["facts"]["facts"].append(  # type: ignore[index]
        {
            "path": "company.active",
            "observations": [
                {
                    "value": {"type": "boolean", "value": True},
                    "evidence": valid_evidence("ev-active"),
                    "observed_at": "2026-07-30T10:00:00Z",
                    "effective_date": None,
                    "observation_version": "test-v1",
                }
            ],
        }
    )
    expected = case["expected_result"]  # type: ignore[index]
    expected["applicability_evidence_ids"] = ["ev-active"]  # type: ignore[index]
    expected["used_evidence_ids"] = ["ev-001", "ev-active"]  # type: ignore[index]
    candidate = prepared_candidate(
        tmp_path / "pack",
        suites={"rules.yaml": suite},
        rule_changes={
            "applicability": {
                "mode": "predicate",
                "fact_path": "company.active",
                "operator": "equals",
                "expected": {"type": "boolean", "value": True},
            }
        },
    )
    outcome = execute(candidate)
    assert outcome.status is TestRunOutcomeStatus.COMPLETED
    assert outcome.test_report is not None
    assert outcome.test_report.status is TestRunReportStatus.PASSED


def test_runner_accepts_valid_candidate_with_100_rules(tmp_path: Path) -> None:
    candidate = prepared_candidate_with_rule_count(tmp_path / "pack-100", 100)
    outcome = execute(candidate)
    assert outcome.status is TestRunOutcomeStatus.COMPLETED
    assert outcome.test_report is not None
    assert outcome.test_report.coverage.summary.total_rules == 100


def test_runner_rejects_valid_candidate_with_101_rules_before_evaluation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    candidate = prepared_candidate_with_rule_count(tmp_path / "pack-101", 101)
    called = False

    def forbidden(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("evaluate_rule must not be called")

    monkeypatch.setattr("app.api.rule_packs.runner.evaluate_rule", forbidden)
    outcome = execute(candidate)
    assert outcome.status is TestRunOutcomeStatus.BLOCKED
    assert outcome.test_report is None
    assert outcome.blocking_findings[0].reason_code is (
        TestRunBlockingReasonCode.CANDIDATE_RULE_LIMIT_EXCEEDED
    )
    assert not called


def test_temporary_rule_is_never_serialized_in_report(tmp_path: Path) -> None:
    report = execute(prepared_candidate(tmp_path / "pack")).test_report
    assert report is not None
    serialized = report.model_dump_json()
    assert '"lifecycle_status":"APPROVED"' not in serialized
    assert '"binding_level":"VALIDATED"' not in serialized
    assert "rules/RULE-001.yaml" not in serialized


def test_unexpected_engine_error_is_sanitized_without_partial_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = "SENSITIVE exception payload C:/secret/customer.yaml"

    def fail(*args, **kwargs):
        raise RuntimeError(marker)

    monkeypatch.setattr("app.api.rule_packs.runner.evaluate_rule", fail)
    outcome = execute(prepared_candidate(tmp_path / "pack"))
    assert outcome.status is TestRunOutcomeStatus.BLOCKED
    assert outcome.test_report is None
    serialized = outcome.model_dump_json()
    assert marker not in serialized
    assert "Traceback" not in serialized
    assert outcome.blocking_findings[0].reason_code is (
        TestRunBlockingReasonCode.TEST_EXECUTION_ERROR
    )


def test_temporary_conversion_failure_is_sanitized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    candidate = prepared_candidate(tmp_path / "pack")

    def fail(*args, **kwargs):
        raise ValidationError.from_exception_data("secret", [])

    monkeypatch.setattr("app.api.rule_packs.runner.Rule.model_validate_json", fail)
    outcome = execute(candidate)
    assert outcome.test_report is None
    assert outcome.blocking_findings[0].reason_code is (
        TestRunBlockingReasonCode.TEMPORARY_RULE_CONVERSION_FAILED
    )


def test_report_build_failure_is_sanitized(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    marker = "SENSITIVE report exception"

    def fail(*args, **kwargs):
        raise RuntimeError(marker)

    monkeypatch.setattr("app.api.rule_packs.runner._completed", fail)
    outcome = execute(prepared_candidate(tmp_path / "pack"))
    assert outcome.test_report is None
    assert marker not in outcome.model_dump_json()
    assert outcome.blocking_findings[0].reason_code is (
        TestRunBlockingReasonCode.TEST_REPORT_BUILD_FAILED
    )


def test_aggregate_rule_result_corruption_blocks_report_model(tmp_path: Path) -> None:
    candidate = prepared_candidate(
        tmp_path / "pack",
        suites={
            "rules.yaml": valid_rule_test_suite(),
            "aggregate.yaml": aggregate_suite(),
        },
    )
    report = execute(candidate).test_report
    assert report is not None
    aggregate = report.aggregate_case_results[0]
    corrupt = RuleResult.model_construct(
        **{**aggregate.rule_results[0].__dict__, "rule_id": "IT.PIE.TEST.999"}
    )
    payload = aggregate.model_dump()
    payload["rule_results"] = (corrupt,)
    with pytest.raises(ValidationError):
        type(aggregate).model_validate(payload)
