from __future__ import annotations

import hmac
from datetime import date, datetime
from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from afos_api.rule_packs.release_models import (
    IDENTIFIER_PATTERN,
    SEMVER_PATTERN,
    SHA256_PATTERN,
    ExecutableRulePack,
    RulePackRelease,
)
from afos_api.rules.models import EvaluationContext

MAX_REGISTRY_ENTRIES = 1000
MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES = 100
MAX_RESOLUTION_FINDINGS = 10


class ReleaseRegistryModel(BaseModel):
    __test__: ClassVar[bool] = False
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )


class ReleaseRegistryEnum(StrEnum):
    __test__ = False


class RulePackReleaseActivationStatus(ReleaseRegistryEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"


class RulePackReleaseResolutionStatus(ReleaseRegistryEnum):
    RESOLVED = "RESOLVED"
    NOT_FOUND = "NOT_FOUND"
    BLOCKED = "BLOCKED"


class RulePackReleaseNotFoundReasonCode(ReleaseRegistryEnum):
    NO_APPLICABLE_ACTIVE_RELEASE = "NO_APPLICABLE_ACTIVE_RELEASE"


NOT_FOUND_MESSAGES = {
    RulePackReleaseNotFoundReasonCode.NO_APPLICABLE_ACTIVE_RELEASE: (
        "no applicable active rule pack release was found"
    )
}


class RulePackReleaseResolutionBlockingReasonCode(ReleaseRegistryEnum):
    INPUT_REGISTRY_INCOHERENT = "INPUT_REGISTRY_INCOHERENT"
    INPUT_REQUEST_INCOHERENT = "INPUT_REQUEST_INCOHERENT"
    REGISTRY_ENTRY_LIMIT_EXCEEDED = "REGISTRY_ENTRY_LIMIT_EXCEEDED"
    REGISTRY_RULE_LIMIT_EXCEEDED = "REGISTRY_RULE_LIMIT_EXCEEDED"
    ACTIVE_RELEASE_INTERVAL_OVERLAP = "ACTIVE_RELEASE_INTERVAL_OVERLAP"
    AMBIGUOUS_ACTIVE_RELEASE = "AMBIGUOUS_ACTIVE_RELEASE"
    RESOLUTION_BUILD_FAILED = "RESOLUTION_BUILD_FAILED"


BLOCKING_MESSAGES = {
    RulePackReleaseResolutionBlockingReasonCode.INPUT_REGISTRY_INCOHERENT: (
        "rule pack release registry input is not coherent"
    ),
    RulePackReleaseResolutionBlockingReasonCode.INPUT_REQUEST_INCOHERENT: (
        "rule pack release resolution request is not coherent"
    ),
    RulePackReleaseResolutionBlockingReasonCode.REGISTRY_ENTRY_LIMIT_EXCEEDED: (
        "rule pack release registry exceeds the entry limit"
    ),
    RulePackReleaseResolutionBlockingReasonCode.REGISTRY_RULE_LIMIT_EXCEEDED: (
        "rule pack release registry exceeds the executable rule limit"
    ),
    RulePackReleaseResolutionBlockingReasonCode.ACTIVE_RELEASE_INTERVAL_OVERLAP: (
        "active release intervals overlap within the registry"
    ),
    RulePackReleaseResolutionBlockingReasonCode.AMBIGUOUS_ACTIVE_RELEASE: (
        "more than one active rule pack release is applicable"
    ),
    RulePackReleaseResolutionBlockingReasonCode.RESOLUTION_BUILD_FAILED: (
        "rule pack release resolution could not be constructed"
    ),
}


class RulePackReleaseRegistryEntryV0(ReleaseRegistryModel):
    schema_version: Literal["afos.rule-pack-release-registry-entry/v0"] = (
        "afos.rule-pack-release-registry-entry/v0"
    )
    registry_entry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    release_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    draft_pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    release_sha256: str = Field(pattern=SHA256_PATTERN)
    executable_rule_pack_sha256: str = Field(pattern=SHA256_PATTERN)
    activation_status: RulePackReleaseActivationStatus
    active_from: date
    active_to: date
    rule_pack_release: RulePackRelease
    executable_rule_pack: ExecutableRulePack
    registry_entry_sha256: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_entry(self) -> RulePackReleaseRegistryEntryV0:
        from afos_api.rule_packs.release_registry_hashes import (
            rule_pack_release_registry_entry_sha256,
        )

        if not self.measure_version.strip():
            raise ValueError("measure version cannot be blank")
        if self.active_to < self.active_from:
            raise ValueError("active_to cannot precede active_from")
        release = self.rule_pack_release
        pack = self.executable_rule_pack
        if type(release) is not RulePackRelease or type(pack) is not ExecutableRulePack:
            raise ValueError("release artifacts must have their exact contract types")
        validated_release = RulePackRelease.model_validate_json(
            RulePackRelease.model_dump_json(release)
        )
        validated_pack = ExecutableRulePack.model_validate_json(
            ExecutableRulePack.model_dump_json(pack)
        )
        if validated_release != release or validated_pack != pack:
            raise ValueError("release artifacts are not coherent")
        released_on = datetime.strptime(
            release.released_at, "%Y-%m-%dT%H:%M:%SZ"
        ).date()
        if self.active_from < released_on:
            raise ValueError("active_from cannot precede the UTC release date")
        if (
            self.measure_id,
            self.measure_version,
            self.pack_id,
            self.pack_version,
            self.release_id,
            self.draft_pack_semantic_sha256,
            self.release_sha256,
            self.executable_rule_pack_sha256,
        ) != (
            pack.measure_id,
            pack.measure_version,
            pack.pack_id,
            pack.pack_version,
            pack.release_id,
            pack.draft_pack_semantic_sha256,
            pack.release_sha256,
            pack.executable_rule_pack_sha256,
        ):
            raise ValueError("registry entry metadata does not match executable pack")
        if (
            release.release_id,
            release.release_sha256,
            release.draft_pack_semantic_sha256,
            release.pack_id,
            release.pack_version,
            release.measure_id,
            release.measure_version,
            release.executable_catalog_sha256,
        ) != (
            pack.release_id,
            pack.release_sha256,
            pack.draft_pack_semantic_sha256,
            pack.pack_id,
            pack.pack_version,
            pack.measure_id,
            pack.measure_version,
            pack.executable_catalog_sha256,
        ):
            raise ValueError("release and executable pack binding mismatch")
        transition_keys = tuple(
            (item.rule_id, item.rule_version) for item in release.transitions
        )
        entry_keys = tuple((item.rule_id, item.rule_version) for item in pack.entries)
        if transition_keys != entry_keys:
            raise ValueError("release transitions must cover executable rules")
        if not hmac.compare_digest(
            rule_pack_release_registry_entry_sha256(self), self.registry_entry_sha256
        ):
            raise ValueError("registry entry hash mismatch")
        return self


def registry_entry_sort_key(
    entry: RulePackReleaseRegistryEntryV0,
) -> tuple[str, str, date, date, str]:
    return (
        entry.measure_id,
        entry.measure_version,
        entry.active_from,
        entry.active_to,
        entry.registry_entry_id,
    )


class RulePackReleaseRegistryV0(ReleaseRegistryModel):
    schema_version: Literal["afos.rule-pack-release-registry/v0"] = (
        "afos.rule-pack-release-registry/v0"
    )
    registry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    entries: tuple[RulePackReleaseRegistryEntryV0, ...] = Field(
        max_length=MAX_REGISTRY_ENTRIES
    )
    registry_sha256: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_registry(self) -> RulePackReleaseRegistryV0:
        from afos_api.rule_packs.release_registry_hashes import (
            rule_pack_release_registry_sha256,
        )

        if type(self.entries) is not tuple or any(
            type(entry) is not RulePackReleaseRegistryEntryV0 for entry in self.entries
        ):
            raise ValueError("registry entries must use exact built-in contract types")
        if self.entries != tuple(sorted(self.entries, key=registry_entry_sort_key)):
            raise ValueError("registry entries must be canonically ordered")
        if len({entry.registry_entry_id for entry in self.entries}) != len(self.entries):
            raise ValueError("registry entry IDs must be unique")
        release_bindings: dict[str, tuple[str, ...]] = {}
        release_digest_bindings: dict[str, tuple[str, ...]] = {}
        pack_bindings: dict[str, tuple[str, ...]] = {}
        pack_digest_bindings: dict[str, tuple[str, ...]] = {}
        for entry in self.entries:
            binding = (
                entry.measure_id,
                entry.measure_version,
                entry.pack_id,
                entry.pack_version,
                entry.draft_pack_semantic_sha256,
                entry.release_sha256,
                entry.executable_rule_pack_sha256,
            )
            previous_release = release_bindings.setdefault(entry.release_id, binding)
            if previous_release != binding:
                raise ValueError("release ID has incompatible registry bindings")
            previous_release_digest = release_digest_bindings.setdefault(
                entry.release_sha256, binding
            )
            if previous_release_digest != binding:
                raise ValueError("release digest has incompatible registry bindings")
            pack_key = f"{entry.pack_id}\0{entry.pack_version}"
            previous_pack = pack_bindings.setdefault(pack_key, binding)
            if previous_pack != binding:
                raise ValueError("pack identity has incompatible registry bindings")
            previous_pack_digest = pack_digest_bindings.setdefault(
                entry.executable_rule_pack_sha256, binding
            )
            if previous_pack_digest != binding:
                raise ValueError("pack digest has incompatible registry bindings")
        if not hmac.compare_digest(
            rule_pack_release_registry_sha256(self), self.registry_sha256
        ):
            raise ValueError("registry hash mismatch")
        return self


class RulePackReleaseResolutionRequestV0(ReleaseRegistryModel):
    schema_version: Literal["afos.rule-pack-release-resolution-request/v0"] = (
        "afos.rule-pack-release-resolution-request/v0"
    )
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    evaluation_context: EvaluationContext

    @model_validator(mode="after")
    def validate_request(self) -> RulePackReleaseResolutionRequestV0:
        if not self.measure_version.strip():
            raise ValueError("measure version cannot be blank")
        if type(self.evaluation_context) is not EvaluationContext:
            raise ValueError("evaluation context must have its exact contract type")
        return self


class RulePackReleaseResolutionRecordV0(ReleaseRegistryModel):
    schema_version: Literal["afos.rule-pack-release-resolution-record/v0"] = (
        "afos.rule-pack-release-resolution-record/v0"
    )
    registry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    registry_sha256: str = Field(pattern=SHA256_PATTERN)
    registry_entry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    registry_entry_sha256: str = Field(pattern=SHA256_PATTERN)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    evaluation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    as_of: date
    release_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    release_sha256: str = Field(pattern=SHA256_PATTERN)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    draft_pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    executable_rule_pack_sha256: str = Field(pattern=SHA256_PATTERN)
    resolution_sha256: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_record(self) -> RulePackReleaseResolutionRecordV0:
        from afos_api.rule_packs.release_registry_hashes import (
            rule_pack_release_resolution_sha256,
        )

        if not self.measure_version.strip():
            raise ValueError("measure version cannot be blank")
        if not hmac.compare_digest(
            rule_pack_release_resolution_sha256(self), self.resolution_sha256
        ):
            raise ValueError("resolution record hash mismatch")
        return self


class RulePackReleaseNotFoundRecordV0(ReleaseRegistryModel):
    schema_version: Literal["afos.rule-pack-release-not-found-record/v0"] = (
        "afos.rule-pack-release-not-found-record/v0"
    )
    registry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    registry_sha256: str = Field(pattern=SHA256_PATTERN)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    evaluation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    as_of: date
    reason_code: RulePackReleaseNotFoundReasonCode
    message: str = Field(min_length=1, max_length=200)
    not_found_sha256: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_record(self) -> RulePackReleaseNotFoundRecordV0:
        from afos_api.rule_packs.release_registry_hashes import (
            rule_pack_release_not_found_sha256,
        )

        if not self.measure_version.strip():
            raise ValueError("measure version cannot be blank")
        if self.message != NOT_FOUND_MESSAGES[self.reason_code]:
            raise ValueError("not-found message must be static")
        if not hmac.compare_digest(
            rule_pack_release_not_found_sha256(self), self.not_found_sha256
        ):
            raise ValueError("not-found record hash mismatch")
        return self


class RulePackReleaseResolutionBlockingFinding(ReleaseRegistryModel):
    reason_code: RulePackReleaseResolutionBlockingReasonCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_finding(self) -> RulePackReleaseResolutionBlockingFinding:
        if self.message != BLOCKING_MESSAGES[self.reason_code]:
            raise ValueError("blocking finding message must be static")
        return self


class RulePackReleaseResolutionOutcome(ReleaseRegistryModel):
    schema_version: Literal["afos.rule-pack-release-resolution-outcome/v0"] = (
        "afos.rule-pack-release-resolution-outcome/v0"
    )
    status: RulePackReleaseResolutionStatus
    executable_rule_pack: ExecutableRulePack | None
    resolution_record: RulePackReleaseResolutionRecordV0 | None
    not_found_record: RulePackReleaseNotFoundRecordV0 | None
    blocking_findings: tuple[RulePackReleaseResolutionBlockingFinding, ...] = Field(
        max_length=MAX_RESOLUTION_FINDINGS
    )

    @model_validator(mode="after")
    def validate_state_machine(self) -> RulePackReleaseResolutionOutcome:
        ordered = tuple(
            sorted(set(self.blocking_findings), key=lambda item: item.reason_code.value)
        )
        if type(self.blocking_findings) is not tuple or self.blocking_findings != ordered:
            raise ValueError("blocking findings must be a built-in unique ordered tuple")
        if self.status is RulePackReleaseResolutionStatus.RESOLVED:
            if (
                self.executable_rule_pack is None
                or self.resolution_record is None
                or self.not_found_record is not None
                or self.blocking_findings
            ):
                raise ValueError("resolved outcome requires complete artifacts only")
            pack = self.executable_rule_pack
            record = self.resolution_record
            if (
                type(pack) is not ExecutableRulePack
                or type(record) is not RulePackReleaseResolutionRecordV0
            ):
                raise ValueError("resolved artifacts must have exact contract types")
            if (
                record.measure_id,
                record.measure_version,
                record.release_id,
                record.release_sha256,
                record.pack_id,
                record.pack_version,
                record.draft_pack_semantic_sha256,
                record.executable_rule_pack_sha256,
            ) != (
                pack.measure_id,
                pack.measure_version,
                pack.release_id,
                pack.release_sha256,
                pack.pack_id,
                pack.pack_version,
                pack.draft_pack_semantic_sha256,
                pack.executable_rule_pack_sha256,
            ):
                raise ValueError("resolution record does not match executable pack")
        elif self.status is RulePackReleaseResolutionStatus.NOT_FOUND:
            if (
                self.executable_rule_pack is not None
                or self.resolution_record is not None
                or self.not_found_record is None
                or self.blocking_findings
            ):
                raise ValueError("not-found outcome requires only its audit record")
            if type(self.not_found_record) is not RulePackReleaseNotFoundRecordV0:
                raise ValueError("not-found record must have its exact contract type")
        elif (
            self.executable_rule_pack is not None
            or self.resolution_record is not None
            or self.not_found_record is not None
            or not self.blocking_findings
        ):
            raise ValueError("blocked outcome requires findings and no artifacts")
        return self
