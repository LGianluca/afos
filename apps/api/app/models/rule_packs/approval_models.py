from __future__ import annotations

import hmac
from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from afos_api.rule_packs.publication_policy_models import PublicationPolicyDecision
from afos_api.rule_packs.test_models import validate_utc_timestamp

IDENTIFIER_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]*$"
SEMVER_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"
MAX_IDENTIFIER_LENGTH = 100
MAX_VERSION_LENGTH = 100
MAX_ATTESTATIONS = 2
MAX_VIOLATIONS = 5
MAX_BLOCKING_FINDINGS = 20
APPROVAL_CONTRACT_VERSION = "afos.human-approval-record/v0"


class ApprovalModel(BaseModel):
    __test__: ClassVar[bool] = False
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )


class ApprovalEnum(StrEnum):
    __test__ = False


class ApprovalRole(ApprovalEnum):
    MEASURE_OWNER = "MEASURE_OWNER"
    INDEPENDENT_REVIEWER = "INDEPENDENT_REVIEWER"


class ApprovalDecision(ApprovalEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class ApprovalRecordDecision(ApprovalEnum):
    APPROVED = "APPROVED"
    NOT_APPROVED = "NOT_APPROVED"


class ApprovalRecordOutcomeStatus(ApprovalEnum):
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"


class ApprovalRecordViolationCode(ApprovalEnum):
    POLICY_EVALUATION_NOT_SATISFIED = "POLICY_EVALUATION_NOT_SATISFIED"
    REQUIRED_ROLE_MISSING = "REQUIRED_ROLE_MISSING"
    REQUIRED_ROLE_REJECTED = "REQUIRED_ROLE_REJECTED"
    REVIEWER_INDEPENDENCE_NOT_MET = "REVIEWER_INDEPENDENCE_NOT_MET"


VIOLATION_MESSAGES = {
    ApprovalRecordViolationCode.POLICY_EVALUATION_NOT_SATISFIED: (
        "publication policy evaluation is not satisfied"
    ),
    ApprovalRecordViolationCode.REQUIRED_ROLE_MISSING: "a required approval role is missing",
    ApprovalRecordViolationCode.REQUIRED_ROLE_REJECTED: "a required approval role rejected",
    ApprovalRecordViolationCode.REVIEWER_INDEPENDENCE_NOT_MET: (
        "approval reviewer independence is not met"
    ),
}


class ApprovalRecordBlockingReasonCode(ApprovalEnum):
    INPUT_CANDIDATE_INCOHERENT = "INPUT_CANDIDATE_INCOHERENT"
    INPUT_TEST_REPORT_INCOHERENT = "INPUT_TEST_REPORT_INCOHERENT"
    INPUT_POLICY_INCOHERENT = "INPUT_POLICY_INCOHERENT"
    INPUT_POLICY_EVALUATION_INCOHERENT = "INPUT_POLICY_EVALUATION_INCOHERENT"
    INPUT_ATTESTATION_INCOHERENT = "INPUT_ATTESTATION_INCOHERENT"
    APPROVAL_RECORD_METADATA_INVALID = "APPROVAL_RECORD_METADATA_INVALID"
    CONTRACT_VERSION_UNSUPPORTED = "CONTRACT_VERSION_UNSUPPORTED"
    ARTIFACT_IDENTITY_MISMATCH = "ARTIFACT_IDENTITY_MISMATCH"
    POLICY_EVALUATION_REPLAY_MISMATCH = "POLICY_EVALUATION_REPLAY_MISMATCH"
    ATTESTATION_BINDING_MISMATCH = "ATTESTATION_BINDING_MISMATCH"
    ATTESTATION_SET_INCOHERENT = "ATTESTATION_SET_INCOHERENT"
    ATTESTATION_TIME_INCOHERENT = "ATTESTATION_TIME_INCOHERENT"
    APPROVAL_RECORD_BUILD_FAILED = "APPROVAL_RECORD_BUILD_FAILED"


BLOCKING_MESSAGES = {
    ApprovalRecordBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT: (
        "candidate input is not coherent"
    ),
    ApprovalRecordBlockingReasonCode.INPUT_TEST_REPORT_INCOHERENT: (
        "test report input is not coherent"
    ),
    ApprovalRecordBlockingReasonCode.INPUT_POLICY_INCOHERENT: (
        "publication policy input is not coherent"
    ),
    ApprovalRecordBlockingReasonCode.INPUT_POLICY_EVALUATION_INCOHERENT: (
        "publication policy evaluation input is not coherent"
    ),
    ApprovalRecordBlockingReasonCode.INPUT_ATTESTATION_INCOHERENT: (
        "approval attestation input is not coherent"
    ),
    ApprovalRecordBlockingReasonCode.APPROVAL_RECORD_METADATA_INVALID: (
        "approval record metadata is invalid"
    ),
    ApprovalRecordBlockingReasonCode.CONTRACT_VERSION_UNSUPPORTED: (
        "a required contract version is unsupported"
    ),
    ApprovalRecordBlockingReasonCode.ARTIFACT_IDENTITY_MISMATCH: (
        "approval input artifact identities do not match"
    ),
    ApprovalRecordBlockingReasonCode.POLICY_EVALUATION_REPLAY_MISMATCH: (
        "publication policy evaluation replay does not match"
    ),
    ApprovalRecordBlockingReasonCode.ATTESTATION_BINDING_MISMATCH: (
        "approval attestation artifact binding does not match"
    ),
    ApprovalRecordBlockingReasonCode.ATTESTATION_SET_INCOHERENT: (
        "approval attestation set is not coherent"
    ),
    ApprovalRecordBlockingReasonCode.ATTESTATION_TIME_INCOHERENT: (
        "approval attestation time is not coherent"
    ),
    ApprovalRecordBlockingReasonCode.APPROVAL_RECORD_BUILD_FAILED: (
        "approval record construction failed"
    ),
}


class ApprovalAttestationV0(ApprovalModel):
    schema_version: Literal["afos.approval-attestation/v0"] = (
        "afos.approval-attestation/v0"
    )
    approval_contract_version: str = Field(
        default=APPROVAL_CONTRACT_VERSION, min_length=1, max_length=MAX_VERSION_LENGTH
    )
    attestation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=MAX_IDENTIFIER_LENGTH)
    role: ApprovalRole
    decision: ApprovalDecision
    actor_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=MAX_IDENTIFIER_LENGTH)
    attested_at: str
    decision_record_id: str = Field(
        pattern=IDENTIFIER_PATTERN, max_length=MAX_IDENTIFIER_LENGTH
    )
    candidate_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=MAX_IDENTIFIER_LENGTH)
    candidate_sha256: str = Field(pattern=SHA256_PATTERN)
    test_run_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=MAX_IDENTIFIER_LENGTH)
    test_report_sha256: str = Field(pattern=SHA256_PATTERN)
    policy_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=MAX_IDENTIFIER_LENGTH)
    policy_version: str = Field(pattern=SEMVER_PATTERN, max_length=MAX_VERSION_LENGTH)
    policy_sha256: str = Field(pattern=SHA256_PATTERN)
    policy_evaluation_id: str = Field(
        pattern=IDENTIFIER_PATTERN, max_length=MAX_IDENTIFIER_LENGTH
    )
    policy_evaluation_sha256: str = Field(pattern=SHA256_PATTERN)
    attestation_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("attested_at")
    @classmethod
    def validate_attested_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_attestation_hash(self) -> ApprovalAttestationV0:
        from afos_api.rule_packs.approval_hashes import approval_attestation_sha256

        if not hmac.compare_digest(
            approval_attestation_sha256(self), self.attestation_sha256
        ):
            raise ValueError("approval attestation hash mismatch")
        return self


class ApprovalRecordViolation(ApprovalModel):
    reason_code: ApprovalRecordViolationCode
    message: str
    subject_role: ApprovalRole | None = None

    @model_validator(mode="after")
    def validate_violation(self) -> ApprovalRecordViolation:
        if self.message != VIOLATION_MESSAGES[self.reason_code]:
            raise ValueError("approval violation message must be static")
        role_scoped = self.reason_code in {
            ApprovalRecordViolationCode.REQUIRED_ROLE_MISSING,
            ApprovalRecordViolationCode.REQUIRED_ROLE_REJECTED,
        }
        if role_scoped != (self.subject_role is not None):
            raise ValueError("approval violation subject is inconsistent")
        return self


def violation_sort_key(violation: ApprovalRecordViolation) -> tuple[str, str]:
    return violation.reason_code.value, (
        violation.subject_role.value if violation.subject_role is not None else ""
    )


def evaluate_approval_violations(
    policy_decision: PublicationPolicyDecision,
    attestations: tuple[ApprovalAttestationV0, ...],
) -> tuple[ApprovalRecordViolation, ...]:
    violations: set[ApprovalRecordViolation] = set()

    def add(code: ApprovalRecordViolationCode, role: ApprovalRole | None = None) -> None:
        violations.add(
            ApprovalRecordViolation(
                reason_code=code,
                message=VIOLATION_MESSAGES[code],
                subject_role=role,
            )
        )

    if policy_decision is not PublicationPolicyDecision.SATISFIED:
        add(ApprovalRecordViolationCode.POLICY_EVALUATION_NOT_SATISFIED)
    by_role = {item.role: item for item in attestations}
    for role in ApprovalRole:
        attestation = by_role.get(role)
        if attestation is None:
            add(ApprovalRecordViolationCode.REQUIRED_ROLE_MISSING, role)
        elif attestation.decision is ApprovalDecision.REJECT:
            add(ApprovalRecordViolationCode.REQUIRED_ROLE_REJECTED, role)
    if len(by_role) == 2 and len({item.actor_id for item in by_role.values()}) != 2:
        add(ApprovalRecordViolationCode.REVIEWER_INDEPENDENCE_NOT_MET)
    return tuple(sorted(violations, key=violation_sort_key))


class ApprovalRecord(ApprovalModel):
    schema_version: Literal["afos.approval-record/v0"] = "afos.approval-record/v0"
    approval_contract_version: Literal[APPROVAL_CONTRACT_VERSION] = (
        APPROVAL_CONTRACT_VERSION
    )
    decision: ApprovalRecordDecision
    approval_record_id: str = Field(
        pattern=IDENTIFIER_PATTERN, max_length=MAX_IDENTIFIER_LENGTH
    )
    recorded_at: str
    recorded_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=MAX_IDENTIFIER_LENGTH)
    candidate_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=MAX_IDENTIFIER_LENGTH)
    candidate_sha256: str = Field(pattern=SHA256_PATTERN)
    test_run_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=MAX_IDENTIFIER_LENGTH)
    test_report_sha256: str = Field(pattern=SHA256_PATTERN)
    policy_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=MAX_IDENTIFIER_LENGTH)
    policy_version: str = Field(pattern=SEMVER_PATTERN, max_length=MAX_VERSION_LENGTH)
    policy_sha256: str = Field(pattern=SHA256_PATTERN)
    policy_evaluation_id: str = Field(
        pattern=IDENTIFIER_PATTERN, max_length=MAX_IDENTIFIER_LENGTH
    )
    policy_evaluation_sha256: str = Field(pattern=SHA256_PATTERN)
    policy_evaluation_decision: PublicationPolicyDecision
    attestations: tuple[ApprovalAttestationV0, ...] = Field(max_length=MAX_ATTESTATIONS)
    violations: tuple[ApprovalRecordViolation, ...] = Field(max_length=MAX_VIOLATIONS)
    approval_record_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("recorded_at")
    @classmethod
    def validate_recorded_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_record(self) -> ApprovalRecord:
        from afos_api.rule_packs.approval_hashes import approval_record_sha256

        keys = tuple((item.role.value, item.attestation_id) for item in self.attestations)
        if keys != tuple(sorted(keys)):
            raise ValueError("approval attestations must be ordered")
        if len({item.attestation_id for item in self.attestations}) != len(
            self.attestations
        ) or len({item.role for item in self.attestations}) != len(self.attestations):
            raise ValueError("approval attestations must be unique")
        expected_binding = (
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
            != expected_binding
            or item.approval_contract_version != self.approval_contract_version
            for item in self.attestations
        ):
            raise ValueError("approval attestation binding must match record")
        if any(item.attested_at > self.recorded_at for item in self.attestations):
            raise ValueError("approval attestation cannot postdate record")
        if self.violations != tuple(
            sorted(set(self.violations), key=violation_sort_key)
        ):
            raise ValueError("approval violations must be unique and ordered")
        expected_violations = evaluate_approval_violations(
            self.policy_evaluation_decision, self.attestations
        )
        if expected_violations != self.violations:
            raise ValueError("approval violations are inconsistent")
        expected_decision = (
            ApprovalRecordDecision.APPROVED
            if not self.violations
            else ApprovalRecordDecision.NOT_APPROVED
        )
        if self.decision is not expected_decision:
            raise ValueError("approval record decision is inconsistent")
        if not hmac.compare_digest(
            approval_record_sha256(self), self.approval_record_sha256
        ):
            raise ValueError("approval record hash mismatch")
        return self


class ApprovalRecordBlockingFinding(ApprovalModel):
    reason_code: ApprovalRecordBlockingReasonCode
    message: str

    @model_validator(mode="after")
    def validate_finding(self) -> ApprovalRecordBlockingFinding:
        if self.message != BLOCKING_MESSAGES[self.reason_code]:
            raise ValueError("approval blocking message must be static")
        return self


def blocking_finding_sort_key(
    finding: ApprovalRecordBlockingFinding,
) -> tuple[str]:
    return (finding.reason_code.value,)


class ApprovalRecordOutcome(ApprovalModel):
    schema_version: Literal["afos.approval-record-outcome/v0"] = (
        "afos.approval-record-outcome/v0"
    )
    status: ApprovalRecordOutcomeStatus
    approval_record: ApprovalRecord | None
    blocking_findings: tuple[ApprovalRecordBlockingFinding, ...] = Field(
        max_length=MAX_BLOCKING_FINDINGS
    )

    @model_validator(mode="after")
    def validate_outcome(self) -> ApprovalRecordOutcome:
        if self.blocking_findings != tuple(
            sorted(set(self.blocking_findings), key=blocking_finding_sort_key)
        ):
            raise ValueError("approval blocking findings must be unique and ordered")
        if self.status is ApprovalRecordOutcomeStatus.COMPLETED:
            if self.approval_record is None or self.blocking_findings:
                raise ValueError("completed approval outcome requires a record and no findings")
        elif self.approval_record is not None or not self.blocking_findings:
            raise ValueError("blocked approval outcome requires findings and no record")
        return self
