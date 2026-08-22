from __future__ import annotations

import hashlib
import hmac
import re
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Literal

from pydantic import Field, field_serializer, field_validator, model_validator

from app.models.approval_governance import (
    AssuranceLevel,
    GovernanceModel,
    GovernanceProfile,
)
from app.models.release import IDENTIFIER_PATTERN, SHA256_PATTERN
from app.models.release_registry import RulePackReleaseActivationStatus
from app.rule_packs.canonical import canonicalize_semantic_projection
from app.rule_packs.release_registry_governance import (
    RulePackReleaseRegistryEntryV2,
    RulePackReleaseRegistryV2,
    parse_registry_v2_utc_timestamp,
    registry_entry_v2_record_sha256,
    registry_v2_record_sha256,
)

IDENTIFIER_RE = re.compile(IDENTIFIER_PATTERN)
SHA256_RE = re.compile(SHA256_PATTERN)


class RegistryActivationStatusV1(StrEnum):
    ACTIVATED = "ACTIVATED"
    BLOCKED = "BLOCKED"


class RegistryActivationBlockingReasonV1(StrEnum):
    INPUT_REGISTRY_INCOHERENT = "INPUT_REGISTRY_INCOHERENT"
    SOURCE_REGISTRY_FINGERPRINT_MISMATCH = "SOURCE_REGISTRY_FINGERPRINT_MISMATCH"
    TARGET_REGISTRY_ENTRY_NOT_FOUND = "TARGET_REGISTRY_ENTRY_NOT_FOUND"
    REGISTRY_ENTRY_ALREADY_ACTIVE = "REGISTRY_ENTRY_ALREADY_ACTIVE"
    ACTIVATION_METADATA_INVALID = "ACTIVATION_METADATA_INVALID"
    ACTIVE_RELEASE_INTERVAL_OVERLAP = "ACTIVE_RELEASE_INTERVAL_OVERLAP"
    ARTIFACT_BINDING_MISMATCH = "ARTIFACT_BINDING_MISMATCH"


def _canonical_utc_z(value: datetime) -> str:
    if (
        type(value) is not datetime
        or value.tzinfo is None
        or value.utcoffset() != timedelta(0)
        or value.microsecond != 0
    ):
        raise ValueError("activation datetime must be UTC-aware with integer seconds")
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def activation_record_v1_projection(**values: object) -> dict[str, object]:
    projected = dict(values)
    for name in ("activated_at", "active_from", "active_to"):
        value = values[name]
        projected[name] = (
            None if value is None else _canonical_utc_z(value)  # type: ignore[arg-type]
        )
    return projected


def activation_record_v1_sha256(**values: object) -> str:
    payload = activation_record_v1_projection(**values)
    envelope = {
        "hash_contract": "afos.sha256/v0",
        "artifact_type": "rule-pack-release-registry-activation-record",
        "schema_version": values["schema_version"],
        "payload": payload,
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


class RulePackReleaseActivationRecordV1(GovernanceModel):
    schema_version: Literal["afos.rule-pack-release-registry-activation-record/v1"] = (
        "afos.rule-pack-release-registry-activation-record/v1"
    )
    activation_record_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    activation_decision_record_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    activated_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    governance_profile: GovernanceProfile
    assurance_level: AssuranceLevel
    source_registry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    source_registry_sha256: str = Field(pattern=SHA256_PATTERN)
    result_registry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    result_registry_sha256: str = Field(pattern=SHA256_PATTERN)
    registry_entry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    before_registry_entry_sha256: str = Field(pattern=SHA256_PATTERN)
    after_registry_entry_sha256: str = Field(pattern=SHA256_PATTERN)
    release_sha256: str = Field(pattern=SHA256_PATTERN)
    executable_catalog_sha256: str = Field(pattern=SHA256_PATTERN)
    executable_rule_pack_sha256: str = Field(pattern=SHA256_PATTERN)
    activated_at: datetime
    active_from: datetime
    active_to: datetime | None
    activation_record_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("activated_at", "active_from", "active_to")
    @classmethod
    def validate_datetime(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            _canonical_utc_z(value)
        return value

    @field_serializer("activated_at", "active_from", "active_to", when_used="json")
    def serialize_datetime(self, value: datetime | None) -> str | None:
        return None if value is None else _canonical_utc_z(value)

    @model_validator(mode="after")
    def validate_record(self) -> RulePackReleaseActivationRecordV1:
        if (
            self.source_registry_id == self.result_registry_id
            or hmac.compare_digest(
                self.before_registry_entry_sha256, self.after_registry_entry_sha256
            )
            or self.activated_at > self.active_from
            or (self.active_to is not None and self.active_to <= self.active_from)
        ):
            raise ValueError("activation record transition is invalid")
        values = self.model_dump(mode="python", exclude={"activation_record_sha256"})
        if not hmac.compare_digest(
            activation_record_v1_sha256(**values), self.activation_record_sha256
        ):
            raise ValueError("activation record hash mismatch")
        return self


class RulePackReleaseActivationOutcomeV1(GovernanceModel):
    schema_version: Literal["afos.rule-pack-release-registry-activation-outcome/v1"] = (
        "afos.rule-pack-release-registry-activation-outcome/v1"
    )
    status: RegistryActivationStatusV1
    activated_registry: RulePackReleaseRegistryV2 | None
    activation_record: RulePackReleaseActivationRecordV1 | None
    blocking_reason: RegistryActivationBlockingReasonV1 | None

    @model_validator(mode="after")
    def validate_outcome(self) -> RulePackReleaseActivationOutcomeV1:
        present = (
            self.activated_registry is not None,
            self.activation_record is not None,
            self.blocking_reason is not None,
        )
        expected = {
            RegistryActivationStatusV1.ACTIVATED: (True, True, False),
            RegistryActivationStatusV1.BLOCKED: (False, False, True),
        }[self.status]
        if present != expected:
            raise ValueError("activation outcome contains partial artifacts")
        if self.status is RegistryActivationStatusV1.ACTIVATED:
            if (
                type(self.activated_registry) is not RulePackReleaseRegistryV2
                or type(self.activation_record) is not RulePackReleaseActivationRecordV1
            ):
                raise ValueError("activation outcome requires exact artifacts")
            registry = self.activated_registry
            record = self.activation_record
            if registry.registry_id != record.result_registry_id or not hmac.compare_digest(
                registry.registry_sha256, record.result_registry_sha256
            ):
                raise ValueError("activation outcome registry binding mismatch")
        return self


def activate_governed_registry_entry_v2(
    registry: RulePackReleaseRegistryV2,
    *,
    expected_source_registry_sha256: str,
    registry_entry_id: str,
    result_registry_id: str,
    activation_record_id: str,
    activation_decision_record_id: str,
    activated_by: str,
    governance_profile: GovernanceProfile,
    assurance_level: AssuranceLevel,
    activated_at: datetime,
    active_from: datetime,
    active_to: datetime | None,
    expected_release_sha256: str,
    expected_executable_catalog_sha256: str,
    expected_executable_rule_pack_sha256: str,
) -> RulePackReleaseActivationOutcomeV1:
    """Create one immutable ACTIVE snapshot and its external activation record."""
    try:
        from app.rule_packs.release_registry_loader_v2 import preflight_governed_registry_v2

        preflight_governed_registry_v2(registry)
        source = RulePackReleaseRegistryV2.model_validate_json(
            registry.model_dump_json(warnings="error"), strict=True
        )
        if source != registry:
            raise ValueError
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        return _blocked(RegistryActivationBlockingReasonV1.INPUT_REGISTRY_INCOHERENT)

    if not _digest(expected_source_registry_sha256) or not hmac.compare_digest(
        source.registry_sha256, expected_source_registry_sha256
    ):
        return _blocked(RegistryActivationBlockingReasonV1.SOURCE_REGISTRY_FINGERPRINT_MISMATCH)

    if (
        not _metadata_valid(
            registry_entry_id,
            result_registry_id,
            activation_record_id,
            activation_decision_record_id,
            activated_by,
            governance_profile,
            assurance_level,
            activated_at,
            active_from,
            active_to,
            expected_release_sha256,
            expected_executable_catalog_sha256,
            expected_executable_rule_pack_sha256,
        )
        or result_registry_id == source.registry_id
    ):
        return _blocked(RegistryActivationBlockingReasonV1.ACTIVATION_METADATA_INVALID)

    targets = tuple(item for item in source.entries if item.registry_entry_id == registry_entry_id)
    if len(targets) != 1:
        return _blocked(RegistryActivationBlockingReasonV1.TARGET_REGISTRY_ENTRY_NOT_FOUND)
    target = targets[0]
    if target.activation_status is RulePackReleaseActivationStatus.ACTIVE:
        return _blocked(RegistryActivationBlockingReasonV1.REGISTRY_ENTRY_ALREADY_ACTIVE)
    released_at = parse_registry_v2_utc_timestamp(target.rule_pack_release.released_at)
    if not (released_at <= target.registered_at <= activated_at <= active_from) or (
        active_to is not None and active_to <= active_from
    ):
        return _blocked(RegistryActivationBlockingReasonV1.ACTIVATION_METADATA_INVALID)

    digest_pairs = (
        (target.release_sha256, expected_release_sha256),
        (target.executable_rule_pack.executable_catalog_sha256, expected_executable_catalog_sha256),
        (target.executable_rule_pack_sha256, expected_executable_rule_pack_sha256),
    )
    if any(not hmac.compare_digest(actual, expected) for actual, expected in digest_pairs):
        return _blocked(RegistryActivationBlockingReasonV1.ARTIFACT_BINDING_MISMATCH)

    if any(
        item.activation_status is RulePackReleaseActivationStatus.ACTIVE
        and item.measure_id == target.measure_id
        and item.measure_version == target.measure_version
        and (item.active_to is None or active_from < item.active_to)
        and (active_to is None or item.active_from < active_to)
        for item in source.entries
        if item.registry_entry_id != target.registry_entry_id
    ):
        return _blocked(RegistryActivationBlockingReasonV1.ACTIVE_RELEASE_INTERVAL_OVERLAP)

    try:
        entry_values = target.model_dump(mode="python", exclude={"registry_entry_sha256"})
        entry_values.update(
            activation_status=RulePackReleaseActivationStatus.ACTIVE,
            activated_at=activated_at,
            active_from=active_from,
            active_to=active_to,
        )
        activated_entry = RulePackReleaseRegistryEntryV2(
            **entry_values,
            registry_entry_sha256=registry_entry_v2_record_sha256(**entry_values),
        )
        entries = tuple(
            sorted(
                (
                    activated_entry if item.registry_entry_id == registry_entry_id else item
                    for item in source.entries
                ),
                key=lambda item: (
                    item.measure_id,
                    item.measure_version,
                    item.registered_at,
                    item.registry_entry_id,
                ),
            )
        )
        registry_values = {
            "schema_version": "afos.rule-pack-release-registry/v2",
            "registry_id": result_registry_id,
            "entries": entries,
        }
        result = RulePackReleaseRegistryV2(
            **registry_values,
            registry_sha256=registry_v2_record_sha256(**registry_values),
        )
        record_values = {
            "schema_version": "afos.rule-pack-release-registry-activation-record/v1",
            "activation_record_id": activation_record_id,
            "activation_decision_record_id": activation_decision_record_id,
            "activated_by": activated_by,
            "governance_profile": governance_profile,
            "assurance_level": assurance_level,
            "source_registry_id": source.registry_id,
            "source_registry_sha256": source.registry_sha256,
            "result_registry_id": result.registry_id,
            "result_registry_sha256": result.registry_sha256,
            "registry_entry_id": registry_entry_id,
            "before_registry_entry_sha256": target.registry_entry_sha256,
            "after_registry_entry_sha256": activated_entry.registry_entry_sha256,
            "release_sha256": target.release_sha256,
            "executable_catalog_sha256": target.executable_rule_pack.executable_catalog_sha256,
            "executable_rule_pack_sha256": target.executable_rule_pack_sha256,
            "activated_at": activated_at,
            "active_from": active_from,
            "active_to": active_to,
        }
        record = RulePackReleaseActivationRecordV1(
            **record_values,
            activation_record_sha256=activation_record_v1_sha256(**record_values),
        )
        outcome = RulePackReleaseActivationOutcomeV1(
            status=RegistryActivationStatusV1.ACTIVATED,
            activated_registry=result,
            activation_record=record,
            blocking_reason=None,
        )
        return RulePackReleaseActivationOutcomeV1.model_validate_json(
            outcome.model_dump_json(warnings="error"), strict=True
        )
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise


def _digest(value: object) -> bool:
    return type(value) is str and SHA256_RE.fullmatch(value) is not None


def _identifier(value: object) -> bool:
    return type(value) is str and IDENTIFIER_RE.fullmatch(value) is not None


def _metadata_valid(*values: object) -> bool:
    identifiers = values[:5]
    profile, assurance = values[5:7]
    activated_at, active_from, active_to = values[7:10]
    digests = values[10:]
    try:
        if not all(_identifier(value) for value in identifiers):
            return False
        if type(profile) is not GovernanceProfile or type(assurance) is not AssuranceLevel:
            return False
        _canonical_utc_z(activated_at)  # type: ignore[arg-type]
        _canonical_utc_z(active_from)  # type: ignore[arg-type]
        if active_to is not None:
            _canonical_utc_z(active_to)  # type: ignore[arg-type]
        return all(_digest(value) for value in digests)
    except (TypeError, ValueError):
        return False


def _blocked(reason: RegistryActivationBlockingReasonV1) -> RulePackReleaseActivationOutcomeV1:
    return RulePackReleaseActivationOutcomeV1(
        status=RegistryActivationStatusV1.BLOCKED,
        activated_registry=None,
        activation_record=None,
        blocking_reason=reason,
    )
