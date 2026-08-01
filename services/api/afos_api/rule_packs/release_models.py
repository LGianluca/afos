from __future__ import annotations

import hmac
from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from afos_api.rule_packs.test_models import validate_utc_timestamp
from afos_api.rules.models import BindingLevel, LifecycleStatus, Rule

IDENTIFIER_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$"
RULE_ID_PATTERN = r"^[A-Z0-9][A-Z0-9._-]{0,99}$"
SEMVER_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"
MAX_RULES = 100
MAX_VIOLATIONS = 2
MAX_BLOCKING_FINDINGS = 20
RELEASE_CONTRACT_VERSION = "afos.rule-pack-publication-release/v0"


class PublicationReleaseModel(BaseModel):
    __test__: ClassVar[bool] = False
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )


class PublicationReleaseEnum(StrEnum):
    __test__ = False


class PublicationReleaseOutcomeStatus(PublicationReleaseEnum):
    RELEASED = "RELEASED"
    NOT_RELEASED = "NOT_RELEASED"
    BLOCKED = "BLOCKED"


class PublicationReleaseViolationCode(PublicationReleaseEnum):
    POLICY_EVALUATION_NOT_SATISFIED = "POLICY_EVALUATION_NOT_SATISFIED"
    APPROVAL_RECORD_NOT_APPROVED = "APPROVAL_RECORD_NOT_APPROVED"


VIOLATION_MESSAGES = {
    PublicationReleaseViolationCode.POLICY_EVALUATION_NOT_SATISFIED: (
        "publication policy evaluation is not satisfied"
    ),
    PublicationReleaseViolationCode.APPROVAL_RECORD_NOT_APPROVED: (
        "approval record does not authorize release"
    ),
}


class PublicationReleaseBlockingReasonCode(PublicationReleaseEnum):
    INPUT_CANDIDATE_INCOHERENT = "INPUT_CANDIDATE_INCOHERENT"
    INPUT_TEST_REPORT_INCOHERENT = "INPUT_TEST_REPORT_INCOHERENT"
    INPUT_POLICY_INCOHERENT = "INPUT_POLICY_INCOHERENT"
    INPUT_POLICY_EVALUATION_INCOHERENT = "INPUT_POLICY_EVALUATION_INCOHERENT"
    INPUT_APPROVAL_RECORD_INCOHERENT = "INPUT_APPROVAL_RECORD_INCOHERENT"
    RELEASE_METADATA_INVALID = "RELEASE_METADATA_INVALID"
    CONTRACT_VERSION_UNSUPPORTED = "CONTRACT_VERSION_UNSUPPORTED"
    ARTIFACT_IDENTITY_MISMATCH = "ARTIFACT_IDENTITY_MISMATCH"
    CANDIDATE_REPORT_CATALOG_MISMATCH = "CANDIDATE_REPORT_CATALOG_MISMATCH"
    POLICY_EVALUATION_REPLAY_MISMATCH = "POLICY_EVALUATION_REPLAY_MISMATCH"
    APPROVAL_RECORD_REPLAY_MISMATCH = "APPROVAL_RECORD_REPLAY_MISMATCH"
    RELEASE_TIME_INCOHERENT = "RELEASE_TIME_INCOHERENT"
    RULE_PROMOTION_FAILED = "RULE_PROMOTION_FAILED"
    EXECUTABLE_CATALOG_BUILD_FAILED = "EXECUTABLE_CATALOG_BUILD_FAILED"
    RELEASE_BUILD_FAILED = "RELEASE_BUILD_FAILED"
    EXECUTABLE_RULE_PACK_BUILD_FAILED = "EXECUTABLE_RULE_PACK_BUILD_FAILED"


BLOCKING_MESSAGES = {
    PublicationReleaseBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT: (
        "candidate input is not coherent"
    ),
    PublicationReleaseBlockingReasonCode.INPUT_TEST_REPORT_INCOHERENT: (
        "test report input is not coherent"
    ),
    PublicationReleaseBlockingReasonCode.INPUT_POLICY_INCOHERENT: (
        "publication policy input is not coherent"
    ),
    PublicationReleaseBlockingReasonCode.INPUT_POLICY_EVALUATION_INCOHERENT: (
        "publication policy evaluation input is not coherent"
    ),
    PublicationReleaseBlockingReasonCode.INPUT_APPROVAL_RECORD_INCOHERENT: (
        "approval record input is not coherent"
    ),
    PublicationReleaseBlockingReasonCode.RELEASE_METADATA_INVALID: (
        "release metadata is invalid"
    ),
    PublicationReleaseBlockingReasonCode.CONTRACT_VERSION_UNSUPPORTED: (
        "a required contract version is unsupported"
    ),
    PublicationReleaseBlockingReasonCode.ARTIFACT_IDENTITY_MISMATCH: (
        "release input artifact identities do not match"
    ),
    PublicationReleaseBlockingReasonCode.CANDIDATE_REPORT_CATALOG_MISMATCH: (
        "candidate and test report catalogs do not match"
    ),
    PublicationReleaseBlockingReasonCode.POLICY_EVALUATION_REPLAY_MISMATCH: (
        "publication policy evaluation replay does not match"
    ),
    PublicationReleaseBlockingReasonCode.APPROVAL_RECORD_REPLAY_MISMATCH: (
        "approval record replay does not match"
    ),
    PublicationReleaseBlockingReasonCode.RELEASE_TIME_INCOHERENT: (
        "release time is inconsistent with approval"
    ),
    PublicationReleaseBlockingReasonCode.RULE_PROMOTION_FAILED: (
        "rule promotion failed"
    ),
    PublicationReleaseBlockingReasonCode.EXECUTABLE_CATALOG_BUILD_FAILED: (
        "executable rule catalog construction failed"
    ),
    PublicationReleaseBlockingReasonCode.RELEASE_BUILD_FAILED: (
        "rule pack release construction failed"
    ),
    PublicationReleaseBlockingReasonCode.EXECUTABLE_RULE_PACK_BUILD_FAILED: (
        "executable rule pack construction failed"
    ),
}


class RuleLifecycleTransitionEvent(PublicationReleaseEnum):
    PUBLICATION_RELEASED = "PUBLICATION_RELEASED"


class ExecutableRuleEntry(PublicationReleaseModel):
    rule: Rule
    rule_id: str = Field(pattern=RULE_ID_PATTERN, max_length=100)
    rule_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    source_sha256: str = Field(pattern=SHA256_PATTERN)
    draft_rule_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    interpretation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    interpretation_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    executable_rule_sha256: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_entry(self) -> ExecutableRuleEntry:
        from afos_api.rule_packs.release_hashes import executable_rule_sha256

        validated_rule = Rule.model_validate_json(self.rule.model_dump_json())
        if validated_rule != self.rule:
            raise ValueError("executable rule is not coherent")
        if (self.rule.id, self.rule.rule_version) != (self.rule_id, self.rule_version):
            raise ValueError("executable rule identity mismatch")
        if (
            self.rule.lifecycle_status is not LifecycleStatus.APPROVED
            or self.rule.binding_level is not BindingLevel.VALIDATED
            or not self.rule.is_executable
        ):
            raise ValueError("executable rule must be approved, validated, and executable")
        if not hmac.compare_digest(
            executable_rule_sha256(self), self.executable_rule_sha256
        ):
            raise ValueError("executable rule hash mismatch")
        return self


class RuleLifecycleTransition(PublicationReleaseModel):
    rule_id: str = Field(pattern=RULE_ID_PATTERN, max_length=100)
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

    @field_validator("transitioned_at")
    @classmethod
    def validate_transitioned_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)


class RulePackRelease(PublicationReleaseModel):
    schema_version: Literal["afos.rule-pack-release/v0"] = "afos.rule-pack-release/v0"
    release_contract_version: Literal[RELEASE_CONTRACT_VERSION] = RELEASE_CONTRACT_VERSION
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
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    executable_catalog_sha256: str = Field(pattern=SHA256_PATTERN)
    transitions: tuple[RuleLifecycleTransition, ...] = Field(
        min_length=1, max_length=MAX_RULES
    )
    release_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("released_at")
    @classmethod
    def validate_released_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @field_validator("measure_version")
    @classmethod
    def validate_measure_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("measure version cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_release(self) -> RulePackRelease:
        from afos_api.rule_packs.release_hashes import rule_pack_release_sha256

        keys = tuple((item.rule_id, item.rule_version) for item in self.transitions)
        if keys != tuple(sorted(keys)) or len(set(keys)) != len(keys):
            raise ValueError("release transitions must be unique and ordered")
        if len({item.rule_id for item in self.transitions}) != len(self.transitions):
            raise ValueError("release transition rule IDs must be unique")
        if any(
            item.release_id != self.release_id
            or item.transitioned_at != self.released_at
            or item.transitioned_by != self.released_by
            or item.decision_record_id != self.decision_record_id
            or item.approval_record_sha256 != self.approval_record_sha256
            for item in self.transitions
        ):
            raise ValueError("release transitions must match release binding")
        if not hmac.compare_digest(rule_pack_release_sha256(self), self.release_sha256):
            raise ValueError("rule pack release hash mismatch")
        return self


class ExecutableRulePack(PublicationReleaseModel):
    schema_version: Literal["afos.executable-rule-pack/v0"] = (
        "afos.executable-rule-pack/v0"
    )
    release_contract_version: Literal[RELEASE_CONTRACT_VERSION] = RELEASE_CONTRACT_VERSION
    release_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    release_sha256: str = Field(pattern=SHA256_PATTERN)
    draft_pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    executable_catalog_sha256: str = Field(pattern=SHA256_PATTERN)
    entries: tuple[ExecutableRuleEntry, ...] = Field(min_length=1, max_length=MAX_RULES)
    executable_rule_pack_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("measure_version")
    @classmethod
    def validate_measure_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("measure version cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_pack(self) -> ExecutableRulePack:
        from afos_api.rule_packs.release_hashes import (
            executable_rule_catalog_sha256,
            executable_rule_pack_sha256,
        )

        keys = tuple((item.rule_id, item.rule_version) for item in self.entries)
        if keys != tuple(sorted(keys)) or len(set(keys)) != len(keys):
            raise ValueError("executable rules must be unique and ordered")
        if len({item.rule_id for item in self.entries}) != len(self.entries):
            raise ValueError("executable rule IDs must be unique")
        if not hmac.compare_digest(
            executable_rule_catalog_sha256(self.entries), self.executable_catalog_sha256
        ):
            raise ValueError("executable catalog hash mismatch")
        if not hmac.compare_digest(
            executable_rule_pack_sha256(self), self.executable_rule_pack_sha256
        ):
            raise ValueError("executable rule pack hash mismatch")
        return self


class PublicationReleaseViolation(PublicationReleaseModel):
    reason_code: PublicationReleaseViolationCode
    message: str

    @model_validator(mode="after")
    def validate_violation(self) -> PublicationReleaseViolation:
        if self.message != VIOLATION_MESSAGES[self.reason_code]:
            raise ValueError("publication release violation message must be static")
        return self


def violation_sort_key(item: PublicationReleaseViolation) -> tuple[str]:
    return (item.reason_code.value,)


class PublicationReleaseBlockingFinding(PublicationReleaseModel):
    reason_code: PublicationReleaseBlockingReasonCode
    message: str

    @model_validator(mode="after")
    def validate_finding(self) -> PublicationReleaseBlockingFinding:
        if self.message != BLOCKING_MESSAGES[self.reason_code]:
            raise ValueError("publication release blocking message must be static")
        return self


def blocking_finding_sort_key(item: PublicationReleaseBlockingFinding) -> tuple[str]:
    return (item.reason_code.value,)


class PublicationReleaseOutcome(PublicationReleaseModel):
    schema_version: Literal["afos.publication-release-outcome/v0"] = (
        "afos.publication-release-outcome/v0"
    )
    status: PublicationReleaseOutcomeStatus
    rule_pack_release: RulePackRelease | None
    executable_rule_pack: ExecutableRulePack | None
    release_violations: tuple[PublicationReleaseViolation, ...] = Field(
        max_length=MAX_VIOLATIONS
    )
    blocking_findings: tuple[PublicationReleaseBlockingFinding, ...] = Field(
        max_length=MAX_BLOCKING_FINDINGS
    )

    @model_validator(mode="after")
    def validate_outcome(self) -> PublicationReleaseOutcome:
        if self.release_violations != tuple(
            sorted(set(self.release_violations), key=violation_sort_key)
        ):
            raise ValueError("release violations must be unique and ordered")
        if self.blocking_findings != tuple(
            sorted(set(self.blocking_findings), key=blocking_finding_sort_key)
        ):
            raise ValueError("blocking findings must be unique and ordered")
        if self.status is PublicationReleaseOutcomeStatus.RELEASED:
            if (
                self.rule_pack_release is None
                or self.executable_rule_pack is None
                or self.release_violations
                or self.blocking_findings
            ):
                raise ValueError("released outcome requires both artifacts and no findings")
            release = self.rule_pack_release
            pack = self.executable_rule_pack
            if (
                pack.release_id,
                pack.release_sha256,
                pack.draft_pack_semantic_sha256,
                pack.pack_id,
                pack.pack_version,
                pack.measure_id,
                pack.measure_version,
                pack.executable_catalog_sha256,
            ) != (
                release.release_id,
                release.release_sha256,
                release.draft_pack_semantic_sha256,
                release.pack_id,
                release.pack_version,
                release.measure_id,
                release.measure_version,
                release.executable_catalog_sha256,
            ):
                raise ValueError("release and executable pack binding mismatch")
            transition_keys = tuple(
                (item.rule_id, item.rule_version) for item in release.transitions
            )
            entry_keys = tuple((item.rule_id, item.rule_version) for item in pack.entries)
            if transition_keys != entry_keys:
                raise ValueError("release transitions must cover executable rules")
        elif self.status is PublicationReleaseOutcomeStatus.NOT_RELEASED:
            if (
                self.rule_pack_release is not None
                or self.executable_rule_pack is not None
                or not self.release_violations
                or self.blocking_findings
            ):
                raise ValueError("not released outcome requires only release violations")
        elif (
            self.rule_pack_release is not None
            or self.executable_rule_pack is not None
            or self.release_violations
            or not self.blocking_findings
        ):
            raise ValueError("blocked outcome requires only blocking findings")
        return self
