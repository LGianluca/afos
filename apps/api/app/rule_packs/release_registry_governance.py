from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, field_serializer, field_validator, model_validator

from app.models.approval_governance import (
    ApprovalRecordV1,
    ApprovalRecordV1Status,
    AssuranceLevel,
    AutomatedReviewEvidenceV0,
    GovernanceModel,
    GovernanceProfile,
    HumanApprovalAttestationV0,
    assurance_satisfies,
)
from app.models.release import (
    IDENTIFIER_PATTERN,
    MAX_RULES,
    SEMVER_PATTERN,
    SHA256_PATTERN,
    ExecutableRuleEntry,
)
from app.models.release_governance import (
    ExecutableRulePackV1,
    RuleLifecycleTransitionV1,
    RulePackReleaseV1,
)
from app.models.release_registry import RulePackReleaseActivationStatus
from app.models.rule_pack_test import validate_utc_timestamp
from app.models.rules import EvaluationContext
from app.rule_packs.canonical import canonicalize_semantic_projection

MAX_REGISTRY_ENTRIES_V1 = 1000
MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES_V1 = 100_000


def _digest(kind: str, schema: str, payload: object) -> str:
    return hashlib.sha256(
        canonicalize_semantic_projection(
            {
                "hash_contract": "afos.sha256/v0",
                "artifact_type": kind,
                "schema_version": schema,
                "payload": _plain(payload),
            }
        )
    ).hexdigest()


def _plain(value: object) -> object:
    if isinstance(value, BaseModel):
        return _plain(value.model_dump(mode="python"))
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return tuple(_plain(item) for item in value)
    return value


def registry_entry_v1_record_sha256(**values: object) -> str:
    return _digest("rule-pack-release-registry-entry", str(values["schema_version"]), values)


def registry_v1_record_sha256(**values: object) -> str:
    return _digest("rule-pack-release-registry", str(values["schema_version"]), values)


def registry_entry_v2_record_sha256(**values: object) -> str:
    return _digest(
        "rule-pack-release-registry-entry-v2",
        str(values["schema_version"]),
        registry_entry_v2_projection(**values),
    )


def registry_v2_record_sha256(**values: object) -> str:
    return _digest(
        "rule-pack-release-registry-v2",
        str(values["schema_version"]),
        registry_v2_projection(**values),
    )


def _canonical_utc_z(value: datetime) -> str:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() != timedelta(0)
        or value.microsecond != 0
    ):
        raise ValueError("v2 registry datetime must be UTC-aware with integer seconds")
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_registry_v2_utc_timestamp(value: str) -> datetime:
    """Parse one already-canonical v2 boundary timestamp into an aware UTC datetime."""
    canonical = validate_utc_timestamp(value)
    return datetime.strptime(canonical, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def registry_entry_v2_projection(**values: object) -> dict[str, object]:
    """Project internal v2 datetimes to the authoritative canonical-Z hash shape."""
    projected = {name: _plain(value) for name, value in values.items()}
    for name in ("registered_at", "activated_at", "active_from", "active_to"):
        value = values[name]
        projected[name] = None if value is None else _canonical_utc_z(value)
    return projected


def registry_v2_projection(**values: object) -> dict[str, object]:
    """Project a v2 snapshot without relying on Pydantic datetime serialization."""
    entries = values["entries"]
    if not isinstance(entries, tuple):
        raise TypeError("entries must be a tuple")

    def entry_values(entry: object) -> dict[str, object]:
        if isinstance(entry, RulePackReleaseRegistryEntryV2):
            return entry.model_dump(mode="python")
        if isinstance(entry, dict) and all(isinstance(name, str) for name in entry):
            return entry
        raise TypeError("entries must contain v2 registry entries or their Python dumps")

    return {
        "schema_version": values["schema_version"],
        "registry_id": values["registry_id"],
        "entries": tuple(registry_entry_v2_projection(**entry_values(entry)) for entry in entries),
    }


def resolution_v1_record_sha256(**values: object) -> str:
    return _digest("rule-pack-release-resolution", str(values["schema_version"]), values)


def not_found_v1_record_sha256(**values: object) -> str:
    return _digest("rule-pack-release-not-found", str(values["schema_version"]), values)


class ResolutionStatusV1(StrEnum):
    RESOLVED = "RESOLVED"
    NOT_FOUND = "NOT_FOUND"
    BLOCKED = "BLOCKED"


class NotFoundReasonV1(StrEnum):
    NO_APPLICABLE_ACTIVE_RELEASE = "NO_APPLICABLE_ACTIVE_RELEASE"
    NO_COMPATIBLE_ASSURANCE = "NO_COMPATIBLE_ASSURANCE"


class RegistryBlockingReasonV1(StrEnum):
    INPUT_REGISTRY_INCOHERENT = "INPUT_REGISTRY_INCOHERENT"
    INPUT_REQUEST_INCOHERENT = "INPUT_REQUEST_INCOHERENT"
    ACTIVE_RELEASE_INTERVAL_OVERLAP = "ACTIVE_RELEASE_INTERVAL_OVERLAP"
    RESOLUTION_BUILD_FAILED = "RESOLUTION_BUILD_FAILED"


class RulePackReleaseRegistryEntryV1(GovernanceModel):
    schema_version: Literal["afos.rule-pack-release-registry-entry/v1"] = (
        "afos.rule-pack-release-registry-entry/v1"
    )
    registry_entry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    release_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    release_sha256: str = Field(pattern=SHA256_PATTERN)
    draft_pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    executable_rule_pack_sha256: str = Field(pattern=SHA256_PATTERN)
    approval_record_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    approval_record_sha256: str = Field(pattern=SHA256_PATTERN)
    governance_profile: GovernanceProfile
    assurance_level: AssuranceLevel
    approval_status: ApprovalRecordV1Status
    activation_status: RulePackReleaseActivationStatus
    active_from: date
    active_to: date
    approval_record: ApprovalRecordV1
    rule_pack_release: RulePackReleaseV1
    executable_rule_pack: ExecutableRulePackV1
    registry_entry_sha256: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_entry(self) -> RulePackReleaseRegistryEntryV1:
        if (
            type(self.approval_record) is not ApprovalRecordV1
            or type(self.rule_pack_release) is not RulePackReleaseV1
            or type(self.executable_rule_pack) is not ExecutableRulePackV1
        ):
            raise ValueError("v1 registry requires exact v1 release artifacts")
        approval, release, pack = (
            self.approval_record,
            self.rule_pack_release,
            self.executable_rule_pack,
        )
        if (
            self.active_to < self.active_from
            or self.active_from
            < datetime.strptime(release.released_at, "%Y-%m-%dT%H:%M:%SZ").date()
        ):
            raise ValueError("v1 activation interval is invalid")
        binding = (
            self.measure_id,
            self.measure_version,
            self.pack_id,
            self.pack_version,
            self.release_id,
            self.draft_pack_semantic_sha256,
            self.approval_record_id,
            self.governance_profile,
            self.assurance_level,
            self.approval_status,
        )
        expected = (
            pack.measure_id,
            pack.measure_version,
            pack.pack_id,
            pack.pack_version,
            pack.release_id,
            pack.draft_pack_semantic_sha256,
            release.approval_record_id,
            pack.governance_profile,
            pack.assurance_level,
            pack.approval_status,
        )
        if binding != expected or (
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
            raise ValueError("v1 registry entry binding mismatch")
        approval_binding = (
            approval.approval_record_id,
            approval.governance_profile,
            approval.assurance_level,
            approval.status,
            approval.candidate_id,
            approval.candidate_sha256,
            approval.test_run_id,
            approval.test_report_sha256,
            approval.policy_id,
            approval.policy_version,
            approval.policy_sha256,
            approval.policy_evaluation_id,
            approval.policy_evaluation_sha256,
        )
        release_approval_binding = (
            release.approval_record_id,
            release.governance_profile,
            release.assurance_level,
            release.approval_status,
            release.candidate_id,
            release.candidate_sha256,
            release.test_run_id,
            release.test_report_sha256,
            release.policy_id,
            release.policy_version,
            release.policy_sha256,
            release.policy_evaluation_id,
            release.policy_evaluation_sha256,
        )
        if approval_binding != release_approval_binding:
            raise ValueError("v1 registry approval binding mismatch")
        if not all(
            (
                hmac.compare_digest(self.release_sha256, pack.release_sha256),
                hmac.compare_digest(
                    self.draft_pack_semantic_sha256,
                    release.draft_pack_semantic_sha256,
                ),
                hmac.compare_digest(
                    self.approval_record_sha256,
                    approval.approval_record_sha256,
                ),
                hmac.compare_digest(
                    self.approval_record_sha256,
                    release.approval_record_sha256,
                ),
                hmac.compare_digest(
                    self.executable_rule_pack_sha256,
                    pack.executable_rule_pack_sha256,
                ),
                hmac.compare_digest(release.release_sha256, pack.release_sha256),
            )
        ):
            raise ValueError("v1 registry entry hash binding mismatch")
        values = self.model_dump(mode="python", exclude={"registry_entry_sha256"})
        if not hmac.compare_digest(
            registry_entry_v1_record_sha256(**values), self.registry_entry_sha256
        ):
            raise ValueError("v1 registry entry hash mismatch")
        return self


def entry_sort_key(item: RulePackReleaseRegistryEntryV1):
    return (
        item.measure_id,
        item.measure_version,
        item.active_from,
        item.active_to,
        item.registry_entry_id,
    )


class RulePackReleaseRegistryV1(GovernanceModel):
    schema_version: Literal["afos.rule-pack-release-registry/v1"] = (
        "afos.rule-pack-release-registry/v1"
    )
    registry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    entries: tuple[RulePackReleaseRegistryEntryV1, ...] = Field(max_length=MAX_REGISTRY_ENTRIES_V1)
    registry_sha256: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_registry(self) -> RulePackReleaseRegistryV1:
        if type(self.entries) is not tuple or any(
            type(x) is not RulePackReleaseRegistryEntryV1 for x in self.entries
        ):
            raise ValueError("v1 registry requires exact v1 entries")
        if self.entries != tuple(sorted(self.entries, key=entry_sort_key)) or len(
            {x.registry_entry_id for x in self.entries}
        ) != len(self.entries):
            raise ValueError("v1 registry entries must be unique and ordered")
        release_bindings: dict[str, tuple[object, ...]] = {}
        release_digest_bindings: dict[str, tuple[object, ...]] = {}
        pack_bindings: dict[str, tuple[object, ...]] = {}
        pack_digest_bindings: dict[str, tuple[object, ...]] = {}
        approval_bindings: dict[str, tuple[object, ...]] = {}
        approval_digest_bindings: dict[str, tuple[object, ...]] = {}
        for entry in self.entries:
            binding = (
                entry.measure_id,
                entry.measure_version,
                entry.pack_id,
                entry.pack_version,
                entry.draft_pack_semantic_sha256,
                entry.release_sha256,
                entry.executable_rule_pack_sha256,
                entry.approval_record_id,
                entry.approval_record_sha256,
                entry.governance_profile,
                entry.assurance_level,
                entry.approval_status,
            )
            checks = (
                (release_bindings, entry.release_id),
                (release_digest_bindings, entry.release_sha256),
                (pack_bindings, f"{entry.pack_id}\0{entry.pack_version}"),
                (pack_digest_bindings, entry.executable_rule_pack_sha256),
                (approval_bindings, entry.approval_record_id),
                (approval_digest_bindings, entry.approval_record_sha256),
            )
            if any(table.setdefault(key, binding) != binding for table, key in checks):
                raise ValueError("v1 registry artifact has incompatible bindings")
        values = self.model_dump(mode="python", exclude={"registry_sha256"})
        if not hmac.compare_digest(registry_v1_record_sha256(**values), self.registry_sha256):
            raise ValueError("v1 registry hash mismatch")
        return self


class RulePackReleaseRegistryEntryV2(GovernanceModel):
    schema_version: Literal["afos.rule-pack-release-registry-entry/v2"] = (
        "afos.rule-pack-release-registry-entry/v2"
    )
    registry_entry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    release_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    release_sha256: str = Field(pattern=SHA256_PATTERN)
    draft_pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    executable_rule_pack_sha256: str = Field(pattern=SHA256_PATTERN)
    approval_record_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    approval_record_sha256: str = Field(pattern=SHA256_PATTERN)
    governance_profile: GovernanceProfile
    assurance_level: AssuranceLevel
    approval_status: ApprovalRecordV1Status
    registered_at: datetime
    activation_status: RulePackReleaseActivationStatus
    activated_at: datetime | None
    active_from: datetime | None
    active_to: datetime | None
    approval_record: ApprovalRecordV1
    rule_pack_release: RulePackReleaseV1
    executable_rule_pack: ExecutableRulePackV1
    registry_entry_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("registered_at", "activated_at", "active_from", "active_to")
    @classmethod
    def validate_internal_datetime(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            _canonical_utc_z(value)
        return value

    @field_serializer("registered_at", "activated_at", "active_from", "active_to", when_used="json")
    def serialize_internal_datetime(self, value: datetime | None) -> str | None:
        return None if value is None else _canonical_utc_z(value)

    @model_validator(mode="after")
    def validate_entry(self) -> RulePackReleaseRegistryEntryV2:
        if (
            type(self.approval_record) is not ApprovalRecordV1
            or type(self.rule_pack_release) is not RulePackReleaseV1
            or type(self.executable_rule_pack) is not ExecutableRulePackV1
        ):
            raise ValueError("v2 registry requires exact v1 release artifacts")
        approval, release, pack = (
            self.approval_record,
            self.rule_pack_release,
            self.executable_rule_pack,
        )
        released_at = parse_registry_v2_utc_timestamp(release.released_at)
        if self.registered_at < released_at:
            raise ValueError("v2 registration timestamp precedes release")
        activation = (self.activated_at, self.active_from, self.active_to)
        if self.activation_status is RulePackReleaseActivationStatus.INACTIVE:
            if activation != (None, None, None):
                raise ValueError("inactive v2 registry entry has activation metadata")
        elif (
            self.activated_at is None
            or self.active_from is None
            or self.activated_at < self.registered_at
            or self.activated_at > self.active_from  # type: ignore[operator]
            or (self.active_to is not None and self.active_to <= self.active_from)
        ):
            raise ValueError("active v2 registry entry has invalid activation metadata")
        binding = (
            self.measure_id,
            self.measure_version,
            self.pack_id,
            self.pack_version,
            self.release_id,
            self.draft_pack_semantic_sha256,
            self.approval_record_id,
            self.governance_profile,
            self.assurance_level,
            self.approval_status,
        )
        expected = (
            pack.measure_id,
            pack.measure_version,
            pack.pack_id,
            pack.pack_version,
            pack.release_id,
            pack.draft_pack_semantic_sha256,
            release.approval_record_id,
            pack.governance_profile,
            pack.assurance_level,
            pack.approval_status,
        )
        if binding != expected or (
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
            raise ValueError("v2 registry entry binding mismatch")
        approval_binding = (
            approval.approval_record_id,
            approval.governance_profile,
            approval.assurance_level,
            approval.status,
            approval.candidate_id,
            approval.candidate_sha256,
            approval.test_run_id,
            approval.test_report_sha256,
            approval.policy_id,
            approval.policy_version,
            approval.policy_sha256,
            approval.policy_evaluation_id,
            approval.policy_evaluation_sha256,
        )
        release_approval_binding = (
            release.approval_record_id,
            release.governance_profile,
            release.assurance_level,
            release.approval_status,
            release.candidate_id,
            release.candidate_sha256,
            release.test_run_id,
            release.test_report_sha256,
            release.policy_id,
            release.policy_version,
            release.policy_sha256,
            release.policy_evaluation_id,
            release.policy_evaluation_sha256,
        )
        if approval_binding != release_approval_binding:
            raise ValueError("v2 registry approval binding mismatch")
        if not all(
            (
                hmac.compare_digest(self.release_sha256, pack.release_sha256),
                hmac.compare_digest(
                    self.draft_pack_semantic_sha256,
                    release.draft_pack_semantic_sha256,
                ),
                hmac.compare_digest(
                    self.approval_record_sha256,
                    approval.approval_record_sha256,
                ),
                hmac.compare_digest(
                    self.approval_record_sha256,
                    release.approval_record_sha256,
                ),
                hmac.compare_digest(
                    self.executable_rule_pack_sha256,
                    pack.executable_rule_pack_sha256,
                ),
                hmac.compare_digest(release.release_sha256, pack.release_sha256),
            )
        ):
            raise ValueError("v2 registry entry hash binding mismatch")
        values = self.model_dump(mode="python", exclude={"registry_entry_sha256"})
        if not hmac.compare_digest(
            registry_entry_v2_record_sha256(**values), self.registry_entry_sha256
        ):
            raise ValueError("v2 registry entry hash mismatch")
        return self


def entry_v2_sort_key(item: RulePackReleaseRegistryEntryV2):
    return (
        item.measure_id,
        item.measure_version,
        item.registered_at,
        item.registry_entry_id,
    )


class RulePackReleaseRegistryV2(GovernanceModel):
    schema_version: Literal["afos.rule-pack-release-registry/v2"] = (
        "afos.rule-pack-release-registry/v2"
    )
    registry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    entries: tuple[RulePackReleaseRegistryEntryV2, ...] = Field(max_length=MAX_REGISTRY_ENTRIES_V1)
    registry_sha256: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_registry(self) -> RulePackReleaseRegistryV2:
        if type(self.entries) is not tuple or any(
            type(item) is not RulePackReleaseRegistryEntryV2 for item in self.entries
        ):
            raise ValueError("v2 registry requires exact v2 entries")
        if self.entries != tuple(sorted(self.entries, key=entry_v2_sort_key)):
            raise ValueError("v2 registry entries must be ordered")
        if len({item.registry_entry_id for item in self.entries}) != len(self.entries) or len(
            {item.release_id for item in self.entries}
        ) != len(self.entries):
            raise ValueError("v2 registry entry and release identifiers must be unique")
        active_entries = tuple(
            item
            for item in self.entries
            if item.activation_status is RulePackReleaseActivationStatus.ACTIVE
        )
        if any(
            left.measure_id == right.measure_id
            and left.measure_version == right.measure_version
            and (left.active_to is None or right.active_from < left.active_to)
            and (right.active_to is None or left.active_from < right.active_to)
            for index, left in enumerate(active_entries)
            for right in active_entries[index + 1 :]
        ):
            raise ValueError("v2 active release intervals overlap")
        release_bindings: dict[str, tuple[object, ...]] = {}
        release_digest_bindings: dict[str, tuple[object, ...]] = {}
        pack_bindings: dict[str, tuple[object, ...]] = {}
        pack_digest_bindings: dict[str, tuple[object, ...]] = {}
        approval_bindings: dict[str, tuple[object, ...]] = {}
        approval_digest_bindings: dict[str, tuple[object, ...]] = {}
        for entry in self.entries:
            binding = (
                entry.measure_id,
                entry.measure_version,
                entry.pack_id,
                entry.pack_version,
                entry.draft_pack_semantic_sha256,
                entry.release_sha256,
                entry.executable_rule_pack_sha256,
                entry.approval_record_id,
                entry.approval_record_sha256,
                entry.governance_profile,
                entry.assurance_level,
                entry.approval_status,
            )
            checks = (
                (release_bindings, entry.release_id),
                (release_digest_bindings, entry.release_sha256),
                (pack_bindings, f"{entry.pack_id}\0{entry.pack_version}"),
                (pack_digest_bindings, entry.executable_rule_pack_sha256),
                (approval_bindings, entry.approval_record_id),
                (approval_digest_bindings, entry.approval_record_sha256),
            )
            if any(table.setdefault(key, binding) != binding for table, key in checks):
                raise ValueError("v2 registry artifact has incompatible bindings")
        values = self.model_dump(mode="python", exclude={"registry_sha256"})
        if not hmac.compare_digest(registry_v2_record_sha256(**values), self.registry_sha256):
            raise ValueError("v2 registry hash mismatch")
        return self


def build_governed_registry_genesis_v2(
    approval_record: ApprovalRecordV1,
    rule_pack_release: RulePackReleaseV1,
    executable_rule_pack: ExecutableRulePackV1,
    *,
    registry_entry_id: str,
    registry_id: str,
    registered_at: datetime,
) -> RulePackReleaseRegistryV2:
    """Build one immutable, inactive governed registry genesis snapshot."""
    entry_values = {
        "schema_version": "afos.rule-pack-release-registry-entry/v2",
        "registry_entry_id": registry_entry_id,
        "measure_id": executable_rule_pack.measure_id,
        "measure_version": executable_rule_pack.measure_version,
        "pack_id": executable_rule_pack.pack_id,
        "pack_version": executable_rule_pack.pack_version,
        "release_id": executable_rule_pack.release_id,
        "release_sha256": executable_rule_pack.release_sha256,
        "draft_pack_semantic_sha256": executable_rule_pack.draft_pack_semantic_sha256,
        "executable_rule_pack_sha256": executable_rule_pack.executable_rule_pack_sha256,
        "approval_record_id": approval_record.approval_record_id,
        "approval_record_sha256": approval_record.approval_record_sha256,
        "governance_profile": executable_rule_pack.governance_profile,
        "assurance_level": executable_rule_pack.assurance_level,
        "approval_status": executable_rule_pack.approval_status,
        "registered_at": registered_at,
        "activation_status": RulePackReleaseActivationStatus.INACTIVE,
        "activated_at": None,
        "active_from": None,
        "active_to": None,
        "approval_record": approval_record,
        "rule_pack_release": rule_pack_release,
        "executable_rule_pack": executable_rule_pack,
    }
    entry = RulePackReleaseRegistryEntryV2(
        **entry_values,
        registry_entry_sha256=registry_entry_v2_record_sha256(**entry_values),
    )
    registry_values = {
        "schema_version": "afos.rule-pack-release-registry/v2",
        "registry_id": registry_id,
        "entries": (entry,),
    }
    return RulePackReleaseRegistryV2(
        **registry_values,
        registry_sha256=registry_v2_record_sha256(**registry_values),
    )


class RulePackReleaseResolutionRequestV1(GovernanceModel):
    schema_version: Literal["afos.rule-pack-release-resolution-request/v1"] = (
        "afos.rule-pack-release-resolution-request/v1"
    )
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    minimum_assurance_level: AssuranceLevel
    evaluation_context: EvaluationContext


class RulePackReleaseResolutionRecordV1(GovernanceModel):
    schema_version: Literal["afos.rule-pack-release-resolution-record/v1"] = (
        "afos.rule-pack-release-resolution-record/v1"
    )
    registry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    registry_sha256: str = Field(pattern=SHA256_PATTERN)
    registry_entry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    registry_entry_sha256: str = Field(pattern=SHA256_PATTERN)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    evaluation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    as_of: date
    minimum_assurance_level: AssuranceLevel
    release_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    release_sha256: str = Field(pattern=SHA256_PATTERN)
    draft_pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    approval_record_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    approval_record_sha256: str = Field(pattern=SHA256_PATTERN)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    executable_rule_pack_sha256: str = Field(pattern=SHA256_PATTERN)
    governance_profile: GovernanceProfile
    assurance_level: AssuranceLevel
    approval_status: ApprovalRecordV1Status
    resolution_sha256: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_hash(self):
        values = self.model_dump(mode="python", exclude={"resolution_sha256"})
        if not assurance_satisfies(
            self.assurance_level, self.minimum_assurance_level
        ) or not hmac.compare_digest(resolution_v1_record_sha256(**values), self.resolution_sha256):
            raise ValueError("v1 resolution is incoherent")
        return self


class RulePackReleaseNotFoundRecordV1(GovernanceModel):
    schema_version: Literal["afos.rule-pack-release-not-found-record/v1"] = (
        "afos.rule-pack-release-not-found-record/v1"
    )
    registry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    registry_sha256: str = Field(pattern=SHA256_PATTERN)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    evaluation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    as_of: date
    minimum_assurance_level: AssuranceLevel
    reason_code: NotFoundReasonV1
    not_found_sha256: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_hash(self):
        values = self.model_dump(mode="python", exclude={"not_found_sha256"})
        if not hmac.compare_digest(not_found_v1_record_sha256(**values), self.not_found_sha256):
            raise ValueError("v1 not-found hash mismatch")
        return self


class RulePackReleaseResolutionOutcomeV1(GovernanceModel):
    schema_version: Literal["afos.rule-pack-release-resolution-outcome/v1"] = (
        "afos.rule-pack-release-resolution-outcome/v1"
    )
    status: ResolutionStatusV1
    executable_rule_pack: ExecutableRulePackV1 | None
    resolution_record: RulePackReleaseResolutionRecordV1 | None
    not_found_record: RulePackReleaseNotFoundRecordV1 | None
    blocking_reason: RegistryBlockingReasonV1 | None

    @model_validator(mode="after")
    def validate_state(self):
        present = (
            self.executable_rule_pack is not None,
            self.resolution_record is not None,
            self.not_found_record is not None,
            self.blocking_reason is not None,
        )
        expected = {
            ResolutionStatusV1.RESOLVED: (True, True, False, False),
            ResolutionStatusV1.NOT_FOUND: (False, False, True, False),
            ResolutionStatusV1.BLOCKED: (False, False, False, True),
        }[self.status]
        if present != expected:
            raise ValueError("v1 resolution outcome contains partial artifacts")
        if self.status is ResolutionStatusV1.RESOLVED:
            pack, record = self.executable_rule_pack, self.resolution_record
            if (
                type(pack) is not ExecutableRulePackV1
                or type(record) is not RulePackReleaseResolutionRecordV1
            ):
                raise ValueError("v1 resolution requires exact artifacts")
            if (
                pack.release_id,
                pack.release_sha256,
                pack.draft_pack_semantic_sha256,
                pack.pack_id,
                pack.pack_version,
                pack.executable_rule_pack_sha256,
                pack.governance_profile,
                pack.assurance_level,
                pack.approval_status,
            ) != (
                record.release_id,
                record.release_sha256,
                record.draft_pack_semantic_sha256,
                record.pack_id,
                record.pack_version,
                record.executable_rule_pack_sha256,
                record.governance_profile,
                record.assurance_level,
                record.approval_status,
            ):
                raise ValueError("v1 resolved pack binding mismatch")
        return self


def preflight_governed_registry(registry: RulePackReleaseRegistryV1) -> None:
    """Bound exact v1 graph shape before serialization, validation, or hashing."""
    if type(registry) is not RulePackReleaseRegistryV1:
        raise TypeError("unsupported governed registry")
    if type(registry.entries) is not tuple or len(registry.entries) > MAX_REGISTRY_ENTRIES_V1:
        raise TypeError("unsupported governed registry entries")
    total_rules = 0
    for entry in registry.entries:
        if type(entry) is not RulePackReleaseRegistryEntryV1:
            raise TypeError("unsupported governed registry entry")
        approval, release, pack = (
            entry.approval_record,
            entry.rule_pack_release,
            entry.executable_rule_pack,
        )
        if (
            type(approval) is not ApprovalRecordV1
            or type(release) is not RulePackReleaseV1
            or type(pack) is not ExecutableRulePackV1
        ):
            raise TypeError("unsupported governed registry artifacts")
        if (
            type(approval.human_attestations) is not tuple
            or type(approval.automated_review_evidence) is not tuple
            or any(
                type(item) is not HumanApprovalAttestationV0 for item in approval.human_attestations
            )
            or any(
                type(item) is not AutomatedReviewEvidenceV0
                for item in approval.automated_review_evidence
            )
            or type(release.transitions) is not tuple
            or type(pack.entries) is not tuple
            or len(release.transitions) != len(pack.entries)
            or len(pack.entries) > MAX_RULES
            or any(type(item) is not RuleLifecycleTransitionV1 for item in release.transitions)
            or any(type(item) is not ExecutableRuleEntry for item in pack.entries)
        ):
            raise TypeError("unsupported governed registry artifact collections")
        total_rules += len(pack.entries)
        if total_rules > MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES_V1:
            raise ValueError("governed registry rule limit exceeded")


def load_server_controlled_governed_registry(registry: object) -> RulePackReleaseRegistryV1:
    """Revalidate one already-supplied v1 snapshot after a bounded exact-type preflight."""
    try:
        preflight_governed_registry(registry)  # type: ignore[arg-type]
        return RulePackReleaseRegistryV1.model_validate_json(registry.model_dump_json())  # type: ignore[union-attr]
    except Exception:
        raise RuntimeError("server-controlled governed registry is unavailable") from None


def resolve_executable_rule_pack_v1(registry, request) -> RulePackReleaseResolutionOutcomeV1:
    try:
        registry = load_server_controlled_governed_registry(registry)
    except Exception:
        return _blocked(RegistryBlockingReasonV1.INPUT_REGISTRY_INCOHERENT)
    try:
        if (
            type(request) is not RulePackReleaseResolutionRequestV1
            or type(request.evaluation_context) is not EvaluationContext
        ):
            raise TypeError
        request = RulePackReleaseResolutionRequestV1.model_validate_json(request.model_dump_json())
    except Exception:
        return _blocked(RegistryBlockingReasonV1.INPUT_REQUEST_INCOHERENT)
    active_registry_entries = tuple(
        entry
        for entry in registry.entries
        if entry.activation_status is RulePackReleaseActivationStatus.ACTIVE
    )
    if any(
        left.measure_id == right.measure_id
        and left.measure_version == right.measure_version
        and left.active_from <= right.active_to
        and right.active_from <= left.active_to
        for index, left in enumerate(active_registry_entries)
        for right in active_registry_entries[index + 1 :]
    ):
        return _blocked(RegistryBlockingReasonV1.ACTIVE_RELEASE_INTERVAL_OVERLAP)
    active = tuple(
        x
        for x in registry.entries
        if x.activation_status is RulePackReleaseActivationStatus.ACTIVE
        and x.measure_id == request.measure_id
        and x.measure_version == request.measure_version
        and x.active_from <= request.evaluation_context.as_of <= x.active_to
    )
    compatible = tuple(
        x for x in active if assurance_satisfies(x.assurance_level, request.minimum_assurance_level)
    )
    if len(compatible) > 1:
        return _blocked(RegistryBlockingReasonV1.ACTIVE_RELEASE_INTERVAL_OVERLAP)
    if not compatible:
        reason = (
            NotFoundReasonV1.NO_COMPATIBLE_ASSURANCE
            if active
            else NotFoundReasonV1.NO_APPLICABLE_ACTIVE_RELEASE
        )
        values = {
            "schema_version": "afos.rule-pack-release-not-found-record/v1",
            "registry_id": registry.registry_id,
            "registry_sha256": registry.registry_sha256,
            "measure_id": request.measure_id,
            "measure_version": request.measure_version,
            "evaluation_id": request.evaluation_context.evaluation_id,
            "as_of": request.evaluation_context.as_of,
            "minimum_assurance_level": request.minimum_assurance_level,
            "reason_code": reason,
        }
        record = RulePackReleaseNotFoundRecordV1(
            **values, not_found_sha256=not_found_v1_record_sha256(**values)
        )
        return RulePackReleaseResolutionOutcomeV1(
            status=ResolutionStatusV1.NOT_FOUND,
            executable_rule_pack=None,
            resolution_record=None,
            not_found_record=record,
            blocking_reason=None,
        )
    entry = compatible[0]
    try:
        values = {
            "schema_version": "afos.rule-pack-release-resolution-record/v1",
            "registry_id": registry.registry_id,
            "registry_sha256": registry.registry_sha256,
            "registry_entry_id": entry.registry_entry_id,
            "registry_entry_sha256": entry.registry_entry_sha256,
            "measure_id": request.measure_id,
            "measure_version": request.measure_version,
            "evaluation_id": request.evaluation_context.evaluation_id,
            "as_of": request.evaluation_context.as_of,
            "minimum_assurance_level": request.minimum_assurance_level,
            "release_id": entry.release_id,
            "release_sha256": entry.release_sha256,
            "draft_pack_semantic_sha256": entry.draft_pack_semantic_sha256,
            "approval_record_id": entry.approval_record_id,
            "approval_record_sha256": entry.approval_record_sha256,
            "pack_id": entry.pack_id,
            "pack_version": entry.pack_version,
            "executable_rule_pack_sha256": entry.executable_rule_pack_sha256,
            "governance_profile": entry.governance_profile,
            "assurance_level": entry.assurance_level,
            "approval_status": entry.approval_status,
        }
        record = RulePackReleaseResolutionRecordV1(
            **values, resolution_sha256=resolution_v1_record_sha256(**values)
        )
        return RulePackReleaseResolutionOutcomeV1(
            status=ResolutionStatusV1.RESOLVED,
            executable_rule_pack=entry.executable_rule_pack,
            resolution_record=record,
            not_found_record=None,
            blocking_reason=None,
        )
    except Exception:
        return _blocked(RegistryBlockingReasonV1.RESOLUTION_BUILD_FAILED)


def _blocked(reason):
    return RulePackReleaseResolutionOutcomeV1(
        status=ResolutionStatusV1.BLOCKED,
        executable_rule_pack=None,
        resolution_record=None,
        not_found_record=None,
        blocking_reason=reason,
    )
