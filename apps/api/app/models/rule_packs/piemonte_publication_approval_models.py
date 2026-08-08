from __future__ import annotations

import hmac
from typing import Literal

from pydantic import Field, field_validator, model_validator

from afos_api.rule_packs.approval_governance_models import (
    IDENTIFIER_PATTERN,
    SHA256_PATTERN,
    ActorKind,
    AssuranceLevel,
    GovernanceModel,
    GovernanceProfile,
    GovernanceRole,
)
from afos_api.rule_packs.publication_readiness_models import PublicationReadinessStatus
from afos_api.rule_packs.runner_models import TestRunReportStatus
from afos_api.rule_packs.test_models import validate_utc_timestamp
from afos_api.rules.models import LifecycleStatus

PIEMONTE_APPROVAL_CONTRACT_VERSION = "afos.piemonte-governed-publication-approval/v1"
EXPECTED_PACK_ID = "IT.PIE.VDPMI2026"
EXPECTED_PACK_VERSION = "0.2.1"
EXPECTED_REVIEWER_ID = "YEPA_RESEARCH_LLM_REVIEWER"
EXPECTED_PUBLISHER_ID = "YEPA_RESEARCH_GIANLUCA_LAMMINO"


class RuleVersionReference(GovernanceModel):
    rule_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    rule_version: str = Field(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$", max_length=100)


class EditorialDecisionReference(GovernanceModel):
    interpretation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    interpretation_version: str = Field(max_length=100)
    lifecycle_status: Literal[LifecycleStatus.APPROVED]
    authored_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    reviewed_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    decision_record_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)


class ReviewPacketNotice(GovernanceModel):
    source: Literal["READINESS", "POLICY", "DRAFT"]
    code: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    message: str = Field(min_length=1, max_length=500)

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        if any(ord(character) < 32 or ord(character) == 127 for character in value):
            raise ValueError("packet notice must be single-line text")
        return value


class FinalReviewPacketV0(GovernanceModel):
    schema_version: Literal["afos.final-review-packet/v0"] = "afos.final-review-packet/v0"
    contract_version: Literal[PIEMONTE_APPROVAL_CONTRACT_VERSION] = (
        PIEMONTE_APPROVAL_CONTRACT_VERSION
    )
    packet_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    prepared_at: str
    prepared_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    pack_id: Literal[EXPECTED_PACK_ID]
    pack_version: Literal[EXPECTED_PACK_VERSION]
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=200)
    pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    candidate_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    candidate_sha256: str = Field(pattern=SHA256_PATTERN)
    candidate_created_at: str
    candidate_created_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    test_run_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    test_report_sha256: str = Field(pattern=SHA256_PATTERN)
    test_executed_at: str
    test_executed_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    policy_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    policy_version: str = Field(max_length=100)
    policy_sha256: str = Field(pattern=SHA256_PATTERN)
    policy_evaluation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    policy_evaluation_sha256: str = Field(pattern=SHA256_PATTERN)
    policy_evaluated_at: str
    policy_evaluated_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    readiness_bundle_id: str | None = Field(
        default=None, pattern=IDENTIFIER_PATTERN, max_length=100
    )
    readiness_bundle_sha256: str = Field(pattern=SHA256_PATTERN)
    readiness_status: PublicationReadinessStatus
    rules: tuple[RuleVersionReference, ...] = Field(min_length=12, max_length=12)
    declared_rule_count: Literal[12]
    declared_case_count: Literal[49]
    completed_case_count: int = Field(ge=0, le=49)
    passed_case_count: int = Field(ge=0, le=49)
    failed_case_count: int = Field(ge=0, le=49)
    blocked_case_count: int = Field(ge=0, le=49)
    test_report_status: TestRunReportStatus
    direct_coverage_basis_points: int = Field(ge=0, le=10_000)
    execution_coverage_basis_points: int = Field(ge=0, le=10_000)
    findings: tuple[ReviewPacketNotice, ...] = Field(max_length=50)
    warnings: tuple[ReviewPacketNotice, ...] = Field(max_length=20)
    governance_profile: Literal[GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER]
    required_assurance: Literal[AssuranceLevel.HUMAN_CONFIRMED]
    automated_reviewer_id: Literal[EXPECTED_REVIEWER_ID]
    automated_actor_kind: Literal[ActorKind.AUTOMATED_SYSTEM]
    accountable_publisher_id: Literal[EXPECTED_PUBLISHER_ID]
    accountable_publisher_actor_kind: Literal[ActorKind.HUMAN]
    accountable_publisher_role: Literal[GovernanceRole.ACCOUNTABLE_PUBLISHER]
    editorial_decision_references: tuple[EditorialDecisionReference, ...] = Field(
        min_length=12, max_length=12
    )
    packet_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator(
        "prepared_at",
        "candidate_created_at",
        "test_executed_at",
        "policy_evaluated_at",
    )
    @classmethod
    def validate_timestamp(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_packet(self) -> FinalReviewPacketV0:
        from afos_api.rule_packs.piemonte_publication_approval_hashes import (
            final_review_packet_sha256,
        )

        rule_keys = tuple((item.rule_id, item.rule_version) for item in self.rules)
        editorial_keys = tuple(
            (item.interpretation_id, item.interpretation_version)
            for item in self.editorial_decision_references
        )
        notice_keys = tuple((item.source, item.code, item.message) for item in self.findings)
        warning_keys = tuple((item.source, item.code, item.message) for item in self.warnings)
        if rule_keys != tuple(sorted(set(rule_keys))):
            raise ValueError("packet rule catalog must be unique and ordered")
        if editorial_keys != tuple(sorted(set(editorial_keys))):
            raise ValueError("packet editorial catalog must be unique and ordered")
        if notice_keys != tuple(sorted(set(notice_keys))):
            raise ValueError("packet findings must be unique and ordered")
        if warning_keys != tuple(sorted(set(warning_keys))):
            raise ValueError("packet warnings must be unique and ordered")
        if self.completed_case_count != self.passed_case_count + self.failed_case_count:
            raise ValueError("packet test counters are inconsistent")
        if not (
            self.candidate_created_at
            <= self.test_executed_at
            <= self.policy_evaluated_at
            <= self.prepared_at
        ):
            raise ValueError("packet timestamps are not causally ordered")
        if self.readiness_status is PublicationReadinessStatus.READY_FOR_HUMAN_REVIEW:
            if (
                self.test_report_status is not TestRunReportStatus.PASSED
                or (self.completed_case_count, self.passed_case_count) != (49, 49)
                or self.failed_case_count != 0
                or self.blocked_case_count != 0
                or self.direct_coverage_basis_points != 10_000
                or self.execution_coverage_basis_points != 10_000
                or self.findings
            ):
                raise ValueError("ready packet metrics are inconsistent")
        if not hmac.compare_digest(final_review_packet_sha256(self), self.packet_sha256):
            raise ValueError("final review packet hash mismatch")
        return self
