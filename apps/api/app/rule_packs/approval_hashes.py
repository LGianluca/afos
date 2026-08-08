from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from afos_api.rule_packs.canonical import canonicalize_semantic_projection

if TYPE_CHECKING:
    from afos_api.rule_packs.approval_models import ApprovalAttestationV0, ApprovalRecord

HASH_CONTRACT = "afos.sha256/v0"
ATTESTATION_ARTIFACT_TYPE = "approval-attestation"
RECORD_ARTIFACT_TYPE = "approval-record"


def approval_attestation_record_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "approval_contract_version": values["approval_contract_version"],
        "attestation_id": values["attestation_id"],
        "role": values["role"],
        "decision": values["decision"],
        "actor_id": values["actor_id"],
        "attested_at": values["attested_at"],
        "decision_record_id": values["decision_record_id"],
        "candidate_id": values["candidate_id"],
        "candidate_sha256": values["candidate_sha256"],
        "test_run_id": values["test_run_id"],
        "test_report_sha256": values["test_report_sha256"],
        "policy_id": values["policy_id"],
        "policy_version": values["policy_version"],
        "policy_sha256": values["policy_sha256"],
        "policy_evaluation_id": values["policy_evaluation_id"],
        "policy_evaluation_sha256": values["policy_evaluation_sha256"],
    }


def approval_record_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "approval_contract_version": values["approval_contract_version"],
        "decision": values["decision"],
        "approval_record_id": values["approval_record_id"],
        "recorded_at": values["recorded_at"],
        "recorded_by": values["recorded_by"],
        "candidate_id": values["candidate_id"],
        "candidate_sha256": values["candidate_sha256"],
        "test_run_id": values["test_run_id"],
        "test_report_sha256": values["test_report_sha256"],
        "policy_id": values["policy_id"],
        "policy_version": values["policy_version"],
        "policy_sha256": values["policy_sha256"],
        "policy_evaluation_id": values["policy_evaluation_id"],
        "policy_evaluation_sha256": values["policy_evaluation_sha256"],
        "policy_evaluation_decision": values["policy_evaluation_decision"],
        "attestations": values["attestations"],
        "violations": values["violations"],
    }


def _digest(*, artifact_type: str, schema_version: str, payload: object) -> str:
    envelope = {
        "hash_contract": HASH_CONTRACT,
        "artifact_type": artifact_type,
        "schema_version": schema_version,
        "payload": payload,
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def approval_attestation_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type=ATTESTATION_ARTIFACT_TYPE,
        schema_version=str(values["schema_version"]),
        payload=approval_attestation_record_projection(**values),
    )


def approval_attestation_sha256(attestation: ApprovalAttestationV0) -> str:
    values = attestation.model_dump(mode="python", exclude={"attestation_sha256"})
    return approval_attestation_record_sha256(**values)


def approval_record_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type=RECORD_ARTIFACT_TYPE,
        schema_version=str(values["schema_version"]),
        payload=approval_record_projection(**values),
    )


def approval_record_sha256(record: ApprovalRecord) -> str:
    values = record.model_dump(mode="python", exclude={"approval_record_sha256"})
    return approval_record_record_sha256(**values)
