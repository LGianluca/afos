from datetime import date

import pytest
from pydantic import ValidationError

from afos_api.rules import (
    AggregateReasonCode,
    AggregateResult,
    AggregateState,
    EvaluationContext,
    NormativeReference,
    ReasonCode,
    RuleEvaluationStage,
    RuleResult,
    RuleState,
    Severity,
    StringValue,
    aggregate_results,
)

CONTEXT = EvaluationContext(as_of=date(2026, 7, 31), evaluation_id="eval-aggregate")
REFERENCE = NormativeReference(
    source_id="official-source",
    source_version="2026-01",
    locator="art.1",
)


def result(rule_id: str, state: RuleState) -> RuleResult:
    reason_codes = {
        RuleState.PASS: ReasonCode.PREDICATE_SATISFIED,
        RuleState.FAIL: ReasonCode.PREDICATE_NOT_SATISFIED,
        RuleState.UNKNOWN: ReasonCode.MISSING_FACT,
        RuleState.NOT_APPLICABLE: ReasonCode.APPLICABILITY_NOT_MET,
        RuleState.CONFLICT: ReasonCode.EVIDENCE_CONFLICT,
    }
    stages = {
        RuleState.PASS: RuleEvaluationStage.REQUIREMENT,
        RuleState.FAIL: RuleEvaluationStage.REQUIREMENT,
        RuleState.UNKNOWN: RuleEvaluationStage.REQUIREMENT,
        RuleState.NOT_APPLICABLE: RuleEvaluationStage.APPLICABILITY,
        RuleState.CONFLICT: RuleEvaluationStage.REQUIREMENT,
    }
    conflicting_ids = ("ev-a", "ev-b") if state is RuleState.CONFLICT else ()
    applicability_ids = ("ev-app",) if state is RuleState.NOT_APPLICABLE else ()
    used_ids = (
        ("ev-used",)
        if state in {RuleState.PASS, RuleState.FAIL}
        else conflicting_ids or applicability_ids
    )
    return RuleResult(
        evaluation_id=CONTEXT.evaluation_id,
        rule_id=rule_id,
        rule_version="1.0.0",
        state=state,
        reason_code=reason_codes[state],
        evaluation_stage=stages[state],
        severity=Severity.HARD,
        message=state.value,
        observed=None if state not in {RuleState.PASS, RuleState.FAIL} else _observed_value(),
        applicability_evidence_ids=applicability_ids,
        used_evidence_ids=used_ids,
        conflicting_evidence_ids=conflicting_ids,
        normative_references=(REFERENCE,),
        as_of=CONTEXT.as_of,
    )


def _observed_value() -> StringValue:
    return StringValue(type="string", value="observed")


def test_empty_aggregation_is_not_determinable() -> None:
    aggregate = aggregate_results((), CONTEXT)
    assert aggregate.aggregate_state is AggregateState.NOT_DETERMINABLE
    assert aggregate.aggregate_reason_code is AggregateReasonCode.NO_RULE_RESULTS
    assert aggregate.total_rules == 0
    assert aggregate.evaluated_rule_ids == ()
    assert aggregate.counts.model_dump() == {
        "passed": 0,
        "failed": 0,
        "unknown": 0,
        "not_applicable": 0,
        "conflict": 0,
    }


def test_all_not_applicable_is_not_determinable() -> None:
    aggregate = aggregate_results(
        (
            result("RULE.002", RuleState.NOT_APPLICABLE),
            result("RULE.001", RuleState.NOT_APPLICABLE),
        ),
        CONTEXT,
    )
    assert aggregate.aggregate_state is AggregateState.NOT_DETERMINABLE
    assert aggregate.aggregate_reason_code is AggregateReasonCode.NO_APPLICABLE_REQUIREMENTS
    assert aggregate.applicable_rule_ids == ()


def test_pass_and_not_applicable_are_eligible() -> None:
    aggregate = aggregate_results(
        (result("RULE.002", RuleState.NOT_APPLICABLE), result("RULE.001", RuleState.PASS)),
        CONTEXT,
    )
    assert aggregate.aggregate_state is AggregateState.ELIGIBLE
    assert aggregate.aggregate_reason_code is AggregateReasonCode.ALL_APPLICABLE_RULES_PASSED
    assert aggregate.applicable_rule_ids == ("RULE.001",)


def test_unknown_without_hard_fail_is_not_determinable() -> None:
    aggregate = aggregate_results(
        (result("RULE.001", RuleState.PASS), result("RULE.002", RuleState.UNKNOWN)),
        CONTEXT,
    )
    assert aggregate.aggregate_state is AggregateState.NOT_DETERMINABLE
    assert aggregate.unknown_rule_ids == ("RULE.002",)


def test_conflict_without_hard_fail_is_not_determinable() -> None:
    aggregate = aggregate_results((result("RULE.001", RuleState.CONFLICT),), CONTEXT)
    assert aggregate.aggregate_state is AggregateState.NOT_DETERMINABLE
    assert aggregate.conflicting_rule_ids == ("RULE.001",)


def test_hard_fail_has_precedence_and_preserves_unresolved_rules() -> None:
    aggregate = aggregate_results(
        (
            result("RULE.003", RuleState.CONFLICT),
            result("RULE.001", RuleState.FAIL),
            result("RULE.002", RuleState.UNKNOWN),
        ),
        CONTEXT,
    )
    assert aggregate.aggregate_state is AggregateState.NOT_ELIGIBLE
    assert aggregate.aggregate_reason_code is AggregateReasonCode.HARD_FAIL_PRESENT
    assert aggregate.blocking_rule_ids == ("RULE.001",)
    assert aggregate.unknown_rule_ids == ("RULE.002",)
    assert aggregate.conflicting_rule_ids == ("RULE.003",)


def test_aggregation_is_independent_of_result_order() -> None:
    first = result("RULE.001", RuleState.PASS)
    second = result("RULE.002", RuleState.UNKNOWN)
    forward = aggregate_results((first, second), CONTEXT)
    reverse = aggregate_results((second, first), CONTEXT)
    assert forward.model_dump(mode="json") == reverse.model_dump(mode="json")


def test_aggregation_rejects_mismatched_evaluation_context() -> None:
    other_context = EvaluationContext(as_of=date(2026, 7, 31), evaluation_id="eval-other")
    with pytest.raises(ValueError, match="evaluation context"):
        aggregate_results((result("RULE.001", RuleState.PASS),), other_context)


def test_aggregation_rejects_duplicate_rule_ids() -> None:
    duplicate = result("RULE.001", RuleState.PASS)
    with pytest.raises(ValueError, match="duplicate rule IDs"):
        aggregate_results((duplicate, duplicate), CONTEXT)


def test_aggregate_result_rejects_counts_not_matching_total() -> None:
    payload = aggregate_results((result("RULE.001", RuleState.PASS),), CONTEXT).model_dump()
    payload["total_rules"] = 2
    with pytest.raises(ValidationError, match="state counts"):
        AggregateResult.model_validate(payload)


def test_aggregate_result_rejects_unordered_evaluated_rule_ids() -> None:
    aggregate = aggregate_results(
        (result("RULE.001", RuleState.PASS), result("RULE.002", RuleState.PASS)),
        CONTEXT,
    )
    payload = aggregate.model_dump()
    payload["evaluated_rule_ids"] = ("RULE.002", "RULE.001")
    with pytest.raises(ValidationError, match="unique and sorted"):
        AggregateResult.model_validate(payload)


def test_aggregate_result_rejects_duplicate_summary_ids() -> None:
    payload = aggregate_results((result("RULE.001", RuleState.FAIL),), CONTEXT).model_dump()
    payload["blocking_rule_ids"] = ("RULE.001", "RULE.001")
    with pytest.raises(ValidationError, match="unique and sorted"):
        AggregateResult.model_validate(payload)


def test_aggregate_result_rejects_summary_ids_outside_evaluated_rules() -> None:
    payload = aggregate_results((result("RULE.001", RuleState.UNKNOWN),), CONTEXT).model_dump()
    payload["unknown_rule_ids"] = ("RULE.999",)
    with pytest.raises(ValidationError, match="subset"):
        AggregateResult.model_validate(payload)


def test_aggregate_result_rejects_not_eligible_without_blocking_rules() -> None:
    payload = aggregate_results((result("RULE.001", RuleState.FAIL),), CONTEXT).model_dump()
    payload["blocking_rule_ids"] = ()
    with pytest.raises(ValidationError, match="blocking rules"):
        AggregateResult.model_validate(payload)


def test_aggregate_result_rejects_not_determinable_with_hard_fail() -> None:
    aggregate = aggregate_results(
        (result("RULE.001", RuleState.FAIL), result("RULE.002", RuleState.UNKNOWN)),
        CONTEXT,
    )
    payload = aggregate.model_dump()
    payload["aggregate_state"] = AggregateState.NOT_DETERMINABLE
    payload["aggregate_reason_code"] = AggregateReasonCode.UNRESOLVED_RULE_RESULTS
    payload["blocking_rule_ids"] = ()
    with pytest.raises(ValidationError, match="HARD FAIL"):
        AggregateResult.model_validate(payload)


def test_aggregate_result_rejects_not_determinable_with_blocking_rules() -> None:
    payload = aggregate_results((result("RULE.001", RuleState.UNKNOWN),), CONTEXT).model_dump()
    payload["blocking_rule_ids"] = ("RULE.001",)
    with pytest.raises(ValidationError, match="at least one FAIL"):
        AggregateResult.model_validate(payload)


def test_aggregate_result_rejects_eligible_with_blocking_rules() -> None:
    payload = aggregate_results((result("RULE.001", RuleState.PASS),), CONTEXT).model_dump()
    payload["blocking_rule_ids"] = ("RULE.001",)
    with pytest.raises(ValidationError, match="at least one FAIL"):
        AggregateResult.model_validate(payload)


def test_aggregate_result_rejects_incompatible_state_and_reason() -> None:
    payload = aggregate_results((result("RULE.001", RuleState.PASS),), CONTEXT).model_dump()
    payload["aggregate_state"] = AggregateState.NOT_DETERMINABLE
    with pytest.raises(ValidationError, match="incompatible reason code"):
        AggregateResult.model_validate(payload)
