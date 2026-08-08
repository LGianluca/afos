from __future__ import annotations

import pytest
from pydantic import ValidationError
from rule_pack_builders import (
    completed_policy_evaluation,
    completed_test_report,
    prepared_candidate,
    valid_automated_review_evidence,
    valid_human_approval_attestation,
    valid_publication_policy,
)

from afos_api.rule_packs.approval_governance import evaluate_approval_governance
from afos_api.rule_packs.approval_governance_hashes import (
    approval_record_v1_record_sha256,
)
from afos_api.rule_packs.approval_governance_models import (
    ActorKind,
    ApprovalGovernanceBlockingReasonCode,
    ApprovalGovernanceOutcomeStatus,
    ApprovalRecordV1,
    ApprovalRecordV1Status,
    AssuranceLevel,
    GovernanceProfile,
    GovernanceRole,
    assurance_satisfies,
)
from afos_api.rule_packs.approval_models import ApprovalAttestationV0, ApprovalDecision


@pytest.fixture
def bundle(tmp_path):
    candidate = prepared_candidate(tmp_path / "pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    evaluation = completed_policy_evaluation(candidate, report, policy)
    human = valid_human_approval_attestation(candidate, report, policy, evaluation)
    automated = valid_automated_review_evidence(candidate, report, policy, evaluation)
    return candidate, report, policy, evaluation, human, automated


def evaluate(bundle, *, humans=None, evidence=None, profile=None, assurance=None):
    candidate, report, policy, evaluation, human, automated = bundle
    return evaluate_approval_governance(
        candidate,
        report,
        policy,
        evaluation,
        (human,) if humans is None else humans,
        (automated,) if evidence is None else evidence,
        governance_profile=profile or GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
        assurance_level=assurance or AssuranceLevel.HUMAN_CONFIRMED,
        approval_record_id="approval-governance-001",
        recorded_at="2026-07-31T14:00:00Z",
        recorded_by="approval-recorder-id",
    )


def test_single_accountable_publisher_is_human_confirmed(bundle) -> None:
    outcome = evaluate(bundle)
    assert outcome.status is ApprovalGovernanceOutcomeStatus.COMPLETED
    assert outcome.approval_record is not None
    assert outcome.approval_record.status is ApprovalRecordV1Status.APPROVED
    assert outcome.approval_record.human_attestation_count == 1
    assert outcome.approval_record.automated_review_evidence_count == 1


def test_dual_human_review_requires_distinct_people(bundle) -> None:
    candidate, report, policy, evaluation, _, automated = bundle
    owner = valid_human_approval_attestation(
        candidate,
        report,
        policy,
        evaluation,
        actor_id="owner-id",
        role=GovernanceRole.MEASURE_OWNER,
    )
    reviewer = valid_human_approval_attestation(
        candidate,
        report,
        policy,
        evaluation,
        attestation_id="human-attestation-002",
        actor_id="reviewer-id",
        role=GovernanceRole.INDEPENDENT_REVIEWER,
        decision_record_id="decision-human-002",
    )
    outcome = evaluate(
        bundle,
        humans=(reviewer, owner),
        evidence=(automated,),
        profile=GovernanceProfile.DUAL_HUMAN_REVIEW,
        assurance=AssuranceLevel.DUAL_REVIEWED,
    )
    assert outcome.approval_record is not None
    assert outcome.approval_record.human_roles == (
        GovernanceRole.INDEPENDENT_REVIEWER,
        GovernanceRole.MEASURE_OWNER,
    )


def test_automated_provisional_has_no_human_approval(bundle) -> None:
    outcome = evaluate(
        bundle,
        humans=(),
        profile=GovernanceProfile.AUTOMATED_PROVISIONAL,
        assurance=AssuranceLevel.PROVISIONAL,
    )
    assert outcome.approval_record is not None
    assert outcome.approval_record.status is ApprovalRecordV1Status.PROVISIONAL
    assert outcome.approval_record.human_attestations == ()


@pytest.mark.parametrize(
    ("humans", "evidence", "profile", "assurance"),
    [
        ((), None, GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER, AssuranceLevel.HUMAN_CONFIRMED),
        (None, (), GovernanceProfile.AUTOMATED_PROVISIONAL, AssuranceLevel.PROVISIONAL),
        (None, None, GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER, AssuranceLevel.DUAL_REVIEWED),
    ],
)
def test_incompatible_profile_blocks_without_artifact(
    bundle, humans, evidence, profile, assurance
) -> None:
    outcome = evaluate(
        bundle,
        humans=humans,
        evidence=evidence,
        profile=profile,
        assurance=assurance,
    )
    assert outcome.status is ApprovalGovernanceOutcomeStatus.BLOCKED
    assert outcome.approval_record is None
    assert outcome.blocking_findings[0].reason_code is (
        ApprovalGovernanceBlockingReasonCode.GOVERNANCE_PROFILE_MISMATCH
    )


def test_automated_artifact_cannot_be_counted_as_human(bundle) -> None:
    *_, automated = bundle
    outcome = evaluate(bundle, humans=(automated,))
    assert outcome.status is ApprovalGovernanceOutcomeStatus.BLOCKED
    assert outcome.approval_record is None


def test_legacy_attestation_cannot_enter_v1(bundle) -> None:
    legacy = ApprovalAttestationV0.model_construct()
    outcome = evaluate(bundle, humans=(legacy,))
    assert outcome.status is ApprovalGovernanceOutcomeStatus.BLOCKED


def test_same_actor_id_blocks_dual_control(bundle) -> None:
    candidate, report, policy, evaluation, _, _ = bundle
    owner = valid_human_approval_attestation(
        candidate,
        report,
        policy,
        evaluation,
        actor_id="same-human",
        role=GovernanceRole.MEASURE_OWNER,
    )
    reviewer = valid_human_approval_attestation(
        candidate,
        report,
        policy,
        evaluation,
        attestation_id="human-attestation-002",
        actor_id="same-human",
        role=GovernanceRole.INDEPENDENT_REVIEWER,
    )
    outcome = evaluate(
        bundle,
        humans=(owner, reviewer),
        profile=GovernanceProfile.DUAL_HUMAN_REVIEW,
        assurance=AssuranceLevel.DUAL_REVIEWED,
    )
    assert outcome.status is ApprovalGovernanceOutcomeStatus.BLOCKED
    assert outcome.approval_record is None


def test_reject_produces_hash_bound_not_approved_record(bundle) -> None:
    candidate, report, policy, evaluation, _, _ = bundle
    human = valid_human_approval_attestation(
        candidate,
        report,
        policy,
        evaluation,
        decision=ApprovalDecision.REJECT,
    )
    outcome = evaluate(bundle, humans=(human,))
    assert outcome.approval_record is not None
    assert outcome.approval_record.status is ApprovalRecordV1Status.NOT_APPROVED


def test_automated_reject_does_not_override_accountable_human(bundle) -> None:
    candidate, report, policy, evaluation, _, _ = bundle
    automated = valid_automated_review_evidence(
        candidate,
        report,
        policy,
        evaluation,
        decision=ApprovalDecision.REJECT,
    )
    outcome = evaluate(bundle, evidence=(automated,))
    assert outcome.approval_record is not None
    assert outcome.approval_record.status is ApprovalRecordV1Status.APPROVED


def test_automated_reject_cannot_create_provisional_approval(bundle) -> None:
    candidate, report, policy, evaluation, _, _ = bundle
    automated = valid_automated_review_evidence(
        candidate,
        report,
        policy,
        evaluation,
        decision=ApprovalDecision.REJECT,
    )
    outcome = evaluate(
        bundle,
        humans=(),
        evidence=(automated,),
        profile=GovernanceProfile.AUTOMATED_PROVISIONAL,
        assurance=AssuranceLevel.PROVISIONAL,
    )
    assert outcome.approval_record is not None
    assert outcome.approval_record.status is ApprovalRecordV1Status.NOT_APPROVED


def test_binding_mismatch_blocks(bundle) -> None:
    candidate, report, policy, evaluation, _, _ = bundle
    human = valid_human_approval_attestation(
        candidate,
        report,
        policy,
        evaluation,
        candidate_sha256="f" * 64,
    )
    outcome = evaluate(bundle, humans=(human,))
    assert outcome.status is ApprovalGovernanceOutcomeStatus.BLOCKED
    assert outcome.approval_record is None


def test_record_round_trip_and_hash_coherent_tampering(bundle) -> None:
    record = evaluate(bundle).approval_record
    assert record is not None
    assert ApprovalRecordV1.model_validate_json(record.model_dump_json()) == record
    values = record.model_dump(mode="python", exclude={"approval_record_sha256"})
    values["recorded_by"] = "hostile-recorder"
    forged = ApprovalRecordV1(
        **values,
        approval_record_sha256=approval_record_v1_record_sha256(**values),
    )
    assert forged != record
    with pytest.raises(ValidationError):
        ApprovalRecordV1.model_validate(
            {**forged.model_dump(mode="python"), "assurance_level": "DUAL_REVIEWED"}
        )


def test_assurance_order_is_explicit() -> None:
    assert assurance_satisfies(AssuranceLevel.DUAL_REVIEWED, AssuranceLevel.HUMAN_CONFIRMED)
    assert not assurance_satisfies(AssuranceLevel.PROVISIONAL, AssuranceLevel.HUMAN_CONFIRMED)
    assert ActorKind.HUMAN.value > ActorKind.AUTOMATED_SYSTEM.value  # unrelated lexical order
