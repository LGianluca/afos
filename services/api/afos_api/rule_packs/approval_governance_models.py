from __future__ import annotations

import hmac
from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from afos_api.rule_packs.approval_models import ApprovalDecision
from afos_api.rule_packs.publication_policy_models import PublicationPolicyDecision
from afos_api.rule_packs.test_models import validate_utc_timestamp

IDENTIFIER_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$"
SEMVER_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"
APPROVAL_GOVERNANCE_CONTRACT_VERSION = "afos.approval-governance/v1"
MAX_HUMAN_ATTESTATIONS = 2
MAX_AUTOMATED_EVIDENCE = 10
MAX_FINDINGS = 20


class GovernanceModel(BaseModel):
    __test__: ClassVar[bool] = False
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )


class GovernanceEnum(StrEnum):
    __test__ = False


class ActorKind(GovernanceEnum):
    HUMAN = "HUMAN"
    AUTOMATED_SYSTEM = "AUTOMATED_SYSTEM"


class GovernanceProfile(GovernanceEnum):
    SINGLE_ACCOUNTABLE_PUBLISHER = "SINGLE_ACCOUNTABLE_PUBLISHER"
    DUAL_HUMAN_REVIEW = "DUAL_HUMAN_REVIEW"
    AUTOMATED_PROVISIONAL = "AUTOMATED_PROVISIONAL"


class AssuranceLevel(GovernanceEnum):
    PROVISIONAL = "PROVISIONAL"
    HUMAN_CONFIRMED = "HUMAN_CONFIRMED"
    DUAL_REVIEWED = "DUAL_REVIEWED"


ASSURANCE_RANK: dict[AssuranceLevel, int] = {
    AssuranceLevel.PROVISIONAL: 0,
    AssuranceLevel.HUMAN_CONFIRMED: 1,
    AssuranceLevel.DUAL_REVIEWED: 2,
}


def assurance_satisfies(actual: AssuranceLevel, required: AssuranceLevel) -> bool:
    """Compare assurance using the explicit governance ordering."""
    return ASSURANCE_RANK[actual] >= ASSURANCE_RANK[required]


class GovernanceRole(GovernanceEnum):
    ACCOUNTABLE_PUBLISHER = "ACCOUNTABLE_PUBLISHER"
    MEASURE_OWNER = "MEASURE_OWNER"
    INDEPENDENT_REVIEWER = "INDEPENDENT_REVIEWER"


class ApprovalRecordV1Status(GovernanceEnum):
    APPROVED = "APPROVED"
    PROVISIONAL = "PROVISIONAL"
    NOT_APPROVED = "NOT_APPROVED"


class ApprovalGovernanceOutcomeStatus(GovernanceEnum):
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"


class ApprovalGovernanceBlockingReasonCode(GovernanceEnum):
    INPUT_CANDIDATE_INCOHERENT = "INPUT_CANDIDATE_INCOHERENT"
    INPUT_TEST_REPORT_INCOHERENT = "INPUT_TEST_REPORT_INCOHERENT"
    INPUT_POLICY_INCOHERENT = "INPUT_POLICY_INCOHERENT"
    INPUT_POLICY_EVALUATION_INCOHERENT = "INPUT_POLICY_EVALUATION_INCOHERENT"
    INPUT_HUMAN_ATTESTATION_INCOHERENT = "INPUT_HUMAN_ATTESTATION_INCOHERENT"
    INPUT_AUTOMATED_EVIDENCE_INCOHERENT = "INPUT_AUTOMATED_EVIDENCE_INCOHERENT"
    RECORD_METADATA_INVALID = "RECORD_METADATA_INVALID"
    CONTRACT_VERSION_UNSUPPORTED = "CONTRACT_VERSION_UNSUPPORTED"
    ARTIFACT_IDENTITY_MISMATCH = "ARTIFACT_IDENTITY_MISMATCH"
    POLICY_EVALUATION_REPLAY_MISMATCH = "POLICY_EVALUATION_REPLAY_MISMATCH"
    GOVERNANCE_PROFILE_MISMATCH = "GOVERNANCE_PROFILE_MISMATCH"
    ARTIFACT_BINDING_MISMATCH = "ARTIFACT_BINDING_MISMATCH"
    ARTIFACT_TIME_INCOHERENT = "ARTIFACT_TIME_INCOHERENT"
    RECORD_BUILD_FAILED = "RECORD_BUILD_FAILED"


BLOCKING_MESSAGES = {
    code: message
    for code, message in (
        (
            ApprovalGovernanceBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT,
            "candidate input is not coherent",
        ),
        (
            ApprovalGovernanceBlockingReasonCode.INPUT_TEST_REPORT_INCOHERENT,
            "test report input is not coherent",
        ),
        (
            ApprovalGovernanceBlockingReasonCode.INPUT_POLICY_INCOHERENT,
            "publication policy input is not coherent",
        ),
        (
            ApprovalGovernanceBlockingReasonCode.INPUT_POLICY_EVALUATION_INCOHERENT,
            "publication policy evaluation input is not coherent",
        ),
        (
            ApprovalGovernanceBlockingReasonCode.INPUT_HUMAN_ATTESTATION_INCOHERENT,
            "human approval attestation input is not coherent",
        ),
        (
            ApprovalGovernanceBlockingReasonCode.INPUT_AUTOMATED_EVIDENCE_INCOHERENT,
            "automated review evidence input is not coherent",
        ),
        (
            ApprovalGovernanceBlockingReasonCode.RECORD_METADATA_INVALID,
            "approval governance record metadata is invalid",
        ),
        (
            ApprovalGovernanceBlockingReasonCode.CONTRACT_VERSION_UNSUPPORTED,
            "a required contract version is unsupported",
        ),
        (
            ApprovalGovernanceBlockingReasonCode.ARTIFACT_IDENTITY_MISMATCH,
            "approval input artifact identities do not match",
        ),
        (
            ApprovalGovernanceBlockingReasonCode.POLICY_EVALUATION_REPLAY_MISMATCH,
            "publication policy evaluation replay does not match",
        ),
        (
            ApprovalGovernanceBlockingReasonCode.GOVERNANCE_PROFILE_MISMATCH,
            "actors, roles, profile, and assurance are incompatible",
        ),
        (
            ApprovalGovernanceBlockingReasonCode.ARTIFACT_BINDING_MISMATCH,
            "approval governance artifact binding does not match",
        ),
        (
            ApprovalGovernanceBlockingReasonCode.ARTIFACT_TIME_INCOHERENT,
            "approval governance artifact time is incoherent",
        ),
        (
            ApprovalGovernanceBlockingReasonCode.RECORD_BUILD_FAILED,
            "approval governance record construction failed",
        ),
    )
}


class ArtifactBinding(GovernanceModel):
    candidate_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    candidate_sha256: str = Field(pattern=SHA256_PATTERN)
    test_run_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    test_report_sha256: str = Field(pattern=SHA256_PATTERN)
    policy_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    policy_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    policy_sha256: str = Field(pattern=SHA256_PATTERN)
    policy_evaluation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    policy_evaluation_sha256: str = Field(pattern=SHA256_PATTERN)


class AutomatedReviewEvidenceV0(ArtifactBinding):
    schema_version: Literal["afos.automated-review-evidence/v0"] = (
        "afos.automated-review-evidence/v0"
    )
    governance_contract_version: Literal[APPROVAL_GOVERNANCE_CONTRACT_VERSION] = (
        APPROVAL_GOVERNANCE_CONTRACT_VERSION
    )
    evidence_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    actor_kind: Literal[ActorKind.AUTOMATED_SYSTEM] = ActorKind.AUTOMATED_SYSTEM
    reviewer_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    system_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    model_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN, max_length=100)
    decision: ApprovalDecision
    generated_at: str
    evidence_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("generated_at")
    @classmethod
    def validate_generated_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_hash(self) -> AutomatedReviewEvidenceV0:
        from afos_api.rule_packs.approval_governance_hashes import automated_review_evidence_sha256

        if not hmac.compare_digest(automated_review_evidence_sha256(self), self.evidence_sha256):
            raise ValueError("automated review evidence hash mismatch")
        return self


class HumanApprovalAttestationV0(ArtifactBinding):
    schema_version: Literal["afos.human-approval-attestation/v0"] = (
        "afos.human-approval-attestation/v0"
    )
    governance_contract_version: Literal[APPROVAL_GOVERNANCE_CONTRACT_VERSION] = (
        APPROVAL_GOVERNANCE_CONTRACT_VERSION
    )
    attestation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    actor_kind: Literal[ActorKind.HUMAN] = ActorKind.HUMAN
    actor_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    role: GovernanceRole
    decision: ApprovalDecision
    attested_at: str
    decision_record_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    attestation_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("attested_at")
    @classmethod
    def validate_attested_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_hash(self) -> HumanApprovalAttestationV0:
        from afos_api.rule_packs.approval_governance_hashes import human_approval_attestation_sha256

        if not hmac.compare_digest(
            human_approval_attestation_sha256(self), self.attestation_sha256
        ):
            raise ValueError("human approval attestation hash mismatch")
        return self


def expected_assurance(profile: GovernanceProfile) -> AssuranceLevel:
    return {
        GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER: AssuranceLevel.HUMAN_CONFIRMED,
        GovernanceProfile.DUAL_HUMAN_REVIEW: AssuranceLevel.DUAL_REVIEWED,
        GovernanceProfile.AUTOMATED_PROVISIONAL: AssuranceLevel.PROVISIONAL,
    }[profile]


def governance_composition_is_valid(
    profile: GovernanceProfile,
    assurance: AssuranceLevel,
    humans: tuple[HumanApprovalAttestationV0, ...],
    evidence: tuple[AutomatedReviewEvidenceV0, ...],
) -> bool:
    if assurance is not expected_assurance(profile):
        return False
    roles = tuple(item.role for item in humans)
    if profile is GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER:
        return len(humans) == 1 and roles == (GovernanceRole.ACCOUNTABLE_PUBLISHER,)
    if profile is GovernanceProfile.DUAL_HUMAN_REVIEW:
        return (
            len(humans) == 2
            and set(roles) == {GovernanceRole.MEASURE_OWNER, GovernanceRole.INDEPENDENT_REVIEWER}
            and len({item.actor_id for item in humans}) == 2
        )
    return not humans and bool(evidence)


class ApprovalRecordV1(ArtifactBinding):
    schema_version: Literal["afos.approval-record/v1"] = "afos.approval-record/v1"
    governance_contract_version: Literal[APPROVAL_GOVERNANCE_CONTRACT_VERSION] = (
        APPROVAL_GOVERNANCE_CONTRACT_VERSION
    )
    approval_record_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    recorded_at: str
    recorded_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    governance_profile: GovernanceProfile
    assurance_level: AssuranceLevel
    status: ApprovalRecordV1Status
    policy_evaluation_decision: PublicationPolicyDecision
    human_attestations: tuple[HumanApprovalAttestationV0, ...] = Field(
        max_length=MAX_HUMAN_ATTESTATIONS
    )
    automated_review_evidence: tuple[AutomatedReviewEvidenceV0, ...] = Field(
        max_length=MAX_AUTOMATED_EVIDENCE
    )
    human_attestation_count: int = Field(ge=0, le=MAX_HUMAN_ATTESTATIONS)
    automated_review_evidence_count: int = Field(ge=0, le=MAX_AUTOMATED_EVIDENCE)
    human_roles: tuple[GovernanceRole, ...] = Field(max_length=MAX_HUMAN_ATTESTATIONS)
    approval_record_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("recorded_at")
    @classmethod
    def validate_recorded_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_record(self) -> ApprovalRecordV1:
        from afos_api.rule_packs.approval_governance_hashes import approval_record_v1_sha256

        human_keys = tuple(
            (item.role.value, item.actor_id, item.attestation_id)
            for item in self.human_attestations
        )
        evidence_keys = tuple(
            (item.reviewer_id, item.evidence_id) for item in self.automated_review_evidence
        )
        if human_keys != tuple(sorted(human_keys)) or len(
            {item.attestation_id for item in self.human_attestations}
        ) != len(self.human_attestations):
            raise ValueError("human attestations must be unique and ordered")
        if evidence_keys != tuple(sorted(evidence_keys)) or len(
            {item.evidence_id for item in self.automated_review_evidence}
        ) != len(self.automated_review_evidence):
            raise ValueError("automated review evidence must be unique and ordered")
        if not governance_composition_is_valid(
            self.governance_profile,
            self.assurance_level,
            self.human_attestations,
            self.automated_review_evidence,
        ):
            raise ValueError("approval governance composition is invalid")
        if self.human_attestation_count != len(
            self.human_attestations
        ) or self.automated_review_evidence_count != len(self.automated_review_evidence):
            raise ValueError("approval governance counts are invalid")
        if self.human_roles != tuple(item.role for item in self.human_attestations):
            raise ValueError("approval governance roles are invalid")
        expected_status = ApprovalRecordV1Status.NOT_APPROVED
        human_approves = all(
            item.decision is ApprovalDecision.APPROVE for item in self.human_attestations
        )
        automated_approves = all(
            item.decision is ApprovalDecision.APPROVE for item in self.automated_review_evidence
        )
        if self.policy_evaluation_decision is PublicationPolicyDecision.SATISFIED:
            if (
                self.governance_profile is GovernanceProfile.AUTOMATED_PROVISIONAL
                and automated_approves
            ):
                expected_status = ApprovalRecordV1Status.PROVISIONAL
            elif (
                self.governance_profile
                in {
                    GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
                    GovernanceProfile.DUAL_HUMAN_REVIEW,
                }
                and human_approves
            ):
                expected_status = ApprovalRecordV1Status.APPROVED
        if self.status is not expected_status:
            raise ValueError("approval governance status is invalid")
        binding = (
            self.candidate_id,
            self.candidate_sha256,
            self.test_run_id,
            self.test_report_sha256,
            self.policy_id,
            self.policy_version,
            self.policy_sha256,
            self.policy_evaluation_id,
            self.policy_evaluation_sha256,
        )
        if any(
            (
                item.candidate_id,
                item.candidate_sha256,
                item.test_run_id,
                item.test_report_sha256,
                item.policy_id,
                item.policy_version,
                item.policy_sha256,
                item.policy_evaluation_id,
                item.policy_evaluation_sha256,
            )
            != binding
            for item in (*self.human_attestations, *self.automated_review_evidence)
        ):
            raise ValueError("approval governance bindings are invalid")
        if any(item.attested_at > self.recorded_at for item in self.human_attestations) or any(
            item.generated_at > self.recorded_at for item in self.automated_review_evidence
        ):
            raise ValueError("approval governance times are invalid")
        if not hmac.compare_digest(approval_record_v1_sha256(self), self.approval_record_sha256):
            raise ValueError("approval record v1 hash mismatch")
        return self


class ApprovalGovernanceBlockingFinding(GovernanceModel):
    reason_code: ApprovalGovernanceBlockingReasonCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_message(self) -> ApprovalGovernanceBlockingFinding:
        if self.message != BLOCKING_MESSAGES[self.reason_code]:
            raise ValueError("approval governance blocking message must be static")
        return self


class ApprovalGovernanceOutcome(GovernanceModel):
    schema_version: Literal["afos.approval-governance-outcome/v1"] = (
        "afos.approval-governance-outcome/v1"
    )
    status: ApprovalGovernanceOutcomeStatus
    approval_record: ApprovalRecordV1 | None
    blocking_findings: tuple[ApprovalGovernanceBlockingFinding, ...] = Field(
        max_length=MAX_FINDINGS
    )

    @model_validator(mode="after")
    def validate_outcome(self) -> ApprovalGovernanceOutcome:
        ordered = tuple(
            sorted(set(self.blocking_findings), key=lambda item: item.reason_code.value)
        )
        if self.blocking_findings != ordered:
            raise ValueError("approval governance findings must be unique and ordered")
        if self.status is ApprovalGovernanceOutcomeStatus.COMPLETED:
            if self.approval_record is None or self.blocking_findings:
                raise ValueError("completed governance outcome requires only a record")
        elif self.approval_record is not None or not self.blocking_findings:
            raise ValueError("blocked governance outcome requires only findings")
        return self
