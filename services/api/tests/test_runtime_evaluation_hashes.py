from __future__ import annotations

import copy
import json
from decimal import Decimal

import pytest
from rule_pack_builders import (
    executable_rule_pack,
    runtime_evaluation_context,
    runtime_fact_set,
    valid_evidence,
)

from afos_api.rule_packs import evaluate_executable_rule_pack
from afos_api.rule_packs.runtime_evaluation_hashes import (
    fact_set_projection,
    fact_set_sha256,
    rule_result_projection,
    runtime_evaluation_report_record_sha256,
    runtime_evaluation_report_sha256,
)
from afos_api.rules.models import DecimalValue, Fact, FactSet, Observation, RuleResult


def _fact_payload() -> dict[str, object]:
    return json.loads(runtime_fact_set().model_dump_json())


def _facts(payload: dict[str, object]) -> FactSet:
    return FactSet.model_validate_json(json.dumps(payload))


def _facts_at(observed_at: str) -> FactSet:
    payload = _fact_payload()
    payload["facts"][0]["observations"][0]["observed_at"] = observed_at  # type: ignore[index]
    return _facts(payload)


def _decimal_facts(value: Decimal) -> FactSet:
    original = runtime_fact_set().facts[0].observations[0]
    observation = Observation(
        value=DecimalValue(type="decimal", value=value),
        evidence=original.evidence,
        observed_at=original.observed_at,
        effective_date=original.effective_date,
        observation_version=original.observation_version,
    )
    return FactSet(
        facts=(Fact(path="company.amount", observations=(observation,)),)
    )


def test_fact_set_sha256_golden() -> None:
    assert fact_set_sha256(runtime_fact_set()) == (
        "6b390208b6657156143ec9aad7d8b08f0473c82fe94e0c1ec92e7b8adf688c1d"
    )


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("2026-07-30T10:00:00Z", "2026-07-30T10:00:00+00:00"),
        ("2026-07-30T10:00:00Z", "2026-07-30T12:00:00+02:00"),
        ("2026-07-30T10:00:00Z", "2026-07-30T08:00:00-02:00"),
    ],
)
def test_equivalent_timestamp_offsets_have_same_digest(left: str, right: str) -> None:
    left_facts = _facts_at(left)
    right_facts = _facts_at(right)
    assert left_facts != right_facts or left_facts.facts[0].observations[0].observed_at == (
        right_facts.facts[0].observations[0].observed_at
    )
    assert fact_set_sha256(left_facts) == fact_set_sha256(right_facts)
    assert fact_set_projection(left_facts) == fact_set_projection(right_facts)


def test_different_instants_have_different_digest() -> None:
    assert fact_set_sha256(_facts_at("2026-07-30T10:00:00Z")) != fact_set_sha256(
        _facts_at("2026-07-30T10:00:01Z")
    )


def test_naive_observed_at_remains_rejected() -> None:
    with pytest.raises(ValueError):
        _facts_at("2026-07-30T10:00:00")


@pytest.mark.parametrize(
    "values",
    [
        (Decimal("1.0"), Decimal("1.00"), Decimal("1.000")),
        (Decimal("0"), Decimal("0.0"), Decimal("-0.00")),
        (Decimal("100"), Decimal("1E+2")),
        (Decimal("-12.30"), Decimal("-12.3000")),
    ],
)
def test_numerically_equivalent_decimals_have_same_fact_digest(
    values: tuple[Decimal, ...],
) -> None:
    digests = {fact_set_sha256(_decimal_facts(value)) for value in values}
    projections = {
        fact_set_projection(_decimal_facts(value))["facts"][0]["observations"][0][  # type: ignore[index]
            "value"
        ]["value"]  # type: ignore[index]
        for value in values
    }
    assert len(digests) == 1
    assert len(projections) == 1


def test_numerically_different_decimals_have_different_fact_digest() -> None:
    assert fact_set_sha256(_decimal_facts(Decimal("1.00"))) != fact_set_sha256(
        _decimal_facts(Decimal("1.01"))
    )


@pytest.mark.parametrize(
    ("value", "canonical"),
    [
        (Decimal("123456789012345678901234567890.000"), "123456789012345678901234567890"),
        (Decimal("0.00000000000000000000000000000100"), "0.000000000000000000000000000001"),
        (Decimal("-999999999999999999.1200"), "-999999999999999999.12"),
    ],
)
def test_decimal_projection_never_uses_float_or_exponent(
    value: Decimal, canonical: str
) -> None:
    projected = fact_set_projection(_decimal_facts(value))
    projected_value = projected["facts"][0]["observations"][0]["value"][  # type: ignore[index]
        "value"
    ]  # type: ignore[index]
    assert projected_value == canonical
    assert isinstance(projected_value, str)
    assert "e" not in projected_value.lower()


def test_fact_and_observation_order_do_not_change_digest() -> None:
    payload = _fact_payload()
    second = {
        "path": "company.name",
        "observations": [
            {
                "value": {"type": "string", "value": "AFOS"},
                "evidence": valid_evidence("ev-runtime-003"),
                "observed_at": "2026-07-29T10:00:00Z",
                "effective_date": "2026-01-01",
                "observation_version": "runtime-v2",
            },
            {
                "value": {"type": "string", "value": "AFOS"},
                "evidence": valid_evidence("ev-runtime-002"),
                "observed_at": "2026-07-28T10:00:00Z",
                "effective_date": "2026-01-01",
                "observation_version": "runtime-v1",
            },
        ],
    }
    payload["facts"].append(second)  # type: ignore[union-attr]
    reordered = copy.deepcopy(payload)
    reordered["facts"].reverse()  # type: ignore[union-attr]
    reordered["facts"][0]["observations"].reverse()  # type: ignore[index]
    assert fact_set_sha256(_facts(payload)) == fact_set_sha256(_facts(reordered))


@pytest.mark.parametrize(
    ("path", "replacement"),
    [
        (("value", "value"), "IT-25"),
        (("evidence", "source_id"), "different-source"),
        (("effective_date",), "2026-01-01"),
        (("observed_at",), "2026-07-30T11:00:00Z"),
        (("observation_version",), "runtime-v2"),
    ],
)
def test_semantic_fact_changes_change_digest(
    path: tuple[str, ...], replacement: object
) -> None:
    payload = _fact_payload()
    target = payload["facts"][0]["observations"][0]  # type: ignore[index]
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = replacement
    assert fact_set_sha256(_facts(payload)) != fact_set_sha256(runtime_fact_set())


def test_runtime_report_sha256_golden_and_replay() -> None:
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    assert outcome.report is not None
    assert outcome.report.runtime_evaluation_report_sha256 == (
        "10314cbe5f46711666575f59fb49ebf4d95e2fca6f3e9f9085220230979eb37a"
    )


def test_decimal_scale_is_canonical_in_rule_result_and_report_hash() -> None:
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    report = outcome.report
    assert report is not None
    base_payload = json.loads(report.rule_results[0].model_dump_json())

    def decimal_result(value: str) -> RuleResult:
        payload = copy.deepcopy(base_payload)
        payload["observed"] = {"type": "decimal", "value": value}
        payload["expected"] = {"type": "decimal", "value": value}
        return RuleResult.model_validate_json(json.dumps(payload))

    one = decimal_result("1.0")
    two = decimal_result("1.00")
    different = decimal_result("1.01")
    assert rule_result_projection(one) == rule_result_projection(two)

    values = {
        name: getattr(report, name)
        for name in (
            "schema_version",
            "runtime_contract_version",
            "release_id",
            "release_sha256",
            "pack_id",
            "pack_version",
            "measure_id",
            "measure_version",
            "executable_catalog_sha256",
            "executable_rule_pack_sha256",
            "evaluation_id",
            "as_of",
            "fact_set_sha256",
            "available_evidence_ids",
            "evaluated_rules",
            "aggregate_result",
        )
    }
    one_hash = runtime_evaluation_report_record_sha256(
        **values, rule_results=(one,)
    )
    two_hash = runtime_evaluation_report_record_sha256(
        **values, rule_results=(two,)
    )
    different_hash = runtime_evaluation_report_record_sha256(
        **values, rule_results=(different,)
    )
    assert one_hash == two_hash
    assert one_hash != different_hash
    assert runtime_evaluation_report_sha256(outcome.report) == (
        outcome.report.runtime_evaluation_report_sha256
    )


def test_every_report_binding_is_hash_relevant() -> None:
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    report = outcome.report
    assert report is not None
    values = {
        name: getattr(report, name)
        for name in (
            "schema_version",
            "runtime_contract_version",
            "release_id",
            "release_sha256",
            "pack_id",
            "pack_version",
            "measure_id",
            "measure_version",
            "executable_catalog_sha256",
            "executable_rule_pack_sha256",
            "evaluation_id",
            "as_of",
            "fact_set_sha256",
            "available_evidence_ids",
            "evaluated_rules",
            "rule_results",
            "aggregate_result",
        )
    }
    baseline = runtime_evaluation_report_record_sha256(**values)
    replacements = {
        "release_id": "release-runtime-002",
        "release_sha256": "c" * 64,
        "pack_id": "IT.PIE.OTHER",
        "pack_version": "0.2.0",
        "measure_id": "IT.PIE.OTHER",
        "measure_version": "2026.2",
        "executable_catalog_sha256": "c" * 64,
        "executable_rule_pack_sha256": "d" * 64,
        "evaluation_id": "runtime-evaluation-002",
        "fact_set_sha256": "e" * 64,
        "available_evidence_ids": ("ev-other",),
    }
    for field, replacement in replacements.items():
        changed = dict(values)
        changed[field] = replacement
        assert runtime_evaluation_report_record_sha256(**changed) != baseline


def test_hash_rejects_float_projection() -> None:
    payload = _fact_payload()
    payload["facts"][0]["observations"][0]["value"] = {  # type: ignore[index]
        "type": "integer",
        "value": 1.5,
    }
    with pytest.raises(ValueError):
        _facts(payload)
