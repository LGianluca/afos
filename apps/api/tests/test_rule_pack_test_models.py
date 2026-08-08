from __future__ import annotations

import copy
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError
from rule_pack_builders import (
    valid_aggregate_test_suite,
    valid_rule_test_case,
    valid_rule_test_suite,
)

from afos_api.rule_packs.test_models import (
    EditorialAggregateTestSuiteV0,
    EditorialDecimalValue,
    EditorialObservation,
    EditorialRuleTestSuiteV0,
)


def test_rule_suite_converts_explicitly_to_engine_models() -> None:
    suite = EditorialRuleTestSuiteV0.model_validate(valid_rule_test_suite())
    case = suite.cases[0]
    context = case.evaluation_context.to_engine()
    facts = case.facts.to_engine()
    expected = case.expected_result.to_engine()
    assert context.evaluation_id == case.test_case_id
    assert context.as_of.isoformat() == "2026-07-31"
    assert facts.facts[0].observations[0].observed_at.tzinfo is UTC
    assert expected.used_evidence_ids == ("ev-001",)
    assert expected.rule_id == case.rule_id


def test_aggregate_suite_converts_complete_expected_result() -> None:
    suite = EditorialAggregateTestSuiteV0.model_validate(valid_aggregate_test_suite())
    case = suite.cases[0]
    expected = case.expected_result.to_engine()
    assert expected.total_rules == 1
    assert expected.evaluated_rule_ids == ("IT.PIE.TEST.001",)
    assert expected.counts.passed == 1


@pytest.mark.parametrize(
    "timestamp",
    (
        "2026-07-30T10:00:00",
        "2026-07-30T10:00:00+00:00",
        "2026-07-30T12:00:00+02:00",
        "2026-07-30T10:00:00.1Z",
        " 2026-07-30T10:00:00Z",
        "2026-02-30T10:00:00Z",
        "2026-07-30T25:00:00Z",
    ),
)
def test_editorial_timestamp_requires_exact_valid_z_form(timestamp: str) -> None:
    payload = valid_rule_test_suite()
    payload["cases"][0]["facts"]["facts"][0]["observations"][0][  # type: ignore[index]
        "observed_at"
    ] = timestamp
    with pytest.raises(ValidationError):
        EditorialRuleTestSuiteV0.model_validate(payload)


def test_editorial_timestamp_rejects_python_datetime() -> None:
    payload = valid_rule_test_suite()
    payload["cases"][0]["facts"]["facts"][0]["observations"][0][  # type: ignore[index]
        "observed_at"
    ] = datetime(2026, 7, 30, 10, tzinfo=UTC)
    with pytest.raises(ValidationError):
        EditorialRuleTestSuiteV0.model_validate(payload)


@pytest.mark.parametrize("value", (1.2, "1e2", "NaN", Decimal("1.2")))
def test_editorial_decimal_accepts_only_canonical_string(value: object) -> None:
    with pytest.raises(ValidationError):
        EditorialDecimalValue(type="decimal", value=value)  # type: ignore[arg-type]
    valid = EditorialDecimalValue(type="decimal", value="10.00")
    assert valid.to_engine().value == Decimal("10.00")


def test_suite_rejects_empty_and_more_than_64_cases() -> None:
    with pytest.raises(ValidationError):
        EditorialRuleTestSuiteV0.model_validate(valid_rule_test_suite([]))
    cases = [
        valid_rule_test_case(f"case-{index:03}", evidence_id=f"ev-{index:03}")
        for index in range(65)
    ]
    with pytest.raises(ValidationError):
        EditorialRuleTestSuiteV0.model_validate(valid_rule_test_suite(cases))


def test_suite_accepts_64_unique_cases() -> None:
    cases = [
        valid_rule_test_case(f"case-{index:03}", evidence_id=f"ev-{index:03}")
        for index in range(64)
    ]
    assert len(EditorialRuleTestSuiteV0.model_validate(valid_rule_test_suite(cases)).cases) == 64


def test_suite_rejects_duplicate_case_and_global_evidence_ids() -> None:
    duplicate_cases = [valid_rule_test_case(), valid_rule_test_case()]
    with pytest.raises(ValidationError):
        EditorialRuleTestSuiteV0.model_validate(valid_rule_test_suite(duplicate_cases))

    payload = valid_rule_test_suite()
    fact = copy.deepcopy(payload["cases"][0]["facts"]["facts"][0])  # type: ignore[index]
    fact["path"] = "company.other"
    payload["cases"][0]["facts"]["facts"].append(fact)  # type: ignore[index,union-attr]
    with pytest.raises(ValidationError, match="test-case evidence IDs"):
        EditorialRuleTestSuiteV0.model_validate(payload)


def test_expected_result_rejects_duplicate_evidence_and_invalid_contract() -> None:
    payload = valid_rule_test_suite()
    expected = payload["cases"][0]["expected_result"]  # type: ignore[index]
    expected["used_evidence_ids"] = ["ev-001", "ev-001"]  # type: ignore[index]
    with pytest.raises(ValidationError):
        EditorialRuleTestSuiteV0.model_validate(payload)

    payload = valid_rule_test_suite()
    payload["cases"][0]["expected_result"]["evaluation_stage"] = "TEMPORAL"  # type: ignore[index]
    suite = EditorialRuleTestSuiteV0.model_validate(payload)
    with pytest.raises(ValidationError):
        suite.cases[0].expected_result.to_engine()


@pytest.mark.parametrize(
    ("aggregate", "field"),
    (
        (False, "evaluation_context"),
        (False, "expected_result"),
        (True, "evaluation_context"),
        (True, "expected_result"),
    ),
)
def test_case_requires_matching_correlation_identities(aggregate: bool, field: str) -> None:
    payload = valid_aggregate_test_suite() if aggregate else valid_rule_test_suite()
    payload["cases"][0][field]["evaluation_id"] = "other-evaluation"  # type: ignore[index]
    model = EditorialAggregateTestSuiteV0 if aggregate else EditorialRuleTestSuiteV0
    with pytest.raises(ValidationError, match="evaluation identities must match"):
        model.model_validate(payload)


def test_models_are_strict_frozen_and_extra_forbidden() -> None:
    payload = valid_rule_test_suite()
    payload["extra"] = True
    with pytest.raises(ValidationError):
        EditorialRuleTestSuiteV0.model_validate(payload)
    suite = EditorialRuleTestSuiteV0.model_validate(valid_rule_test_suite())
    with pytest.raises(ValidationError):
        suite.suite_id = "changed"  # type: ignore[misc]


def test_observation_model_construct_is_revalidated_when_nested() -> None:
    invalid = EditorialObservation.model_construct(
        value=None,
        evidence=None,
        observed_at="not-a-timestamp",
        effective_date=None,
        observation_version="v1",
    )
    payload = valid_rule_test_suite()
    payload["cases"][0]["facts"]["facts"][0]["observations"] = [invalid]  # type: ignore[index]
    with pytest.raises(ValidationError):
        EditorialRuleTestSuiteV0.model_validate(payload)
