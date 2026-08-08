from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from rule_pack_builders import (
    completed_test_report,
    passing_aggregate_test_suite,
    prepared_candidate,
    valid_publication_policy,
    valid_rule_test_suite,
)

from afos_api.rule_packs import evaluate_publication_policy
from afos_api.rule_packs.publication_policy_hashes import (
    publication_policy_record_sha256,
)
from afos_api.rule_packs.publication_policy_models import (
    PublicationPolicyBlockingReasonCode,
    PublicationPolicyDecision,
    PublicationPolicyOutcomeStatus,
    PublicationPolicyV0,
    PublicationPolicyViolationCode,
)
from afos_api.rule_packs.runner_hashes import (
    test_report_record_sha256 as report_record_sha256,
)
from afos_api.rule_packs.runner_models import TestRunReport
from afos_api.rules import (
    AggregateReasonCode,
    AggregateState,
    ReasonCode,
    RuleState,
)


def evaluate(candidate, report, policy=None, **metadata):
    values = {
        "evaluation_id": "evaluation-001",
        "evaluated_at": "2026-07-31T12:00:00Z",
        "evaluated_by": "reviewer-id",
    }
    values.update(metadata)
    return evaluate_publication_policy(
        candidate,
        report,
        policy or valid_publication_policy(),
        **values,
    )


def rehashed_report(report, **changes):
    payload = report.model_dump(mode="json")
    payload.update(copy.deepcopy(changes))
    payload.pop("test_report_sha256", None)
    payload["test_report_sha256"] = report_record_sha256(**payload)
    return TestRunReport.model_validate_json(json.dumps(payload))


def test_satisfied_policy_produces_completed_hash_bound_evaluation(tmp_path: Path) -> None:
    candidate = prepared_candidate(tmp_path / "pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy(
        minimum_direct_coverage_basis_points=10_000,
        minimum_execution_coverage_basis_points=10_000,
        minimum_direct_cases_per_rule=1,
        required_direct_rule_states_per_rule=(RuleState.PASS,),
        required_direct_reason_codes_per_rule=(ReasonCode.PREDICATE_SATISFIED,),
        target_pack_id=candidate.pack_id,
        target_pack_version=candidate.pack_version,
        target_measure_id=candidate.measure_id,
        target_measure_version=candidate.measure_version,
    )
    outcome = evaluate(candidate, report, policy)
    assert outcome.status is PublicationPolicyOutcomeStatus.COMPLETED
    assert outcome.blocking_findings == ()
    assert outcome.evaluation is not None
    assert outcome.evaluation.decision is PublicationPolicyDecision.SATISFIED
    assert outcome.evaluation.violations == ()
    assert outcome.evaluation.candidate_sha256 == candidate.candidate_sha256
    assert outcome.evaluation.test_report_sha256 == report.test_report_sha256
    assert outcome.evaluation.policy_sha256 == policy.policy_sha256


def test_failed_report_is_not_satisfied_not_blocked(tmp_path: Path) -> None:
    suite = valid_rule_test_suite()
    expected = suite["cases"][0]["expected_result"]  # type: ignore[index]
    expected.update(
        state="FAIL",
        reason_code="PREDICATE_NOT_SATISFIED",
        message="Requirement not satisfied.",
    )
    candidate = prepared_candidate(tmp_path / "pack", suites={"rules.yaml": suite})
    outcome = evaluate(candidate, completed_test_report(candidate))
    assert outcome.status is PublicationPolicyOutcomeStatus.COMPLETED
    assert outcome.evaluation is not None
    assert outcome.evaluation.decision is PublicationPolicyDecision.NOT_SATISFIED
    assert tuple(item.reason_code for item in outcome.evaluation.violations) == (
        PublicationPolicyViolationCode.TEST_REPORT_NOT_PASSED,
    )


@pytest.mark.parametrize(
    ("policy_changes", "expected_code"),
    (
        (
            {"minimum_direct_coverage_basis_points": 10_000},
            PublicationPolicyViolationCode.DIRECT_COVERAGE_BELOW_MINIMUM,
        ),
        (
            {"minimum_execution_coverage_basis_points": 10_000},
            PublicationPolicyViolationCode.EXECUTION_COVERAGE_BELOW_MINIMUM,
        ),
        (
            {"minimum_direct_cases_per_rule": 2},
            PublicationPolicyViolationCode.DIRECT_CASE_COUNT_BELOW_MINIMUM,
        ),
        (
            {"required_direct_rule_states_per_rule": (RuleState.FAIL,)},
            PublicationPolicyViolationCode.REQUIRED_DIRECT_RULE_STATE_MISSING,
        ),
        (
            {"required_direct_reason_codes_per_rule": (ReasonCode.MISSING_FACT,)},
            PublicationPolicyViolationCode.REQUIRED_DIRECT_REASON_CODE_MISSING,
        ),
        (
            {"minimum_aggregate_case_count": 1},
            PublicationPolicyViolationCode.AGGREGATE_CASE_COUNT_BELOW_MINIMUM,
        ),
        (
            {"required_aggregate_states": (AggregateState.ELIGIBLE,)},
            PublicationPolicyViolationCode.REQUIRED_AGGREGATE_STATE_MISSING,
        ),
        (
            {
                "required_aggregate_reason_codes": (
                    AggregateReasonCode.ALL_APPLICABLE_RULES_PASSED,
                )
            },
            PublicationPolicyViolationCode.REQUIRED_AGGREGATE_REASON_CODE_MISSING,
        ),
    ),
)
def test_each_policy_condition_can_be_not_satisfied(
    tmp_path: Path,
    policy_changes: dict[str, object],
    expected_code: PublicationPolicyViolationCode,
) -> None:
    coverage_check = (
        "minimum_direct_coverage_basis_points" in policy_changes
        or "minimum_execution_coverage_basis_points" in policy_changes
    )
    candidate = prepared_candidate(
        tmp_path / expected_code.value,
        second_rule=coverage_check,
    )
    report = completed_test_report(candidate)
    outcome = evaluate(candidate, report, valid_publication_policy(**policy_changes))
    assert outcome.status is PublicationPolicyOutcomeStatus.COMPLETED
    assert outcome.evaluation is not None
    assert expected_code in {item.reason_code for item in outcome.evaluation.violations}


def test_multiple_violations_are_deduplicated_and_ordered(tmp_path: Path) -> None:
    candidate = prepared_candidate(tmp_path / "pack")
    policy = valid_publication_policy(
        minimum_direct_cases_per_rule=2,
        minimum_aggregate_case_count=1,
        required_direct_rule_states_per_rule=(RuleState.FAIL,),
    )
    evaluation = evaluate(candidate, completed_test_report(candidate), policy).evaluation
    assert evaluation is not None
    keys = tuple((item.reason_code.value, item.subject_id or "") for item in evaluation.violations)
    assert keys == tuple(sorted(set(keys)))


def test_aggregate_policy_conditions_are_satisfied(tmp_path: Path) -> None:
    candidate = prepared_candidate(
        tmp_path / "pack",
        suites={
            "rules.yaml": valid_rule_test_suite(),
            "aggregate.yaml": passing_aggregate_test_suite(),
        },
    )
    policy = valid_publication_policy(
        minimum_aggregate_case_count=1,
        required_aggregate_states=(AggregateState.ELIGIBLE,),
        required_aggregate_reason_codes=(
            AggregateReasonCode.ALL_APPLICABLE_RULES_PASSED,
        ),
    )
    evaluation = evaluate(candidate, completed_test_report(candidate), policy).evaluation
    assert evaluation is not None
    assert evaluation.decision is PublicationPolicyDecision.SATISFIED


@pytest.mark.parametrize(
    "scope_changes",
    (
        {"target_pack_id": "OTHER.PACK"},
        {"target_pack_id": "IT.PIE.TEST", "target_pack_version": "9.9.9"},
        {"target_measure_id": "OTHER.MEASURE"},
        {"target_measure_id": "IT.PIE.TEST", "target_measure_version": "other"},
    ),
)
def test_wrong_pack_or_measure_scope_blocks(
    tmp_path: Path, scope_changes: dict[str, object]
) -> None:
    candidate = prepared_candidate(tmp_path / str(len(scope_changes)))
    outcome = evaluate(
        candidate,
        completed_test_report(candidate),
        valid_publication_policy(**scope_changes),
    )
    assert outcome.status is PublicationPolicyOutcomeStatus.BLOCKED
    assert outcome.evaluation is None
    assert outcome.blocking_findings[0].reason_code is (
        PublicationPolicyBlockingReasonCode.POLICY_SCOPE_MISMATCH
    )


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("candidate_id", "candidate-other"),
        ("candidate_sha256", "0" * 64),
        ("pack_id", "OTHER.PACK"),
        ("pack_version", "9.9.9"),
        ("measure_id", "OTHER.MEASURE"),
        ("measure_version", "other-version"),
    ),
)
def test_candidate_report_identity_mismatch_blocks(
    tmp_path: Path, field: str, value: str
) -> None:
    candidate = prepared_candidate(tmp_path / field)
    report = rehashed_report(completed_test_report(candidate), **{field: value})
    outcome = evaluate(candidate, report)
    assert outcome.status is PublicationPolicyOutcomeStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is (
        PublicationPolicyBlockingReasonCode.CANDIDATE_REPORT_IDENTITY_MISMATCH
    )


@pytest.mark.parametrize(
    "attack",
    ("suite-id", "suite-hash", "case-id", "case-hash"),
)
def test_suite_and_case_catalog_mismatch_blocks(tmp_path: Path, attack: str) -> None:
    candidate = prepared_candidate(tmp_path / attack)
    report = completed_test_report(candidate)
    suites = report.model_dump(mode="json")["candidate_suites"]
    results = report.model_dump(mode="json")["rule_case_results"]
    if attack == "suite-id":
        suites[0]["suite_id"] = "changed-suite"
        results[0]["suite_id"] = "changed-suite"
    elif attack == "suite-hash":
        suites[0]["suite_semantic_sha256"] = "0" * 64
        results[0]["suite_semantic_sha256"] = "0" * 64
    elif attack == "case-id":
        suites[0]["test_cases"][0]["test_case_id"] = "changed-case"
        results[0]["test_case_id"] = "changed-case"
        results[0]["actual_result"]["evaluation_id"] = "changed-case"
        results[0]["expected_result"]["evaluation_id"] = "changed-case"
    else:
        suites[0]["test_cases"][0]["semantic_sha256"] = "0" * 64
        results[0]["test_case_semantic_sha256"] = "0" * 64
    payload = report.model_dump(mode="json")
    payload["candidate_suites"] = suites
    payload["rule_case_results"] = results
    if attack == "case-id":
        payload["coverage"]["per_rule"][0]["direct_test_case_ids"] = ["changed-case"]
    payload.pop("test_report_sha256")
    payload["test_report_sha256"] = report_record_sha256(**payload)
    changed = TestRunReport.model_validate_json(json.dumps(payload))
    outcome = evaluate(candidate, changed)
    assert outcome.blocking_findings[0].reason_code is (
        PublicationPolicyBlockingReasonCode.CANDIDATE_REPORT_CATALOG_MISMATCH
    )


def test_candidate_rule_catalog_mismatch_blocks(tmp_path: Path) -> None:
    original = prepared_candidate(tmp_path / "original")
    alternate = prepared_candidate(
        tmp_path / "alternate",
        second_rule=True,
        suites={"rules.yaml": valid_rule_test_suite()},
    )
    report = rehashed_report(
        completed_test_report(original),
        candidate_id=alternate.candidate_id,
        candidate_sha256=alternate.candidate_sha256,
        pack_id=alternate.pack_id,
        pack_version=alternate.pack_version,
        measure_id=alternate.measure_id,
        measure_version=alternate.measure_version,
    )
    outcome = evaluate(alternate, report)
    assert outcome.blocking_findings[0].reason_code is (
        PublicationPolicyBlockingReasonCode.CANDIDATE_REPORT_CATALOG_MISMATCH
    )


def test_candidate_suite_kind_and_extra_suite_catalog_mismatch_blocks(tmp_path: Path) -> None:
    original = prepared_candidate(tmp_path / "original-kind")
    alternate = prepared_candidate(
        tmp_path / "alternate-kind",
        suites={
            "rules.yaml": valid_rule_test_suite(),
            "aggregate.yaml": passing_aggregate_test_suite(),
        },
    )
    report = rehashed_report(
        completed_test_report(original),
        candidate_id=alternate.candidate_id,
        candidate_sha256=alternate.candidate_sha256,
    )
    outcome = evaluate(alternate, report)
    assert outcome.blocking_findings[0].reason_code is (
        PublicationPolicyBlockingReasonCode.CANDIDATE_REPORT_CATALOG_MISMATCH
    )


@pytest.mark.parametrize(
    ("kind", "expected_code"),
    (
        ("candidate", PublicationPolicyBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT),
        ("report", PublicationPolicyBlockingReasonCode.INPUT_TEST_REPORT_INCOHERENT),
        ("policy", PublicationPolicyBlockingReasonCode.INPUT_POLICY_INCOHERENT),
    ),
)
def test_hostile_inputs_and_serialization_errors_are_sanitized(
    tmp_path: Path,
    kind: str,
    expected_code: PublicationPolicyBlockingReasonCode,
) -> None:
    marker = "SECRET C:/customer/document.yaml"

    class Hostile:
        def model_dump_json(self):
            raise RuntimeError(marker)

    candidate = prepared_candidate(tmp_path / kind)
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    inputs = {"candidate": candidate, "report": report, "policy": policy}
    inputs[kind] = Hostile()
    outcome = evaluate(inputs["candidate"], inputs["report"], inputs["policy"])
    assert outcome.blocking_findings[0].reason_code is expected_code
    assert marker not in outcome.model_dump_json()


def test_hostile_model_dump_property_is_sanitized(tmp_path: Path) -> None:
    marker = "SECRET hostile property"

    class Hostile:
        @property
        def model_dump_json(self):
            raise RuntimeError(marker)

    candidate = prepared_candidate(tmp_path / "pack")
    outcome = evaluate(Hostile(), completed_test_report(candidate))
    assert outcome.status is PublicationPolicyOutcomeStatus.BLOCKED
    assert marker not in outcome.model_dump_json()


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("evaluation_id", "invalid id"),
        ("evaluated_by", "invalid actor"),
        ("evaluated_at", "2026-07-31T12:00:00+00:00"),
        ("evaluated_at", "2026-07-31T12:00:00.000Z"),
    ),
)
def test_invalid_metadata_and_timestamp_block(
    tmp_path: Path, field: str, value: str
) -> None:
    candidate = prepared_candidate(tmp_path / field)
    outcome = evaluate(candidate, completed_test_report(candidate), **{field: value})
    assert outcome.blocking_findings[0].reason_code is (
        PublicationPolicyBlockingReasonCode.EVALUATION_METADATA_INVALID
    )


def test_unsupported_contract_version_blocks(tmp_path: Path) -> None:
    candidate = prepared_candidate(tmp_path / "pack")
    policy_payload = valid_publication_policy().model_dump(mode="json")
    policy_payload["runner_contract_version"] = "afos.future-runner/v9"
    policy_payload.pop("policy_sha256")
    policy_payload["policy_sha256"] = publication_policy_record_sha256(**policy_payload)
    policy = PublicationPolicyV0.model_validate_json(json.dumps(policy_payload))
    outcome = evaluate(candidate, completed_test_report(candidate), policy)
    assert outcome.blocking_findings[0].reason_code is (
        PublicationPolicyBlockingReasonCode.CONTRACT_VERSION_UNSUPPORTED
    )


def test_direct_evidence_uses_only_rule_cases_not_aggregate_execution(tmp_path: Path) -> None:
    rule_ids = ("IT.PIE.TEST.001", "IT.PIE.TEST.002")
    candidate = prepared_candidate(
        tmp_path / "pack",
        suites={
            "rules.yaml": valid_rule_test_suite(),
            "aggregate.yaml": passing_aggregate_test_suite(rule_ids),
        },
        second_rule=True,
    )
    report = completed_test_report(candidate)
    assert report.coverage.per_rule[1].actual_rule_states == (RuleState.PASS,)
    policy = valid_publication_policy(
        required_direct_rule_states_per_rule=(RuleState.PASS,),
        required_direct_reason_codes_per_rule=(ReasonCode.PREDICATE_SATISFIED,),
    )
    evaluation = evaluate(candidate, report, policy).evaluation
    assert evaluation is not None
    second = evaluation.evidence.per_rule[1]
    assert second.direct_case_count == 0
    assert second.direct_rule_states == ()
    assert second.direct_reason_codes == ()
    codes = {(item.reason_code, item.subject_id) for item in evaluation.violations}
    assert (
        PublicationPolicyViolationCode.REQUIRED_DIRECT_RULE_STATE_MISSING,
        "IT.PIE.TEST.002",
    ) in codes


def test_output_contains_no_document_data_or_publication_artifact(tmp_path: Path) -> None:
    candidate = prepared_candidate(tmp_path / "pack")
    serialized = evaluate(candidate, completed_test_report(candidate)).model_dump_json()
    assert "operating_unit.region_code" not in serialized
    assert "rules/RULE-001.yaml" not in serialized
    assert "ExecutableRulePack" not in serialized
    assert "approval" not in serialized.lower()


def test_evaluation_build_error_is_sanitized_without_partial_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = "SECRET evaluation build failure"

    def fail(*args, **kwargs):
        raise RuntimeError(marker)

    monkeypatch.setattr("afos_api.rule_packs.publication_policy._build_evidence", fail)
    candidate = prepared_candidate(tmp_path / "pack")
    outcome = evaluate(candidate, completed_test_report(candidate))
    assert outcome.status is PublicationPolicyOutcomeStatus.BLOCKED
    assert outcome.evaluation is None
    assert outcome.blocking_findings[0].reason_code is (
        PublicationPolicyBlockingReasonCode.POLICY_EVALUATION_BUILD_FAILED
    )
    assert marker not in outcome.model_dump_json()
