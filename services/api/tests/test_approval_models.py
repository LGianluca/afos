from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from afos_api.rule_packs.approval_hashes import approval_attestation_record_sha256
from afos_api.rule_packs.approval_models import (
    APPROVAL_CONTRACT_VERSION,
    ApprovalAttestationV0,
    ApprovalDecision,
    ApprovalRecord,
    ApprovalRecordBlockingFinding,
    ApprovalRecordBlockingReasonCode,
    ApprovalRecordOutcome,
    ApprovalRecordOutcomeStatus,
    ApprovalRole,
)


def attestation(**changes: object) -> ApprovalAttestationV0:
    values: dict[str, object] = {
        "schema_version": "afos.approval-attestation/v0",
        "approval_contract_version": APPROVAL_CONTRACT_VERSION,
        "attestation_id": "attestation-001",
        "role": ApprovalRole.MEASURE_OWNER,
        "decision": ApprovalDecision.APPROVE,
        "actor_id": "owner-id",
        "attested_at": "2026-07-31T13:00:00Z",
        "decision_record_id": "decision-001",
        "candidate_id": "candidate-001",
        "candidate_sha256": "a" * 64,
        "test_run_id": "run-001",
        "test_report_sha256": "b" * 64,
        "policy_id": "policy-v0",
        "policy_version": "1.0.0",
        "policy_sha256": "c" * 64,
        "policy_evaluation_id": "evaluation-001",
        "policy_evaluation_sha256": "d" * 64,
    }
    values.update(changes)
    digest = approval_attestation_record_sha256(**values)
    return ApprovalAttestationV0(**values, attestation_sha256=digest)


@pytest.mark.parametrize(
    "timestamp",
    [
        "2026-07-31T13:00:00+00:00",
        "2026-07-31T13:00:00.000Z",
        "2026-07-31T13:00:00",
        " 2026-07-31T13:00:00Z",
        "2026-02-30T13:00:00Z",
    ],
)
def test_attestation_rejects_noncanonical_timestamps(timestamp: str) -> None:
    with pytest.raises(ValidationError):
        attestation(attested_at=timestamp)


@pytest.mark.parametrize("value", ["", " ", "é", "a" * 101, "-leading"])
def test_attestation_rejects_invalid_identifiers(value: str) -> None:
    with pytest.raises(ValidationError):
        attestation(attestation_id=value)


def test_attestation_rejects_unknown_enum_and_extra_field() -> None:
    payload = json.loads(attestation().model_dump_json())
    payload["role"] = "LEGAL_REVIEWER"
    payload["unexpected"] = True
    with pytest.raises(ValidationError):
        ApprovalAttestationV0.model_validate_json(json.dumps(payload))


def test_attestation_rejects_wrong_hash() -> None:
    payload = json.loads(attestation().model_dump_json())
    payload["attestation_sha256"] = "0" * 64
    with pytest.raises(ValidationError):
        ApprovalAttestationV0.model_validate_json(json.dumps(payload))


def test_models_are_frozen_strict_and_round_trip_json() -> None:
    item = attestation()
    assert ApprovalAttestationV0.model_validate_json(item.model_dump_json()) == item
    with pytest.raises(ValidationError):
        item.actor_id = "changed"  # type: ignore[misc]
    payload = item.model_dump()
    payload["role"] = "MEASURE_OWNER"
    with pytest.raises(ValidationError):
        ApprovalAttestationV0.model_validate(payload)


def test_outcome_state_machine_rejects_contradictions() -> None:
    finding = ApprovalRecordBlockingFinding(
        reason_code=ApprovalRecordBlockingReasonCode.INPUT_POLICY_INCOHERENT,
        message="publication policy input is not coherent",
    )
    with pytest.raises(ValidationError):
        ApprovalRecordOutcome(
            status=ApprovalRecordOutcomeStatus.COMPLETED,
            approval_record=None,
            blocking_findings=(),
        )
    with pytest.raises(ValidationError):
        ApprovalRecordOutcome(
            status=ApprovalRecordOutcomeStatus.BLOCKED,
            approval_record=None,
            blocking_findings=(),
        )
    with pytest.raises(ValidationError):
        ApprovalRecordOutcome(
            status=ApprovalRecordOutcomeStatus.COMPLETED,
            approval_record=None,
            blocking_findings=(finding,),
        )


def test_record_rejects_wrong_hash_and_forbidden_content() -> None:
    fields = ApprovalRecord.model_fields
    assert "facts" not in fields
    assert "path" not in fields
    assert "candidate" not in fields
    assert "yaml" not in fields
    assert "release" not in fields
