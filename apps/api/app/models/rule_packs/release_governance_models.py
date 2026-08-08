from __future__ import annotations

import hmac
from typing import Literal

from pydantic import Field, field_validator, model_validator

from afos_api.rule_packs.approval_governance_models import (
    ApprovalRecordV1Status,
    AssuranceLevel,
    GovernanceModel,
    GovernanceProfile,
    expected_assurance,
)
from afos_api.rule_packs.release_models import (
    IDENTIFIER_PATTERN,
    MAX_RULES,
    SEMVER_PATTERN,
    SHA256_PATTERN,
    ExecutableRuleEntry,
    PublicationReleaseBlockingFinding,
    PublicationReleaseOutcomeStatus,
    PublicationReleaseViolation,
    RuleLifecycleTransitionEvent,
)
from afos_api.rule_packs.test_models import validate_utc_timestamp
from afos_api.rules.models import BindingLevel, LifecycleStatus

RELEASE_GOVERNANCE_CONTRACT_VERSION = "afos.rule-pack-publication-release/v1"


class RuleLifecycleTransitionV1(GovernanceModel):
    rule_id: str = Field(min_length=1, max_length=100)
    rule_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    from_lifecycle: Literal[LifecycleStatus.DRAFT] = LifecycleStatus.DRAFT
    to_lifecycle: Literal[LifecycleStatus.APPROVED] = LifecycleStatus.APPROVED
    from_binding: Literal[BindingLevel.UNVALIDATED] = BindingLevel.UNVALIDATED
    to_binding: Literal[BindingLevel.VALIDATED] = BindingLevel.VALIDATED
    event_code: Literal[RuleLifecycleTransitionEvent.PUBLICATION_RELEASED] = (
        RuleLifecycleTransitionEvent.PUBLICATION_RELEASED
    )
    release_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    transitioned_at: str
    transitioned_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    decision_record_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    approval_record_sha256: str = Field(pattern=SHA256_PATTERN)
    governance_profile: GovernanceProfile
    assurance_level: AssuranceLevel

    @field_validator("transitioned_at")
    @classmethod
    def validate_time(cls, value: str) -> str:
        return validate_utc_timestamp(value)


class RulePackReleaseV1(GovernanceModel):
    schema_version: Literal["afos.rule-pack-release/v1"] = "afos.rule-pack-release/v1"
    release_contract_version: Literal[RELEASE_GOVERNANCE_CONTRACT_VERSION] = (
        RELEASE_GOVERNANCE_CONTRACT_VERSION
    )
    release_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    released_at: str
    released_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    decision_record_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    candidate_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    candidate_sha256: str = Field(pattern=SHA256_PATTERN)
    draft_pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    test_run_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    test_report_sha256: str = Field(pattern=SHA256_PATTERN)
    policy_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    policy_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    policy_sha256: str = Field(pattern=SHA256_PATTERN)
    policy_evaluation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    policy_evaluation_sha256: str = Field(pattern=SHA256_PATTERN)
    approval_record_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    approval_record_sha256: str = Field(pattern=SHA256_PATTERN)
    governance_profile: GovernanceProfile
    assurance_level: AssuranceLevel
    approval_status: ApprovalRecordV1Status
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    executable_catalog_sha256: str = Field(pattern=SHA256_PATTERN)
    transitions: tuple[RuleLifecycleTransitionV1, ...] = Field(min_length=1, max_length=MAX_RULES)
    release_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("released_at")
    @classmethod
    def validate_time(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_release(self) -> RulePackReleaseV1:
        from afos_api.rule_packs.release_governance_hashes import rule_pack_release_v1_sha256

        if type(self.transitions) is not tuple or any(
            type(item) is not RuleLifecycleTransitionV1 for item in self.transitions
        ):
            raise ValueError("v1 release transitions require exact built-in types")
        keys = tuple((item.rule_id, item.rule_version) for item in self.transitions)
        if keys != tuple(sorted(set(keys))):
            raise ValueError("v1 release transitions must be unique and ordered")
        if any(
            (
                item.release_id,
                item.transitioned_at,
                item.transitioned_by,
                item.decision_record_id,
                item.governance_profile,
                item.assurance_level,
            )
            != (
                self.release_id,
                self.released_at,
                self.released_by,
                self.decision_record_id,
                self.governance_profile,
                self.assurance_level,
            )
            for item in self.transitions
        ):
            raise ValueError("v1 release transition binding mismatch")
        if any(
            not hmac.compare_digest(item.approval_record_sha256, self.approval_record_sha256)
            for item in self.transitions
        ):
            raise ValueError("v1 release transition approval hash mismatch")
        expected_status = (
            ApprovalRecordV1Status.PROVISIONAL
            if self.governance_profile is GovernanceProfile.AUTOMATED_PROVISIONAL
            else ApprovalRecordV1Status.APPROVED
        )
        if (
            self.assurance_level is not expected_assurance(self.governance_profile)
            or self.approval_status is not expected_status
        ):
            raise ValueError("v1 release governance classification is inconsistent")
        if not hmac.compare_digest(rule_pack_release_v1_sha256(self), self.release_sha256):
            raise ValueError("v1 release hash mismatch")
        return self


class ExecutableRulePackV1(GovernanceModel):
    schema_version: Literal["afos.executable-rule-pack/v1"] = "afos.executable-rule-pack/v1"
    release_contract_version: Literal[RELEASE_GOVERNANCE_CONTRACT_VERSION] = (
        RELEASE_GOVERNANCE_CONTRACT_VERSION
    )
    release_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    release_sha256: str = Field(pattern=SHA256_PATTERN)
    governance_profile: GovernanceProfile
    assurance_level: AssuranceLevel
    approval_status: ApprovalRecordV1Status
    draft_pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    executable_catalog_sha256: str = Field(pattern=SHA256_PATTERN)
    entries: tuple[ExecutableRuleEntry, ...] = Field(min_length=1, max_length=MAX_RULES)
    executable_rule_pack_sha256: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_pack(self) -> ExecutableRulePackV1:
        from afos_api.rule_packs.release_governance_hashes import executable_rule_pack_v1_sha256
        from afos_api.rule_packs.release_hashes import executable_rule_catalog_sha256

        if type(self.entries) is not tuple or any(
            type(item) is not ExecutableRuleEntry for item in self.entries
        ):
            raise ValueError("v1 executable rules require exact built-in types")
        keys = tuple((item.rule_id, item.rule_version) for item in self.entries)
        if keys != tuple(sorted(set(keys))):
            raise ValueError("v1 executable rules must be unique and ordered")
        if not hmac.compare_digest(
            executable_rule_catalog_sha256(self.entries), self.executable_catalog_sha256
        ):
            raise ValueError("v1 executable catalog hash mismatch")
        if not hmac.compare_digest(
            executable_rule_pack_v1_sha256(self), self.executable_rule_pack_sha256
        ):
            raise ValueError("v1 executable pack hash mismatch")
        expected_status = (
            ApprovalRecordV1Status.PROVISIONAL
            if self.governance_profile is GovernanceProfile.AUTOMATED_PROVISIONAL
            else ApprovalRecordV1Status.APPROVED
        )
        if (
            self.assurance_level is not expected_assurance(self.governance_profile)
            or self.approval_status is not expected_status
        ):
            raise ValueError("v1 executable pack governance classification is inconsistent")
        return self


class PublicationReleaseOutcomeV1(GovernanceModel):
    schema_version: Literal["afos.publication-release-outcome/v1"] = (
        "afos.publication-release-outcome/v1"
    )
    status: PublicationReleaseOutcomeStatus
    rule_pack_release: RulePackReleaseV1 | None
    executable_rule_pack: ExecutableRulePackV1 | None
    release_violations: tuple[PublicationReleaseViolation, ...]
    blocking_findings: tuple[PublicationReleaseBlockingFinding, ...]

    @model_validator(mode="after")
    def validate_outcome(self) -> PublicationReleaseOutcomeV1:
        if self.release_violations != tuple(
            sorted(set(self.release_violations), key=lambda item: item.reason_code.value)
        ) or self.blocking_findings != tuple(
            sorted(set(self.blocking_findings), key=lambda item: item.reason_code.value)
        ):
            raise ValueError("v1 release findings must be unique and ordered")
        if self.status is PublicationReleaseOutcomeStatus.RELEASED:
            if (
                self.rule_pack_release is None
                or self.executable_rule_pack is None
                or self.release_violations
                or self.blocking_findings
            ):
                raise ValueError("released v1 outcome requires complete artifacts")
            release, pack = self.rule_pack_release, self.executable_rule_pack
            if (
                release.release_id,
                release.governance_profile,
                release.assurance_level,
                release.approval_status,
            ) != (
                pack.release_id,
                pack.governance_profile,
                pack.assurance_level,
                pack.approval_status,
            ):
                raise ValueError("v1 release and pack binding mismatch")
            if not hmac.compare_digest(release.release_sha256, pack.release_sha256):
                raise ValueError("v1 release and pack hash binding mismatch")
            if (
                release.draft_pack_semantic_sha256,
                release.pack_id,
                release.pack_version,
                release.measure_id,
                release.measure_version,
                release.executable_catalog_sha256,
            ) != (
                pack.draft_pack_semantic_sha256,
                pack.pack_id,
                pack.pack_version,
                pack.measure_id,
                pack.measure_version,
                pack.executable_catalog_sha256,
            ) or tuple((item.rule_id, item.rule_version) for item in release.transitions) != tuple(
                (item.rule_id, item.rule_version) for item in pack.entries
            ):
                raise ValueError("v1 release and pack provenance binding mismatch")
        elif self.status is PublicationReleaseOutcomeStatus.NOT_RELEASED:
            if (
                self.rule_pack_release is not None
                or self.executable_rule_pack is not None
                or not self.release_violations
                or self.blocking_findings
            ):
                raise ValueError("not-released v1 outcome requires only violations")
        elif (
            self.rule_pack_release is not None
            or self.executable_rule_pack is not None
            or self.release_violations
            or not self.blocking_findings
        ):
            raise ValueError("blocked v1 outcome requires only blocking findings")
        return self
