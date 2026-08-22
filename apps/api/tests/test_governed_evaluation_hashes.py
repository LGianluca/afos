from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum

import pytest
from governed_evaluation_builders import (
    build_evidence_snapshot,
    eligible_evidence_snapshot,
    proof_from_authorized,
)
from pydantic import BaseModel

from app.models.governed_evaluation import GovernedEvidenceItemV1
from app.models.rules import DateValue, DecimalValue
from app.api.rule_packs.governed_evaluation import evaluate_governed_resolved_pack
from app.api.rule_packs.governed_evaluation_hashes import (
    governed_evaluated_fact_set_sha256,
    governed_evaluation_content_id,
    governed_evaluation_snapshot_sha256,
    governed_evidence_snapshot_sha256,
)

EVIDENCE_SHA256_GOLDEN = "91401722ecbd3ed15ef1e1340b0c29d42c80c499bb988237a6c2b35b7f029fab"
EVALUATION_ID_GOLDEN = "GEV1:3f0daf1bbb5e26d305c216868ee1d8f7e6355546d7bb28bff7029af3e0ea69e2"
FACT_SET_SHA256_GOLDEN = "e70a1cd762b653632577767644571c38eab4382925562c7a5041ea41f02cdf05"
SNAPSHOT_SHA256_GOLDEN = "5261d5579097f4c3bc22a46858ea58f41e262ac562b987e576716bce04468478"


def _canonical_decimal(value: Decimal) -> str:
    if value.is_zero():
        return "0"
    sign, digits, exponent = value.as_tuple()
    rendered = "".join(str(item) for item in digits)
    while rendered.endswith("0"):
        rendered = rendered[:-1]
        exponent += 1
    if exponent >= 0:
        rendered += "0" * exponent
    else:
        position = len(rendered) + exponent
        rendered = (
            rendered[:position] + "." + rendered[position:]
            if position > 0
            else "0." + "0" * -position + rendered
        )
    return ("-" if sign else "") + rendered


def _json_value(value: object) -> object:
    if isinstance(value, BaseModel):
        return _json_value(value.model_dump(mode="python"))
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        assert value.tzinfo is not None and value.utcoffset().total_seconds() == 0
        assert value.microsecond == 0
        return value.strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return _canonical_decimal(value)
    return value


def _digest(kind: str, schema: str, payload: object) -> str:
    envelope = {
        "hash_contract": "afos.sha256/v0",
        "artifact_type": kind,
        "schema_version": schema,
        "payload": _json_value(payload),
    }
    encoded = json.dumps(
        envelope,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _typed(value) -> object:
    if value is None:
        return None
    rendered = value.value
    if isinstance(value, DecimalValue):
        rendered = _canonical_decimal(rendered)
    elif isinstance(value, DateValue):
        rendered = rendered.isoformat()
    return {"type": value.type, "value": rendered}


def _evidence_item(item) -> dict[str, object]:
    assertion = item.fact_assertion
    source = item.source
    provenance = item.provenance
    verification = item.verification
    return {
        "evidence_id": item.evidence_id,
        "fact_assertion": {
            "fact_path": assertion.fact_path,
            "value": _typed(assertion.value),
            "effective_from": _json_value(assertion.effective_from),
            "effective_to": _json_value(assertion.effective_to),
        },
        "source": {
            "source_id": source.source_id,
            "source_type": source.source_type.value,
            "document_id": source.document_id,
            "document_version": source.document_version,
            "page": source.page,
            "locator": source.locator,
        },
        "provenance": {
            "extraction_method": provenance.extraction_method.value,
            "observed_at": _json_value(provenance.observed_at),
            "observation_version": provenance.observation_version,
        },
        "verification": {
            "verification_status": verification.verification_status.value,
            "verified_at": _json_value(verification.verified_at),
            "valid_from": _json_value(verification.valid_from),
            "valid_until": _json_value(verification.valid_until),
        },
    }


def _evidence_oracle(snapshot) -> str:
    payload = {
        "evidence_items": [
            _evidence_item(item)
            for item in sorted(
                snapshot.evidence_items,
                key=lambda value: (value.fact_assertion.fact_path, value.evidence_id),
            )
        ]
    }
    return _digest(
        "governed-evidence-snapshot",
        "afos.governed-evidence-snapshot/v1",
        payload,
    )


def _fact_set_payload(facts) -> dict[str, object]:
    return {
        "facts": [
            {
                "path": fact.path,
                "observations": [
                    {
                        "value": _typed(observation.value),
                        "evidence": {
                            "evidence_id": observation.evidence.evidence_id,
                            "source_id": observation.evidence.source_id,
                            "source_type": observation.evidence.source_type.value,
                            "document_id": observation.evidence.document_id,
                            "document_version": observation.evidence.document_version,
                            "page": observation.evidence.page,
                            "locator": observation.evidence.locator,
                            "extraction_method": observation.evidence.extraction_method.value,
                        },
                        "observed_at": _json_value(observation.observed_at),
                        "effective_date": _json_value(observation.effective_date),
                        "observation_version": observation.observation_version,
                    }
                    for observation in sorted(
                        fact.observations, key=lambda value: value.evidence.evidence_id
                    )
                ],
            }
            for fact in sorted(facts.facts, key=lambda value: value.path)
        ]
    }


def _snapshot_oracle(snapshot) -> str:
    proof = snapshot.resolution_proof
    record = proof.resolution_record
    pack = proof.executable_rule_pack
    payload = {
        "schema_version": snapshot.schema_version,
        "contract_version": snapshot.contract_version,
        "evaluation_id": snapshot.evaluation_id,
        "resolution_proof": {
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
                "as_of": _json_value(record.as_of),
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
                "governance_profile": pack.governance_profile.value,
                "assurance_level": pack.assurance_level.value,
                "approval_status": pack.approval_status.value,
                "draft_pack_semantic_sha256": pack.draft_pack_semantic_sha256,
                "pack_id": pack.pack_id,
                "pack_version": pack.pack_version,
                "measure_id": pack.measure_id,
                "measure_version": pack.measure_version,
                "executable_catalog_sha256": pack.executable_catalog_sha256,
                "executable_rule_pack_sha256": pack.executable_rule_pack_sha256,
            },
        },
        "context": {
            "resolution_as_of": _json_value(snapshot.context.resolution_as_of),
            "rule_engine_context": {
                "evaluation_id": snapshot.context.rule_engine_context.evaluation_id,
                "as_of": snapshot.context.rule_engine_context.as_of.isoformat(),
            },
        },
        "evidence_snapshot_sha256": snapshot.evidence_snapshot_sha256,
        "evaluated_fact_set_sha256": snapshot.evaluated_fact_set_sha256,
        "excluded_evidence": [
            {
                "evidence_id": item.evidence_id,
                "fact_path": item.fact_path,
                "reason_codes": [reason.value for reason in item.reason_codes],
            }
            for item in snapshot.excluded_evidence
        ],
        "evaluated_rules": [
            {
                "rule_id": item.rule_id,
                "rule_version": item.rule_version,
                "executable_rule_sha256": item.executable_rule_sha256,
            }
            for item in snapshot.evaluated_rules
        ],
        "rule_results": [_json_value(item) for item in snapshot.rule_results],
        "aggregate_result": _json_value(snapshot.aggregate_result),
        "legal_eligibility": snapshot.legal_eligibility.value,
        "evidence_completeness": {
            "overall_state": snapshot.evidence_completeness.overall_state.value,
            "rule_assessments": [
                {
                    "rule_id": item.rule_id,
                    "rule_version": item.rule_version,
                    "state": item.state.value,
                    "reason_codes": [reason.value for reason in item.reason_codes],
                    "evidence_ids": list(item.evidence_ids),
                }
                for item in snapshot.evidence_completeness.rule_assessments
            ],
        },
    }
    return _digest(
        "governed-evaluation-snapshot",
        "afos.governed-evaluation-snapshot/v1",
        payload,
    )


@pytest.fixture(scope="module")
def completed_snapshot():
    outcome = evaluate_governed_resolved_pack(proof_from_authorized(), eligible_evidence_snapshot())
    assert outcome.snapshot is not None
    return outcome.snapshot


def test_evidence_hash_has_independent_oracle_and_golden() -> None:
    snapshot = eligible_evidence_snapshot()
    assert governed_evidence_snapshot_sha256(snapshot) == _evidence_oracle(snapshot)
    assert snapshot.evidence_snapshot_sha256 == EVIDENCE_SHA256_GOLDEN


def test_content_identity_is_independent_and_golden(completed_snapshot) -> None:
    record_sha = completed_snapshot.resolution_proof.resolution_record.resolution_sha256
    evidence_sha = completed_snapshot.evidence_snapshot_sha256
    expected_digest = _digest(
        "governed-evaluation-content-identity",
        "afos.governed-evaluation-content-identity/v1",
        {
            "resolution_record_sha256": record_sha,
            "evidence_snapshot_sha256": evidence_sha,
        },
    )
    assert governed_evaluation_content_id(record_sha, evidence_sha) == "GEV1:" + expected_digest
    assert completed_snapshot.evaluation_id == EVALUATION_ID_GOLDEN


def test_fact_set_hash_has_independent_oracle_and_golden(completed_snapshot) -> None:
    expected = _digest(
        "governed-evaluated-fact-set",
        "afos.governed-evaluated-fact-set/v1",
        _fact_set_payload(completed_snapshot.evaluated_fact_set),
    )
    assert governed_evaluated_fact_set_sha256(completed_snapshot.evaluated_fact_set) == expected
    assert completed_snapshot.evaluated_fact_set_sha256 == FACT_SET_SHA256_GOLDEN


def test_final_snapshot_hash_has_independent_oracle_and_golden(completed_snapshot) -> None:
    assert governed_evaluation_snapshot_sha256(completed_snapshot) == _snapshot_oracle(
        completed_snapshot
    )
    assert completed_snapshot.governed_evaluation_snapshot_sha256 == SNAPSHOT_SHA256_GOLDEN


@pytest.mark.parametrize(
    "field",
    ["fact_assertion", "source", "provenance", "verification"],
)
def test_every_evidence_component_is_hash_relevant(field) -> None:
    original = eligible_evidence_snapshot()
    first = original.evidence_items[0]
    if field == "fact_assertion":
        changed_component = first.fact_assertion.model_copy(
            update={"effective_to": datetime(2027, 1, 1, tzinfo=UTC)}
        )
    elif field == "source":
        changed_component = first.source.model_copy(update={"locator": "changed locator"})
    elif field == "provenance":
        changed_component = first.provenance.model_copy(update={"observation_version": "v2"})
    else:
        changed_component = first.verification.model_copy(
            update={"valid_until": datetime(2027, 1, 1, tzinfo=UTC)}
        )
    changed_item = GovernedEvidenceItemV1(
        **first.model_dump(mode="python", exclude={field}),
        **{field: changed_component},
    )
    changed = build_evidence_snapshot((changed_item, *original.evidence_items[1:]))
    assert changed.evidence_snapshot_sha256 != original.evidence_snapshot_sha256
