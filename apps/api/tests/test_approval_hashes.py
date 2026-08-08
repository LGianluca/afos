from __future__ import annotations

from afos_api.rule_packs.approval_hashes import (
    approval_attestation_record_projection,
    approval_attestation_record_sha256,
    approval_record_projection,
    approval_record_record_sha256,
)
from afos_api.rule_packs.approval_models import (
    APPROVAL_CONTRACT_VERSION,
    ApprovalDecision,
    ApprovalRecordDecision,
    ApprovalRole,
)
from afos_api.rule_packs.publication_policy_models import PublicationPolicyDecision


def attestation_values() -> dict[str, object]:
    return {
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


def record_values() -> dict[str, object]:
    attestation = {**attestation_values(), "attestation_sha256": "e" * 64}
    return {
        "schema_version": "afos.approval-record/v0",
        "approval_contract_version": APPROVAL_CONTRACT_VERSION,
        "decision": ApprovalRecordDecision.APPROVED,
        "approval_record_id": "approval-001",
        "recorded_at": "2026-07-31T14:00:00Z",
        "recorded_by": "recorder-id",
        "candidate_id": "candidate-001",
        "candidate_sha256": "a" * 64,
        "test_run_id": "run-001",
        "test_report_sha256": "b" * 64,
        "policy_id": "policy-v0",
        "policy_version": "1.0.0",
        "policy_sha256": "c" * 64,
        "policy_evaluation_id": "evaluation-001",
        "policy_evaluation_sha256": "d" * 64,
        "policy_evaluation_decision": PublicationPolicyDecision.SATISFIED,
        "attestations": (attestation,),
        "violations": (),
    }


def test_attestation_projection_is_explicit() -> None:
    projection = approval_attestation_record_projection(**attestation_values())
    assert set(projection) == set(attestation_values())
    assert "attestation_sha256" not in projection


def test_record_projection_is_explicit() -> None:
    projection = approval_record_projection(**record_values())
    assert set(projection) == set(record_values())
    assert "approval_record_sha256" not in projection


def test_attestation_golden_hash() -> None:
    assert approval_attestation_record_sha256(**attestation_values()) == (
        "4f212b809de1133a43213b3302fbe7d3f3bd65ded212fa3e51101efc4404ae9d"
    )


def test_record_golden_hash() -> None:
    assert approval_record_record_sha256(**record_values()) == (
        "1c45d590782909fa63ce1a480066cf7e8608c6181f85e11334d63f2823ee4a46"
    )


def test_each_artifact_digest_changes_both_hash_contracts() -> None:
    digest_fields = (
        "candidate_sha256",
        "test_report_sha256",
        "policy_sha256",
        "policy_evaluation_sha256",
    )
    attestation_base = approval_attestation_record_sha256(**attestation_values())
    record_base = approval_record_record_sha256(**record_values())
    for field in digest_fields:
        attestation = attestation_values()
        attestation[field] = "f" * 64
        record = record_values()
        record[field] = "f" * 64
        assert approval_attestation_record_sha256(**attestation) != attestation_base
        assert approval_record_record_sha256(**record) != record_base
