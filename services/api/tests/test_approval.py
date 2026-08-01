from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import ValidationError
from rule_pack_builders import (
    completed_policy_evaluation,
    completed_test_report,
    prepared_candidate,
    valid_approval_attestation,
    valid_publication_policy,
)

from afos_api.rule_packs import evaluate_approval_record
from afos_api.rule_packs.approval_hashes import (
    approval_record_record_sha256,
)
from afos_api.rule_packs.approval_models import (
    ApprovalDecision,
    ApprovalRecord,
    ApprovalRecordBlockingReasonCode,
    ApprovalRecordDecision,
    ApprovalRecordOutcomeStatus,
    ApprovalRecordViolationCode,
    ApprovalRole,
)
from afos_api.rule_packs.publication_policy_hashes import (
    publication_policy_evaluation_record_sha256,
)
from afos_api.rule_packs.publication_policy_models import (
    PublicationPolicyEvaluation,
    PublicationPolicyOutcomeStatus,
)


@pytest.fixture
def bundle(tmp_path):
    candidate = prepared_candidate(tmp_path / "pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    evaluation = completed_policy_evaluation(candidate, report, policy)
    owner = valid_approval_attestation(candidate, report, policy, evaluation)
    reviewer = valid_approval_attestation(
        candidate,
        report,
        policy,
        evaluation,
        attestation_id="attestation-reviewer-001",
        role=ApprovalRole.INDEPENDENT_REVIEWER,
        actor_id="reviewer-id",
        decision_record_id="decision-reviewer-001",
    )
    return candidate, report, policy, evaluation, owner, reviewer


def evaluate(bundle, attestations=None, **metadata):
    candidate, report, policy, evaluation, owner, reviewer = bundle
    return evaluate_approval_record(
        candidate,
        report,
        policy,
        evaluation,
        (owner, reviewer) if attestations is None else attestations,
        approval_record_id=metadata.get("approval_record_id", "approval-record-001"),
        recorded_at=metadata.get("recorded_at", "2026-07-31T14:00:00Z"),
        recorded_by=metadata.get("recorded_by", "approval-recorder-id"),
    )


def test_satisfied_policy_and_independent_approvals_produce_approved(bundle) -> None:
    outcome = evaluate(bundle)
    assert outcome.status is ApprovalRecordOutcomeStatus.COMPLETED
    assert outcome.approval_record is not None
    assert outcome.approval_record.decision is ApprovalRecordDecision.APPROVED
    assert outcome.approval_record.violations == ()
    assert outcome.blocking_findings == ()


def test_attestation_order_does_not_change_record_or_hash(bundle) -> None:
    *_, owner, reviewer = bundle
    first = evaluate(bundle, (owner, reviewer)).approval_record
    second = evaluate(bundle, (reviewer, owner)).approval_record
    assert first == second
    assert first is not None and second is not None
    assert first.approval_record_sha256 == second.approval_record_sha256


@pytest.mark.parametrize(
    ("kept", "missing_role"),
    [("owner", ApprovalRole.INDEPENDENT_REVIEWER), ("reviewer", ApprovalRole.MEASURE_OWNER)],
)
def test_missing_role_is_completed_not_approved(bundle, kept, missing_role) -> None:
    *_, owner, reviewer = bundle
    outcome = evaluate(bundle, (owner if kept == "owner" else reviewer,))
    assert outcome.status is ApprovalRecordOutcomeStatus.COMPLETED
    assert outcome.approval_record is not None
    assert outcome.approval_record.decision is ApprovalRecordDecision.NOT_APPROVED
    assert any(
        item.reason_code is ApprovalRecordViolationCode.REQUIRED_ROLE_MISSING
        and item.subject_role is missing_role
        for item in outcome.approval_record.violations
    )


@pytest.mark.parametrize("role", [ApprovalRole.MEASURE_OWNER, ApprovalRole.INDEPENDENT_REVIEWER])
def test_rejection_is_completed_not_approved(bundle, role) -> None:
    candidate, report, policy, evaluation, owner, reviewer = bundle
    rejected = valid_approval_attestation(
        candidate,
        report,
        policy,
        evaluation,
        attestation_id=(owner if role is ApprovalRole.MEASURE_OWNER else reviewer).attestation_id,
        role=role,
        actor_id=(owner if role is ApprovalRole.MEASURE_OWNER else reviewer).actor_id,
        decision=ApprovalDecision.REJECT,
        decision_record_id=(
            owner if role is ApprovalRole.MEASURE_OWNER else reviewer
        ).decision_record_id,
    )
    attestations = (rejected, reviewer) if role is ApprovalRole.MEASURE_OWNER else (owner, rejected)
    record = evaluate(bundle, attestations).approval_record
    assert record is not None and record.decision is ApprovalRecordDecision.NOT_APPROVED
    assert any(
        item.reason_code is ApprovalRecordViolationCode.REQUIRED_ROLE_REJECTED
        and item.subject_role is role
        for item in record.violations
    )


def test_same_actor_is_completed_not_approved(bundle) -> None:
    candidate, report, policy, evaluation, owner, reviewer = bundle
    same_actor = valid_approval_attestation(
        candidate,
        report,
        policy,
        evaluation,
        attestation_id=reviewer.attestation_id,
        role=reviewer.role,
        actor_id=owner.actor_id,
        decision_record_id=reviewer.decision_record_id,
    )
    record = evaluate(bundle, (owner, same_actor)).approval_record
    assert record is not None
    assert ApprovalRecordViolationCode.REVIEWER_INDEPENDENCE_NOT_MET in {
        item.reason_code for item in record.violations
    }


def test_not_satisfied_policy_is_completed_not_approved(tmp_path) -> None:
    candidate = prepared_candidate(tmp_path / "pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy(minimum_direct_cases_per_rule=2)
    evaluation = completed_policy_evaluation(candidate, report, policy)
    owner = valid_approval_attestation(candidate, report, policy, evaluation)
    reviewer = valid_approval_attestation(
        candidate,
        report,
        policy,
        evaluation,
        attestation_id="attestation-reviewer-001",
        role=ApprovalRole.INDEPENDENT_REVIEWER,
        actor_id="reviewer-id",
    )
    outcome = evaluate_approval_record(
        candidate,
        report,
        policy,
        evaluation,
        (owner, reviewer),
        approval_record_id="approval-record-001",
        recorded_at="2026-07-31T14:00:00Z",
        recorded_by="recorder-id",
    )
    assert outcome.approval_record is not None
    assert outcome.approval_record.decision is ApprovalRecordDecision.NOT_APPROVED
    assert outcome.approval_record.violations[0].reason_code is (
        ApprovalRecordViolationCode.POLICY_EVALUATION_NOT_SATISFIED
    )


@pytest.mark.parametrize("duplicate", ["id", "role"])
def test_duplicate_attestations_block(bundle, duplicate) -> None:
    candidate, report, policy, evaluation, owner, reviewer = bundle
    changes: dict[str, Any] = {
        "attestation_id": reviewer.attestation_id,
        "role": reviewer.role,
        "actor_id": reviewer.actor_id,
    }
    if duplicate == "id":
        changes["attestation_id"] = owner.attestation_id
    else:
        changes["role"] = owner.role
    duplicate_item = valid_approval_attestation(
        candidate, report, policy, evaluation, **changes
    )
    outcome = evaluate(bundle, (owner, duplicate_item))
    assert outcome.status is ApprovalRecordOutcomeStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is (
        ApprovalRecordBlockingReasonCode.ATTESTATION_SET_INCOHERENT
    )


def test_extra_attestation_blocks(bundle) -> None:
    *_, owner, reviewer = bundle
    outcome = evaluate(bundle, (owner, reviewer, owner))
    assert outcome.blocking_findings[0].reason_code is (
        ApprovalRecordBlockingReasonCode.ATTESTATION_SET_INCOHERENT
    )


@pytest.mark.parametrize(
    "field",
    [
        "candidate_id",
        "candidate_sha256",
        "test_run_id",
        "test_report_sha256",
        "policy_id",
        "policy_version",
        "policy_sha256",
        "policy_evaluation_id",
        "policy_evaluation_sha256",
    ],
)
def test_hash_coherent_wrong_attestation_binding_blocks(bundle, field) -> None:
    candidate, report, policy, evaluation, owner, reviewer = bundle
    replacement = "f" * 64 if field.endswith("sha256") else (
        "9.9.9" if field == "policy_version" else "other-id"
    )
    wrong = valid_approval_attestation(
        candidate, report, policy, evaluation, **{field: replacement}
    )
    outcome = evaluate(bundle, (wrong, reviewer))
    assert outcome.blocking_findings[0].reason_code is (
        ApprovalRecordBlockingReasonCode.ATTESTATION_BINDING_MISMATCH
    )


def test_attestation_after_record_blocks(bundle) -> None:
    outcome = evaluate(bundle, recorded_at="2026-07-31T12:59:59Z")
    assert outcome.blocking_findings[0].reason_code is (
        ApprovalRecordBlockingReasonCode.ATTESTATION_TIME_INCOHERENT
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("approval_record_id", ""),
        ("approval_record_id", "é"),
        ("recorded_by", "a" * 101),
        ("recorded_at", "2026-07-31T14:00:00+00:00"),
    ],
)
def test_invalid_record_metadata_blocks(bundle, field, value) -> None:
    outcome = evaluate(bundle, **{field: value})
    assert outcome.blocking_findings[0].reason_code is (
        ApprovalRecordBlockingReasonCode.APPROVAL_RECORD_METADATA_INVALID
    )


class Hostile:
    def __init__(self, secret: str = "C:/customer/secret.pdf") -> None:
        self.secret = secret

    def model_dump_json(self) -> str:
        raise RuntimeError(self.secret)


@pytest.mark.parametrize("position", range(5))
def test_foreign_or_hostile_public_input_blocks_without_leak(bundle, position) -> None:
    candidate, report, policy, evaluation, owner, reviewer = bundle
    inputs: list[Any] = [candidate, report, policy, evaluation, (owner, reviewer)]
    inputs[position] = Hostile() if position < 4 else (Hostile(),)
    outcome = evaluate_approval_record(
        *inputs,
        approval_record_id="approval-record-001",
        recorded_at="2026-07-31T14:00:00Z",
        recorded_by="recorder-id",
    )
    serialized = outcome.model_dump_json()
    assert outcome.status is ApprovalRecordOutcomeStatus.BLOCKED
    assert "customer" not in serialized and "secret.pdf" not in serialized


def test_hash_coherent_tampered_evidence_is_rejected_by_replay(bundle) -> None:
    candidate, report, policy, evaluation, owner, reviewer = bundle
    payload = evaluation.model_dump(mode="json")
    payload["evidence"]["test_report_status"] = "FAILED"
    payload["decision"] = "NOT_SATISFIED"
    payload["violations"] = [
        {
            "reason_code": "TEST_REPORT_NOT_PASSED",
            "message": "test report is not passed",
            "subject_id": None,
        }
    ]
    payload["policy_evaluation_sha256"] = publication_policy_evaluation_record_sha256(
        **{key: value for key, value in payload.items() if key != "policy_evaluation_sha256"}
    )
    tampered = PublicationPolicyEvaluation.model_validate_json(json.dumps(payload))
    outcome = evaluate_approval_record(
        candidate,
        report,
        policy,
        tampered,
        (owner, reviewer),
        approval_record_id="approval-record-001",
        recorded_at="2026-07-31T14:00:00Z",
        recorded_by="recorder-id",
    )
    assert outcome.blocking_findings[0].reason_code is (
        ApprovalRecordBlockingReasonCode.POLICY_EVALUATION_REPLAY_MISMATCH
    )


@pytest.mark.parametrize("hostile_field", ["call", "status", "evaluation"])
def test_hostile_replay_is_fail_closed_and_sanitized(
    bundle, monkeypatch, hostile_field
) -> None:
    import afos_api.rule_packs.approval as approval_module

    marker = "C:/customer/replay-secret.pdf"
    evaluation_accesses = 0

    class HostileReplay:
        @property
        def status(self):
            if hostile_field == "status":
                raise RuntimeError(marker)
            return PublicationPolicyOutcomeStatus.COMPLETED

        @property
        def evaluation(self):
            nonlocal evaluation_accesses
            evaluation_accesses += 1
            raise RuntimeError(marker)

    def hostile_replay(*args, **kwargs):
        if hostile_field == "call":
            raise RuntimeError(marker)
        return HostileReplay()

    monkeypatch.setattr(approval_module, "evaluate_publication_policy", hostile_replay)
    outcome = evaluate(bundle)
    assert outcome.status is ApprovalRecordOutcomeStatus.BLOCKED
    assert outcome.approval_record is None
    assert outcome.blocking_findings[0].reason_code is (
        ApprovalRecordBlockingReasonCode.POLICY_EVALUATION_REPLAY_MISMATCH
    )
    assert evaluation_accesses == (1 if hostile_field == "evaluation" else 0)
    assert marker not in outcome.model_dump_json()


def test_list_attestation_container_is_rejected(bundle) -> None:
    *_, owner, reviewer = bundle
    outcome = evaluate(bundle, [owner, reviewer])
    assert outcome.status is ApprovalRecordOutcomeStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is (
        ApprovalRecordBlockingReasonCode.ATTESTATION_SET_INCOHERENT
    )


@pytest.mark.parametrize("hostile_method", ["len", "iter"])
def test_tuple_subclass_is_rejected_without_invoking_protocol(
    bundle, hostile_method
) -> None:
    *_, owner, reviewer = bundle
    marker = "C:/customer/container-secret.pdf"

    class HostileTuple(tuple):
        len_called = False
        iter_called = False

        def __len__(self):
            type(self).len_called = True
            if hostile_method == "len":
                raise RuntimeError(marker)
            return super().__len__()

        def __iter__(self):
            type(self).iter_called = True
            if hostile_method == "iter":
                raise RuntimeError(marker)
            return super().__iter__()

    attestations = HostileTuple((owner, reviewer))
    outcome = evaluate(bundle, attestations)
    assert HostileTuple.len_called is False
    assert HostileTuple.iter_called is False
    assert outcome.status is ApprovalRecordOutcomeStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is (
        ApprovalRecordBlockingReasonCode.ATTESTATION_SET_INCOHERENT
    )
    assert marker not in outcome.model_dump_json()


def test_record_round_trip_and_hash_tampering_rejected(bundle) -> None:
    record = evaluate(bundle).approval_record
    assert record is not None
    assert ApprovalRecord.model_validate_json(record.model_dump_json()) == record
    payload = record.model_dump(mode="json")
    payload["approval_record_sha256"] = "0" * 64
    with pytest.raises(ValidationError):
        ApprovalRecord.model_validate_json(json.dumps(payload))


def test_record_rejects_rehashed_attestation_binding_mismatch(bundle) -> None:
    record = evaluate(bundle).approval_record
    assert record is not None
    payload = record.model_dump(mode="json")
    payload["candidate_sha256"] = "f" * 64
    payload["approval_record_sha256"] = approval_record_record_sha256(
        **{key: value for key, value in payload.items() if key != "approval_record_sha256"}
    )
    with pytest.raises(ValidationError):
        ApprovalRecord.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize(
    ("decision", "violations"),
    [("APPROVED", "keep"), ("NOT_APPROVED", "empty")],
)
def test_record_rejects_contradictory_decision_even_with_rehash(
    bundle, decision, violations
) -> None:
    record = evaluate(bundle, (bundle[-2],)).approval_record
    assert record is not None
    payload = record.model_dump(mode="json")
    payload["decision"] = decision
    if violations == "empty":
        payload["violations"] = []
    payload["approval_record_sha256"] = approval_record_record_sha256(
        **{key: value for key, value in payload.items() if key != "approval_record_sha256"}
    )
    with pytest.raises(ValidationError):
        ApprovalRecord.model_validate_json(json.dumps(payload))


def test_boundary_does_not_call_rule_engine_or_runner(bundle, monkeypatch) -> None:
    import afos_api.rule_packs.runner as runner
    import afos_api.rules.engine as engine

    monkeypatch.setattr(runner, "run_candidate_tests", lambda *args, **kwargs: 1 / 0)
    monkeypatch.setattr(engine, "evaluate_rule", lambda *args, **kwargs: 1 / 0)
    assert evaluate(bundle).status is ApprovalRecordOutcomeStatus.COMPLETED


def test_final_build_error_is_sanitized_and_has_no_partial_record(bundle, monkeypatch) -> None:
    import afos_api.rule_packs.approval as approval_module

    monkeypatch.setattr(
        approval_module,
        "approval_record_record_sha256",
        lambda **values: (_ for _ in ()).throw(RuntimeError("C:/private/customer.yaml")),
    )
    outcome = evaluate(bundle)
    assert outcome.status is ApprovalRecordOutcomeStatus.BLOCKED
    assert outcome.approval_record is None
    assert outcome.blocking_findings[0].reason_code is (
        ApprovalRecordBlockingReasonCode.APPROVAL_RECORD_BUILD_FAILED
    )
    assert "customer.yaml" not in outcome.model_dump_json()
