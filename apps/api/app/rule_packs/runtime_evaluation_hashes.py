from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from afos_api.rule_packs.canonical import canonicalize_semantic_projection
from afos_api.rules.models import (
    AggregateResult,
    DateValue,
    DecimalValue,
    ExpectedValue,
    FactSet,
    RuleResult,
    TypedValue,
)

if TYPE_CHECKING:
    from afos_api.rule_packs.runtime_evaluation_models import RuntimeEvaluationReport

HASH_CONTRACT = "afos.sha256/v0"


def _digest(*, artifact_type: str, schema_version: str, payload: object) -> str:
    envelope = {
        "hash_contract": HASH_CONTRACT,
        "artifact_type": artifact_type,
        "schema_version": schema_version,
        "payload": payload,
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def _canonical_decimal(value: Decimal) -> str:
    if value.is_zero():
        return "0"
    sign, digits_tuple, exponent = value.as_tuple()
    digits = list(digits_tuple)
    while digits[-1] == 0:
        digits.pop()
        exponent += 1
    coefficient = "".join(str(digit) for digit in digits)
    if exponent >= 0:
        canonical = coefficient + ("0" * exponent)
    else:
        decimal_position = len(coefficient) + exponent
        if decimal_position > 0:
            canonical = (
                coefficient[:decimal_position] + "." + coefficient[decimal_position:]
            )
        else:
            canonical = "0." + ("0" * -decimal_position) + coefficient
    return ("-" if sign else "") + canonical


def _canonical_utc_datetime(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise TypeError("canonical datetime requires an explicit timezone")
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _typed_value_projection(value: TypedValue) -> dict[str, object]:
    projected: str | int | bool | date | Decimal = value.value
    if isinstance(value, DecimalValue):
        projected = _canonical_decimal(value.value)
    elif isinstance(value, DateValue):
        projected = value.value.isoformat()
    return {"type": value.type, "value": projected}


def _expected_projection(value: ExpectedValue) -> object:
    if value is None:
        return None
    if isinstance(value, tuple):
        return tuple(_typed_value_projection(item) for item in value)
    return _typed_value_projection(value)


def fact_set_projection(facts: FactSet) -> dict[str, object]:
    return {
        "facts": tuple(
            {
                "path": fact.path,
                "observations": tuple(
                    {
                        "value": (
                            _typed_value_projection(observation.value)
                            if observation.value is not None
                            else None
                        ),
                        "evidence": {
                            "evidence_id": observation.evidence.evidence_id,
                            "source_id": observation.evidence.source_id,
                            "source_type": observation.evidence.source_type,
                            "document_id": observation.evidence.document_id,
                            "document_version": observation.evidence.document_version,
                            "page": observation.evidence.page,
                            "locator": observation.evidence.locator,
                            "extraction_method": observation.evidence.extraction_method,
                        },
                        "observed_at": _canonical_utc_datetime(
                            observation.observed_at
                        ),
                        "effective_date": observation.effective_date,
                        "observation_version": observation.observation_version,
                    }
                    for observation in sorted(
                        fact.observations,
                        key=lambda item: item.evidence.evidence_id,
                    )
                ),
            }
            for fact in sorted(facts.facts, key=lambda item: item.path)
        )
    }


def fact_set_sha256(facts: FactSet) -> str:
    return _digest(
        artifact_type="fact-set",
        schema_version="afos.fact-set/v0",
        payload=fact_set_projection(facts),
    )


def _normative_references_projection(result: RuleResult) -> tuple[dict[str, str], ...]:
    return tuple(
        {
            "source_id": item.source_id,
            "source_version": item.source_version,
            "locator": item.locator,
        }
        for item in result.normative_references
    )


def rule_result_projection(result: RuleResult) -> dict[str, object]:
    return {
        "evaluation_id": result.evaluation_id,
        "rule_id": result.rule_id,
        "rule_version": result.rule_version,
        "state": result.state,
        "reason_code": result.reason_code,
        "evaluation_stage": result.evaluation_stage,
        "severity": result.severity,
        "message": result.message,
        "observed": (
            _typed_value_projection(result.observed) if result.observed is not None else None
        ),
        "expected": _expected_projection(result.expected),
        "applicability_evidence_ids": result.applicability_evidence_ids,
        "used_evidence_ids": result.used_evidence_ids,
        "conflicting_evidence_ids": result.conflicting_evidence_ids,
        "normative_references": _normative_references_projection(result),
        "as_of": result.as_of,
    }


def aggregate_result_projection(result: AggregateResult) -> dict[str, object]:
    return {
        "evaluation_id": result.evaluation_id,
        "as_of": result.as_of,
        "aggregate_state": result.aggregate_state,
        "aggregate_reason_code": result.aggregate_reason_code,
        "total_rules": result.total_rules,
        "counts": {
            "passed": result.counts.passed,
            "failed": result.counts.failed,
            "unknown": result.counts.unknown,
            "not_applicable": result.counts.not_applicable,
            "conflict": result.counts.conflict,
        },
        "evaluated_rule_ids": result.evaluated_rule_ids,
        "blocking_rule_ids": result.blocking_rule_ids,
        "unknown_rule_ids": result.unknown_rule_ids,
        "conflicting_rule_ids": result.conflicting_rule_ids,
        "applicable_rule_ids": result.applicable_rule_ids,
    }


def runtime_evaluation_report_record_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "runtime_contract_version": values["runtime_contract_version"],
        "release_id": values["release_id"],
        "release_sha256": values["release_sha256"],
        "pack_id": values["pack_id"],
        "pack_version": values["pack_version"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "executable_catalog_sha256": values["executable_catalog_sha256"],
        "executable_rule_pack_sha256": values["executable_rule_pack_sha256"],
        "evaluation_id": values["evaluation_id"],
        "as_of": values["as_of"],
        "fact_set_sha256": values["fact_set_sha256"],
        "available_evidence_ids": values["available_evidence_ids"],
        "evaluated_rules": tuple(
            {
                "rule_id": item.rule_id,
                "rule_version": item.rule_version,
                "executable_rule_sha256": item.executable_rule_sha256,
            }
            for item in values["evaluated_rules"]  # type: ignore[union-attr]
        ),
        "rule_results": tuple(
            rule_result_projection(item)
            for item in values["rule_results"]  # type: ignore[union-attr]
        ),
        "aggregate_result": aggregate_result_projection(
            values["aggregate_result"]  # type: ignore[arg-type]
        ),
    }


def runtime_evaluation_report_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="runtime-evaluation-report",
        schema_version="afos.runtime-evaluation-report/v0",
        payload=runtime_evaluation_report_record_projection(**values),
    )


def runtime_evaluation_report_sha256(report: RuntimeEvaluationReport) -> str:
    return runtime_evaluation_report_record_sha256(
        schema_version=report.schema_version,
        runtime_contract_version=report.runtime_contract_version,
        release_id=report.release_id,
        release_sha256=report.release_sha256,
        pack_id=report.pack_id,
        pack_version=report.pack_version,
        measure_id=report.measure_id,
        measure_version=report.measure_version,
        executable_catalog_sha256=report.executable_catalog_sha256,
        executable_rule_pack_sha256=report.executable_rule_pack_sha256,
        evaluation_id=report.evaluation_id,
        as_of=report.as_of,
        fact_set_sha256=report.fact_set_sha256,
        available_evidence_ids=report.available_evidence_ids,
        evaluated_rules=report.evaluated_rules,
        rule_results=report.rule_results,
        aggregate_result=report.aggregate_result,
    )
