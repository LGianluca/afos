from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from afos_api.rule_packs.canonical import canonicalize_semantic_projection

if TYPE_CHECKING:
    from afos_api.rule_packs.approval_governance_models import (
        ApprovalRecordV1,
        AutomatedReviewEvidenceV0,
        HumanApprovalAttestationV0,
    )


def _digest(artifact_type: str, schema_version: str, payload: object) -> str:
    envelope = {
        "hash_contract": "afos.sha256/v0",
        "artifact_type": artifact_type,
        "schema_version": schema_version,
        "payload": payload,
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def _binding(values: dict[str, object]) -> dict[str, object]:
    return {
        key: values[key]
        for key in (
            "candidate_id",
            "candidate_sha256",
            "test_run_id",
            "test_report_sha256",
            "policy_id",
            "policy_version",
            "policy_sha256",
            "policy_evaluation_id",
            "policy_evaluation_sha256",
        )
    }


def automated_review_evidence_record_projection(**values: object) -> dict[str, object]:
    projection = {
        "schema_version": values["schema_version"],
        "governance_contract_version": values["governance_contract_version"],
        "evidence_id": values["evidence_id"],
        "actor_kind": values["actor_kind"],
        "reviewer_id": values["reviewer_id"],
        "system_id": values["system_id"],
        "model_id": values["model_id"],
        "decision": values["decision"],
        "generated_at": values["generated_at"],
        **_binding(values),
    }
    if values.get("final_review_packet_id") is not None:
        projection.update(
            final_review_packet_id=values["final_review_packet_id"],
            final_review_packet_sha256=values["final_review_packet_sha256"],
        )
    if values.get("findings"):
        projection["findings"] = values["findings"]
    return projection


def automated_review_evidence_record_sha256(**values: object) -> str:
    return _digest(
        "automated-review-evidence",
        str(values["schema_version"]),
        automated_review_evidence_record_projection(**values),
    )


def automated_review_evidence_sha256(value: AutomatedReviewEvidenceV0) -> str:
    return automated_review_evidence_record_sha256(
        **value.model_dump(mode="python", exclude={"evidence_sha256"})
    )


def human_approval_attestation_record_projection(**values: object) -> dict[str, object]:
    projection = {
        "schema_version": values["schema_version"],
        "governance_contract_version": values["governance_contract_version"],
        "attestation_id": values["attestation_id"],
        "actor_kind": values["actor_kind"],
        "actor_id": values["actor_id"],
        "role": values["role"],
        "decision": values["decision"],
        "attested_at": values["attested_at"],
        "decision_record_id": values["decision_record_id"],
        **_binding(values),
    }
    if values.get("automated_evidence_id") is not None:
        projection.update(
            automated_evidence_id=values["automated_evidence_id"],
            automated_evidence_sha256=values["automated_evidence_sha256"],
        )
    return projection


def human_approval_attestation_record_sha256(**values: object) -> str:
    return _digest(
        "human-approval-attestation",
        str(values["schema_version"]),
        human_approval_attestation_record_projection(**values),
    )


def human_approval_attestation_sha256(value: HumanApprovalAttestationV0) -> str:
    return human_approval_attestation_record_sha256(
        **value.model_dump(mode="python", exclude={"attestation_sha256"})
    )


def approval_record_v1_projection(**values: object) -> dict[str, object]:
    projection = {
        "schema_version": values["schema_version"],
        "governance_contract_version": values["governance_contract_version"],
        "approval_record_id": values["approval_record_id"],
        "recorded_at": values["recorded_at"],
        "recorded_by": values["recorded_by"],
        "governance_profile": values["governance_profile"],
        "assurance_level": values["assurance_level"],
        "status": values["status"],
        "policy_evaluation_decision": values["policy_evaluation_decision"],
        **_binding(values),
        "human_attestations": values["human_attestations"],
        "automated_review_evidence": values["automated_review_evidence"],
        "human_attestation_count": values["human_attestation_count"],
        "automated_review_evidence_count": values["automated_review_evidence_count"],
        "human_roles": values["human_roles"],
    }
    if values.get("final_review_packet_id") is not None:
        projection.update(
            final_review_packet_id=values["final_review_packet_id"],
            final_review_packet_sha256=values["final_review_packet_sha256"],
        )
    return projection
def approval_record_v1_record_sha256(**values: object) -> str:
    return _digest(
        "approval-record", str(values["schema_version"]), approval_record_v1_projection(**values)
    )


def approval_record_v1_sha256(value: ApprovalRecordV1) -> str:
    return approval_record_v1_record_sha256(
        **value.model_dump(mode="python", exclude={"approval_record_sha256"})
    )
