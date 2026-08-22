from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from app.models.governed_evaluation import (
    GovernedEvidenceItemV1,
    GovernedEvidenceSnapshotV1,
    canonical_utc_z,
)
from app.models.rules import DateValue, DecimalValue, FactSet, TypedValue
from app.rule_packs.canonical import canonicalize_semantic_projection
from app.rule_packs.runtime_evaluation_hashes import (
    aggregate_result_projection,
    fact_set_projection,
    rule_result_projection,
)

if TYPE_CHECKING:
    from app.models.governed_evaluation import GovernedEvaluationSnapshotV1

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
        rendered = coefficient + ("0" * exponent)
    else:
        position = len(coefficient) + exponent
        rendered = (
            coefficient[:position] + "." + coefficient[position:]
            if position > 0
            else "0." + ("0" * -position) + coefficient
        )
    return ("-" if sign else "") + rendered


def _typed_value_projection(value: TypedValue | None) -> dict[str, object] | None:
    if value is None:
        return None
    projected: str | int | bool | date = value.value  # type: ignore[assignment]
    if isinstance(value, DecimalValue):
        projected = _canonical_decimal(value.value)
    elif isinstance(value, DateValue):
        projected = value.value.isoformat()
    return {"type": value.type, "value": projected}


def governed_evidence_item_projection(item: GovernedEvidenceItemV1) -> dict[str, object]:
    assertion = item.fact_assertion
    source = item.source
    provenance = item.provenance
    verification = item.verification
    return {
        "evidence_id": item.evidence_id,
        "fact_assertion": {
            "fact_path": assertion.fact_path,
            "value": _typed_value_projection(assertion.value),
            "effective_from": (
                None
                if assertion.effective_from is None
                else canonical_utc_z(assertion.effective_from)
            ),
            "effective_to": (
                None if assertion.effective_to is None else canonical_utc_z(assertion.effective_to)
            ),
        },
        "source": {
            "source_id": source.source_id,
            "source_type": source.source_type,
            "document_id": source.document_id,
            "document_version": source.document_version,
            "page": source.page,
            "locator": source.locator,
        },
        "provenance": {
            "extraction_method": provenance.extraction_method,
            "observed_at": canonical_utc_z(provenance.observed_at),
            "observation_version": provenance.observation_version,
        },
        "verification": {
            "verification_status": verification.verification_status,
            "verified_at": (
                None
                if verification.verified_at is None
                else canonical_utc_z(verification.verified_at)
            ),
            "valid_from": (
                None
                if verification.valid_from is None
                else canonical_utc_z(verification.valid_from)
            ),
            "valid_until": (
                None
                if verification.valid_until is None
                else canonical_utc_z(verification.valid_until)
            ),
        },
    }


def governed_evidence_snapshot_projection(
    evidence_items: tuple[GovernedEvidenceItemV1, ...],
) -> dict[str, object]:
    ordered = tuple(
        sorted(evidence_items, key=lambda item: (item.fact_assertion.fact_path, item.evidence_id))
    )
    return {"evidence_items": tuple(governed_evidence_item_projection(item) for item in ordered)}


def governed_evidence_snapshot_record_sha256(
    evidence_items: tuple[GovernedEvidenceItemV1, ...],
) -> str:
    return _digest(
        artifact_type="governed-evidence-snapshot",
        schema_version="afos.governed-evidence-snapshot/v1",
        payload=governed_evidence_snapshot_projection(evidence_items),
    )


def governed_evidence_snapshot_sha256(snapshot: GovernedEvidenceSnapshotV1) -> str:
    return governed_evidence_snapshot_record_sha256(snapshot.evidence_items)


def governed_evaluation_content_digest(
    resolution_record_sha256: str, evidence_snapshot_sha256: str
) -> str:
    return _digest(
        artifact_type="governed-evaluation-content-identity",
        schema_version="afos.governed-evaluation-content-identity/v1",
        payload={
            "resolution_record_sha256": resolution_record_sha256,
            "evidence_snapshot_sha256": evidence_snapshot_sha256,
        },
    )


def governed_evaluation_content_id(
    resolution_record_sha256: str, evidence_snapshot_sha256: str
) -> str:
    return "GEV1:" + governed_evaluation_content_digest(
        resolution_record_sha256, evidence_snapshot_sha256
    )


def governed_evaluated_fact_set_sha256(facts: FactSet) -> str:
    return _digest(
        artifact_type="governed-evaluated-fact-set",
        schema_version="afos.governed-evaluated-fact-set/v1",
        payload=fact_set_projection(facts),
    )


def _resolution_proof_projection(proof) -> dict[str, object]:
    record = proof.resolution_record
    pack = proof.executable_rule_pack
    return {
        "activation_record_id": proof.activation_record_id,
        "activation_record_sha256": proof.activation_record_sha256,
        "registry_id": proof.registry_id,
        "registry_sha256": proof.registry_sha256,
        "registry_entry_id": proof.registry_entry_id,
        "registry_entry_sha256": proof.registry_entry_sha256,
        "resolution_record": {
            "schema_version": record.schema_version,
            "registry_id": record.registry_id,
            "registry_sha256": record.registry_sha256,
            "registry_entry_id": record.registry_entry_id,
            "registry_entry_sha256": record.registry_entry_sha256,
            "measure_id": record.measure_id,
            "measure_version": record.measure_version,
            "as_of": canonical_utc_z(record.as_of),
            "release_sha256": record.release_sha256,
            "executable_catalog_sha256": record.executable_catalog_sha256,
            "executable_rule_pack_sha256": record.executable_rule_pack_sha256,
            "resolution_sha256": record.resolution_sha256,
        },
        "selected_pack": {
            "schema_version": pack.schema_version,
            "release_contract_version": pack.release_contract_version,
            "release_id": pack.release_id,
            "release_sha256": pack.release_sha256,
            "governance_profile": pack.governance_profile,
            "assurance_level": pack.assurance_level,
            "approval_status": pack.approval_status,
            "draft_pack_semantic_sha256": pack.draft_pack_semantic_sha256,
            "pack_id": pack.pack_id,
            "pack_version": pack.pack_version,
            "measure_id": pack.measure_id,
            "measure_version": pack.measure_version,
            "executable_catalog_sha256": pack.executable_catalog_sha256,
            "executable_rule_pack_sha256": pack.executable_rule_pack_sha256,
        },
    }


def governed_evaluation_snapshot_record_projection(**values: object) -> dict[str, object]:
    resolution_proof = values["resolution_proof"]
    context = values["context"]
    excluded_evidence = values["excluded_evidence"]
    evaluated_rules = values["evaluated_rules"]
    rule_results = values["rule_results"]
    aggregate_result = values["aggregate_result"]
    evidence_completeness = values["evidence_completeness"]
    return {
        "schema_version": values["schema_version"],
        "contract_version": values["contract_version"],
        "evaluation_id": values["evaluation_id"],
        "resolution_proof": _resolution_proof_projection(resolution_proof),
        "context": {
            "resolution_as_of": canonical_utc_z(context.resolution_as_of),
            "rule_engine_context": {
                "evaluation_id": context.rule_engine_context.evaluation_id,
                "as_of": context.rule_engine_context.as_of.isoformat(),
            },
        },
        "evidence_snapshot_sha256": values["evidence_snapshot_sha256"],
        "evaluated_fact_set_sha256": values["evaluated_fact_set_sha256"],
        "excluded_evidence": tuple(
            {
                "evidence_id": item.evidence_id,
                "fact_path": item.fact_path,
                "reason_codes": item.reason_codes,
            }
            for item in excluded_evidence
        ),
        "evaluated_rules": tuple(
            {
                "rule_id": item.rule_id,
                "rule_version": item.rule_version,
                "executable_rule_sha256": item.executable_rule_sha256,
            }
            for item in evaluated_rules
        ),
        "rule_results": tuple(rule_result_projection(item) for item in rule_results),
        "aggregate_result": aggregate_result_projection(aggregate_result),
        "legal_eligibility": values["legal_eligibility"],
        "evidence_completeness": {
            "overall_state": evidence_completeness.overall_state,
            "rule_assessments": tuple(
                {
                    "rule_id": item.rule_id,
                    "rule_version": item.rule_version,
                    "state": item.state,
                    "reason_codes": item.reason_codes,
                    "evidence_ids": item.evidence_ids,
                }
                for item in evidence_completeness.rule_assessments
            ),
        },
    }


def governed_evaluation_snapshot_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="governed-evaluation-snapshot",
        schema_version="afos.governed-evaluation-snapshot/v1",
        payload=governed_evaluation_snapshot_record_projection(**values),
    )


def governed_evaluation_snapshot_projection(
    snapshot: GovernedEvaluationSnapshotV1,
) -> dict[str, object]:
    return governed_evaluation_snapshot_record_projection(
        schema_version=snapshot.schema_version,
        contract_version=snapshot.contract_version,
        evaluation_id=snapshot.evaluation_id,
        resolution_proof=snapshot.resolution_proof,
        context=snapshot.context,
        evidence_snapshot_sha256=snapshot.evidence_snapshot_sha256,
        evaluated_fact_set_sha256=snapshot.evaluated_fact_set_sha256,
        excluded_evidence=snapshot.excluded_evidence,
        evaluated_rules=snapshot.evaluated_rules,
        rule_results=snapshot.rule_results,
        aggregate_result=snapshot.aggregate_result,
        legal_eligibility=snapshot.legal_eligibility,
        evidence_completeness=snapshot.evidence_completeness,
    )


def governed_evaluation_snapshot_sha256(snapshot: GovernedEvaluationSnapshotV1) -> str:
    return governed_evaluation_snapshot_record_sha256(
        schema_version=snapshot.schema_version,
        contract_version=snapshot.contract_version,
        evaluation_id=snapshot.evaluation_id,
        resolution_proof=snapshot.resolution_proof,
        context=snapshot.context,
        evidence_snapshot_sha256=snapshot.evidence_snapshot_sha256,
        evaluated_fact_set_sha256=snapshot.evaluated_fact_set_sha256,
        excluded_evidence=snapshot.excluded_evidence,
        evaluated_rules=snapshot.evaluated_rules,
        rule_results=snapshot.rule_results,
        aggregate_result=snapshot.aggregate_result,
        legal_eligibility=snapshot.legal_eligibility,
        evidence_completeness=snapshot.evidence_completeness,
    )
