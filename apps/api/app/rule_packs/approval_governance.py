from __future__ import annotations

import hmac
import re

from afos_api.rule_packs.approval_governance_hashes import (
    approval_record_v1_record_sha256,
)
from afos_api.rule_packs.approval_governance_models import (
    APPROVAL_GOVERNANCE_CONTRACT_VERSION,
    BLOCKING_MESSAGES,
    MAX_AUTOMATED_EVIDENCE,
    MAX_HUMAN_ATTESTATIONS,
    ApprovalGovernanceBlockingFinding,
    ApprovalGovernanceBlockingReasonCode,
    ApprovalGovernanceOutcome,
    ApprovalGovernanceOutcomeStatus,
    ApprovalRecordV1,
    ApprovalRecordV1Status,
    AssuranceLevel,
    AutomatedReviewEvidenceV0,
    GovernanceProfile,
    HumanApprovalAttestationV0,
    governance_composition_is_valid,
)
from afos_api.rule_packs.approval_models import ApprovalDecision
from afos_api.rule_packs.candidate_models import PublicationCandidate
from afos_api.rule_packs.publication_policy import evaluate_publication_policy
from afos_api.rule_packs.publication_policy_models import (
    CANDIDATE_CONTRACT_VERSION,
    EVALUATOR_CONTRACT_VERSION,
    RULE_ENGINE_CONTRACT_VERSION,
    RUNNER_CONTRACT_VERSION,
    PublicationPolicyDecision,
    PublicationPolicyEvaluation,
    PublicationPolicyOutcomeStatus,
    PublicationPolicyV0,
)
from afos_api.rule_packs.runner_models import TestRunReport
from afos_api.rule_packs.test_models import validate_utc_timestamp

IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")


def evaluate_approval_governance(
    candidate: PublicationCandidate,
    test_report: TestRunReport,
    policy: PublicationPolicyV0,
    policy_evaluation: PublicationPolicyEvaluation,
    human_attestations: tuple[HumanApprovalAttestationV0, ...],
    automated_review_evidence: tuple[AutomatedReviewEvidenceV0, ...],
    *,
    governance_profile: GovernanceProfile,
    assurance_level: AssuranceLevel,
    approval_record_id: str,
    recorded_at: str,
    recorded_by: str,
) -> ApprovalGovernanceOutcome:
    """Build a v1 governance record without trusting caller-owned instances."""
    if not _metadata_valid(approval_record_id, recorded_at, recorded_by):
        return _blocked(ApprovalGovernanceBlockingReasonCode.RECORD_METADATA_INVALID)
    if (
        type(governance_profile) is not GovernanceProfile
        or type(assurance_level) is not AssuranceLevel
    ):
        return _blocked(ApprovalGovernanceBlockingReasonCode.GOVERNANCE_PROFILE_MISMATCH)

    candidate_v = _round_trip(PublicationCandidate, candidate)
    if candidate_v is None:
        return _blocked(ApprovalGovernanceBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT)
    report_v = _round_trip(TestRunReport, test_report)
    if report_v is None:
        return _blocked(ApprovalGovernanceBlockingReasonCode.INPUT_TEST_REPORT_INCOHERENT)
    policy_v = _round_trip(PublicationPolicyV0, policy)
    if policy_v is None:
        return _blocked(ApprovalGovernanceBlockingReasonCode.INPUT_POLICY_INCOHERENT)
    evaluation_v = _round_trip(PublicationPolicyEvaluation, policy_evaluation)
    if evaluation_v is None:
        return _blocked(ApprovalGovernanceBlockingReasonCode.INPUT_POLICY_EVALUATION_INCOHERENT)

    humans_v = _round_trip_tuple(
        HumanApprovalAttestationV0,
        human_attestations,
        MAX_HUMAN_ATTESTATIONS,
    )
    if humans_v is None:
        return _blocked(ApprovalGovernanceBlockingReasonCode.INPUT_HUMAN_ATTESTATION_INCOHERENT)
    evidence_v = _round_trip_tuple(
        AutomatedReviewEvidenceV0,
        automated_review_evidence,
        MAX_AUTOMATED_EVIDENCE,
    )
    if evidence_v is None:
        return _blocked(ApprovalGovernanceBlockingReasonCode.INPUT_AUTOMATED_EVIDENCE_INCOHERENT)
    if not _contracts_supported(candidate_v, report_v, policy_v, evaluation_v):
        return _blocked(ApprovalGovernanceBlockingReasonCode.CONTRACT_VERSION_UNSUPPORTED)
    if not _identity_matches(candidate_v, report_v, policy_v, evaluation_v):
        return _blocked(ApprovalGovernanceBlockingReasonCode.ARTIFACT_IDENTITY_MISMATCH)

    try:
        replay = evaluate_publication_policy(
            candidate_v,
            report_v,
            policy_v,
            evaluation_id=evaluation_v.evaluation_id,
            evaluated_at=evaluation_v.evaluated_at,
            evaluated_by=evaluation_v.evaluated_by,
        )
        if (
            replay.status is not PublicationPolicyOutcomeStatus.COMPLETED
            or replay.evaluation != evaluation_v
        ):
            raise ValueError("policy replay mismatch")
    except Exception:
        return _blocked(ApprovalGovernanceBlockingReasonCode.POLICY_EVALUATION_REPLAY_MISMATCH)

    humans_v = tuple(
        sorted(
            humans_v,
            key=lambda item: (item.role.value, item.actor_id, item.attestation_id),
        )
    )
    evidence_v = tuple(sorted(evidence_v, key=lambda item: (item.reviewer_id, item.evidence_id)))
    if (
        len({item.attestation_id for item in humans_v}) != len(humans_v)
        or len({item.evidence_id for item in evidence_v}) != len(evidence_v)
        or not governance_composition_is_valid(
            governance_profile, assurance_level, humans_v, evidence_v
        )
    ):
        return _blocked(ApprovalGovernanceBlockingReasonCode.GOVERNANCE_PROFILE_MISMATCH)
    expected_binding = _binding(candidate_v, report_v, policy_v, evaluation_v)
    if any(not _binding_matches(item, expected_binding) for item in (*humans_v, *evidence_v)):
        return _blocked(ApprovalGovernanceBlockingReasonCode.ARTIFACT_BINDING_MISMATCH)
    if any(item.attested_at > recorded_at for item in humans_v) or any(
        item.generated_at > recorded_at for item in evidence_v
    ):
        return _blocked(ApprovalGovernanceBlockingReasonCode.ARTIFACT_TIME_INCOHERENT)

    status = ApprovalRecordV1Status.NOT_APPROVED
    if evaluation_v.decision is PublicationPolicyDecision.SATISFIED:
        if governance_profile is GovernanceProfile.AUTOMATED_PROVISIONAL and all(
            item.decision is ApprovalDecision.APPROVE for item in evidence_v
        ):
            status = ApprovalRecordV1Status.PROVISIONAL
        elif governance_profile in {
            GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
            GovernanceProfile.DUAL_HUMAN_REVIEW,
        } and all(item.decision is ApprovalDecision.APPROVE for item in humans_v):
            status = ApprovalRecordV1Status.APPROVED
    values = {
        "schema_version": "afos.approval-record/v1",
        "governance_contract_version": APPROVAL_GOVERNANCE_CONTRACT_VERSION,
        "approval_record_id": approval_record_id,
        "recorded_at": recorded_at,
        "recorded_by": recorded_by,
        "governance_profile": governance_profile,
        "assurance_level": assurance_level,
        "status": status,
        "policy_evaluation_decision": evaluation_v.decision,
        **expected_binding,
        "human_attestations": humans_v,
        "automated_review_evidence": evidence_v,
        "human_attestation_count": len(humans_v),
        "automated_review_evidence_count": len(evidence_v),
        "human_roles": tuple(item.role for item in humans_v),
    }
    try:
        record = ApprovalRecordV1(
            **values,
            approval_record_sha256=approval_record_v1_record_sha256(**values),
        )
        record = ApprovalRecordV1.model_validate_json(record.model_dump_json())
        return ApprovalGovernanceOutcome(
            status=ApprovalGovernanceOutcomeStatus.COMPLETED,
            approval_record=record,
            blocking_findings=(),
        )
    except Exception:
        return _blocked(ApprovalGovernanceBlockingReasonCode.RECORD_BUILD_FAILED)


def _round_trip(model_type, value):
    try:
        if type(value) is not model_type:
            raise TypeError("unsupported artifact type")
        return model_type.model_validate_json(model_type.model_dump_json(value))
    except Exception:
        return None


def _round_trip_tuple(model_type, values, maximum):
    try:
        if type(values) is not tuple or len(values) > maximum:
            raise TypeError("unsupported artifact collection")
        if any(type(item) is not model_type for item in values):
            raise TypeError("unsupported artifact type")
        return tuple(
            model_type.model_validate_json(model_type.model_dump_json(item)) for item in values
        )
    except Exception:
        return None


def _metadata_valid(*values: object) -> bool:
    record_id, recorded_at, recorded_by = values
    if any(
        not isinstance(item, str) or IDENTIFIER_RE.fullmatch(item) is None
        for item in (record_id, recorded_by)
    ):
        return False
    try:
        validate_utc_timestamp(recorded_at)
    except (TypeError, ValueError):
        return False
    return True


def _contracts_supported(candidate, report, policy, evaluation) -> bool:
    return (
        candidate.candidate_contract_version == CANDIDATE_CONTRACT_VERSION
        and report.runner_contract_version == RUNNER_CONTRACT_VERSION
        and report.rule_engine_contract_version == RULE_ENGINE_CONTRACT_VERSION
        and policy.candidate_contract_version == CANDIDATE_CONTRACT_VERSION
        and policy.runner_contract_version == RUNNER_CONTRACT_VERSION
        and policy.rule_engine_contract_version == RULE_ENGINE_CONTRACT_VERSION
        and evaluation.evaluator_contract_version == EVALUATOR_CONTRACT_VERSION
    )


def _identity_matches(candidate, report, policy, evaluation) -> bool:
    return (
        candidate.candidate_id,
        candidate.candidate_sha256,
        candidate.pack_id,
        candidate.pack_version,
        candidate.measure_id,
        candidate.measure_version,
    ) == (
        report.candidate_id,
        report.candidate_sha256,
        report.pack_id,
        report.pack_version,
        report.measure_id,
        report.measure_version,
    ) and (
        evaluation.candidate_id,
        evaluation.candidate_sha256,
        evaluation.test_run_id,
        evaluation.test_report_sha256,
        evaluation.policy,
        evaluation.policy_sha256,
    ) == (
        candidate.candidate_id,
        candidate.candidate_sha256,
        report.run_id,
        report.test_report_sha256,
        policy,
        policy.policy_sha256,
    )


def _binding(candidate, report, policy, evaluation) -> dict[str, object]:
    return {
        "candidate_id": candidate.candidate_id,
        "candidate_sha256": candidate.candidate_sha256,
        "test_run_id": report.run_id,
        "test_report_sha256": report.test_report_sha256,
        "policy_id": policy.policy_id,
        "policy_version": policy.policy_version,
        "policy_sha256": policy.policy_sha256,
        "policy_evaluation_id": evaluation.evaluation_id,
        "policy_evaluation_sha256": evaluation.policy_evaluation_sha256,
    }


def _binding_matches(item, expected: dict[str, object]) -> bool:
    if any(
        getattr(item, key) != expected[key]
        for key in (
            "candidate_id",
            "test_run_id",
            "policy_id",
            "policy_version",
            "policy_evaluation_id",
        )
    ):
        return False
    return all(
        hmac.compare_digest(getattr(item, key), expected[key])
        for key in (
            "candidate_sha256",
            "test_report_sha256",
            "policy_sha256",
            "policy_evaluation_sha256",
        )
    )


def _blocked(code: ApprovalGovernanceBlockingReasonCode) -> ApprovalGovernanceOutcome:
    finding = ApprovalGovernanceBlockingFinding(reason_code=code, message=BLOCKING_MESSAGES[code])
    return ApprovalGovernanceOutcome(
        status=ApprovalGovernanceOutcomeStatus.BLOCKED,
        approval_record=None,
        blocking_findings=(finding,),
    )
