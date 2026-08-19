from __future__ import annotations

import hashlib
import hmac
import re
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Literal

from pydantic import Field, field_serializer, field_validator, model_validator

from app.models.approval_governance import GovernanceModel
from app.models.release import IDENTIFIER_PATTERN, SHA256_PATTERN
from app.models.release_governance import ExecutableRulePackV1
from app.models.release_registry import RulePackReleaseActivationStatus
from app.rule_packs.canonical import canonicalize_semantic_projection
from app.rule_packs.release_registry_governance import RulePackReleaseRegistryV2
from app.rule_packs.release_registry_loader_v2 import preflight_governed_registry_v2

IDENTIFIER_RE = re.compile(IDENTIFIER_PATTERN)


class RulePackReleaseResolutionStatusV2(StrEnum):
    RESOLVED = "RESOLVED"
    NOT_FOUND = "NOT_FOUND"
    BLOCKED = "BLOCKED"


class RulePackReleaseNotFoundReasonV2(StrEnum):
    NO_APPLICABLE_ACTIVE_RELEASE = "NO_APPLICABLE_ACTIVE_RELEASE"


class RulePackReleaseResolutionBlockingReasonV2(StrEnum):
    INPUT_REGISTRY_INCOHERENT = "INPUT_REGISTRY_INCOHERENT"
    INPUT_REQUEST_INCOHERENT = "INPUT_REQUEST_INCOHERENT"


def _canonical_utc_z(value: datetime) -> str:
    if (
        type(value) is not datetime
        or value.tzinfo is None
        or value.utcoffset() != timedelta(0)
        or value.microsecond != 0
    ):
        raise ValueError("resolution datetime must be UTC-aware with integer seconds")
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _record_projection(**values: object) -> dict[str, object]:
    projected = dict(values)
    projected["as_of"] = _canonical_utc_z(values["as_of"])  # type: ignore[arg-type]
    return projected


def resolution_record_v2_sha256(**values: object) -> str:
    return _digest("rule-pack-release-resolution-v2", values, _record_projection(**values))


def not_found_record_v2_sha256(**values: object) -> str:
    return _digest("rule-pack-release-not-found-v2", values, _record_projection(**values))


def _digest(kind: str, values: dict[str, object], payload: object) -> str:
    envelope = {
        "hash_contract": "afos.sha256/v0",
        "artifact_type": kind,
        "schema_version": values["schema_version"],
        "payload": payload,
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


class RulePackReleaseResolutionRecordV2(GovernanceModel):
    schema_version: Literal["afos.rule-pack-release-resolution-record/v2"] = (
        "afos.rule-pack-release-resolution-record/v2"
    )
    registry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    registry_sha256: str = Field(pattern=SHA256_PATTERN)
    registry_entry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    registry_entry_sha256: str = Field(pattern=SHA256_PATTERN)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    as_of: datetime
    release_sha256: str = Field(pattern=SHA256_PATTERN)
    executable_catalog_sha256: str = Field(pattern=SHA256_PATTERN)
    executable_rule_pack_sha256: str = Field(pattern=SHA256_PATTERN)
    resolution_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("as_of")
    @classmethod
    def validate_as_of(cls, value: datetime) -> datetime:
        _canonical_utc_z(value)
        return value

    @field_serializer("as_of", when_used="json")
    def serialize_as_of(self, value: datetime) -> str:
        return _canonical_utc_z(value)

    @model_validator(mode="after")
    def validate_hash(self) -> RulePackReleaseResolutionRecordV2:
        values = self.model_dump(mode="python", exclude={"resolution_sha256"})
        if not hmac.compare_digest(resolution_record_v2_sha256(**values), self.resolution_sha256):
            raise ValueError("v2 resolution record hash mismatch")
        return self


class RulePackReleaseNotFoundRecordV2(GovernanceModel):
    schema_version: Literal["afos.rule-pack-release-not-found-record/v2"] = (
        "afos.rule-pack-release-not-found-record/v2"
    )
    registry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    registry_sha256: str = Field(pattern=SHA256_PATTERN)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    as_of: datetime
    reason_code: RulePackReleaseNotFoundReasonV2
    not_found_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("as_of")
    @classmethod
    def validate_as_of(cls, value: datetime) -> datetime:
        _canonical_utc_z(value)
        return value

    @field_serializer("as_of", when_used="json")
    def serialize_as_of(self, value: datetime) -> str:
        return _canonical_utc_z(value)

    @model_validator(mode="after")
    def validate_hash(self) -> RulePackReleaseNotFoundRecordV2:
        values = self.model_dump(mode="python", exclude={"not_found_sha256"})
        if not hmac.compare_digest(not_found_record_v2_sha256(**values), self.not_found_sha256):
            raise ValueError("v2 not-found record hash mismatch")
        return self


class RulePackReleaseResolutionOutcomeV2(GovernanceModel):
    schema_version: Literal["afos.rule-pack-release-resolution-outcome/v2"] = (
        "afos.rule-pack-release-resolution-outcome/v2"
    )
    status: RulePackReleaseResolutionStatusV2
    executable_rule_pack: ExecutableRulePackV1 | None
    resolution_record: RulePackReleaseResolutionRecordV2 | None
    not_found_record: RulePackReleaseNotFoundRecordV2 | None
    blocking_reason: RulePackReleaseResolutionBlockingReasonV2 | None

    @model_validator(mode="after")
    def validate_outcome(self) -> RulePackReleaseResolutionOutcomeV2:
        present = (
            self.executable_rule_pack is not None,
            self.resolution_record is not None,
            self.not_found_record is not None,
            self.blocking_reason is not None,
        )
        expected = {
            RulePackReleaseResolutionStatusV2.RESOLVED: (True, True, False, False),
            RulePackReleaseResolutionStatusV2.NOT_FOUND: (False, False, True, False),
            RulePackReleaseResolutionStatusV2.BLOCKED: (False, False, False, True),
        }[self.status]
        if present != expected:
            raise ValueError("v2 resolution outcome contains partial artifacts")
        if self.status is RulePackReleaseResolutionStatusV2.RESOLVED:
            if (
                type(self.executable_rule_pack) is not ExecutableRulePackV1
                or type(self.resolution_record) is not RulePackReleaseResolutionRecordV2
            ):
                raise ValueError("v2 resolution requires exact artifacts")
            pack = self.executable_rule_pack
            record = self.resolution_record
            if (
                pack.measure_id != record.measure_id
                or pack.measure_version != record.measure_version
                or not hmac.compare_digest(pack.release_sha256, record.release_sha256)
                or not hmac.compare_digest(
                    pack.executable_catalog_sha256, record.executable_catalog_sha256
                )
                or not hmac.compare_digest(
                    pack.executable_rule_pack_sha256,
                    record.executable_rule_pack_sha256,
                )
            ):
                raise ValueError("v2 resolved pack binding mismatch")
        return self


def resolve_executable_rule_pack_v2(
    registry: object,
    *,
    measure_id: str,
    measure_version: str,
    as_of: datetime,
) -> RulePackReleaseResolutionOutcomeV2:
    """Select the unique active embedded pack at one UTC instant."""
    try:
        preflight_governed_registry_v2(registry)
        rebuilt = RulePackReleaseRegistryV2.model_validate_json(
            registry.model_dump_json(warnings="error"),
            strict=True,  # type: ignore[union-attr]
        )
        if rebuilt != registry:
            raise ValueError
        validated = registry
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        return _blocked(RulePackReleaseResolutionBlockingReasonV2.INPUT_REGISTRY_INCOHERENT)
    try:
        if (
            type(measure_id) is not str
            or IDENTIFIER_RE.fullmatch(measure_id) is None
            or type(measure_version) is not str
            or not 1 <= len(measure_version) <= 100
        ):
            raise ValueError
        _canonical_utc_z(as_of)
    except (TypeError, ValueError):
        return _blocked(RulePackReleaseResolutionBlockingReasonV2.INPUT_REQUEST_INCOHERENT)

    matches = tuple(
        entry
        for entry in validated.entries
        if entry.activation_status is RulePackReleaseActivationStatus.ACTIVE
        and entry.measure_id == measure_id
        and entry.measure_version == measure_version
        and entry.active_from <= as_of
        and (entry.active_to is None or as_of < entry.active_to)
    )
    if len(matches) > 1:
        return _blocked(RulePackReleaseResolutionBlockingReasonV2.INPUT_REGISTRY_INCOHERENT)
    try:
        if not matches:
            values = {
                "schema_version": "afos.rule-pack-release-not-found-record/v2",
                "registry_id": validated.registry_id,
                "registry_sha256": validated.registry_sha256,
                "measure_id": measure_id,
                "measure_version": measure_version,
                "as_of": as_of,
                "reason_code": RulePackReleaseNotFoundReasonV2.NO_APPLICABLE_ACTIVE_RELEASE,
            }
            record = RulePackReleaseNotFoundRecordV2(
                **values, not_found_sha256=not_found_record_v2_sha256(**values)
            )
            return RulePackReleaseResolutionOutcomeV2(
                status=RulePackReleaseResolutionStatusV2.NOT_FOUND,
                executable_rule_pack=None,
                resolution_record=None,
                not_found_record=record,
                blocking_reason=None,
            )
        entry = matches[0]
        values = {
            "schema_version": "afos.rule-pack-release-resolution-record/v2",
            "registry_id": validated.registry_id,
            "registry_sha256": validated.registry_sha256,
            "registry_entry_id": entry.registry_entry_id,
            "registry_entry_sha256": entry.registry_entry_sha256,
            "measure_id": measure_id,
            "measure_version": measure_version,
            "as_of": as_of,
            "release_sha256": entry.release_sha256,
            "executable_catalog_sha256": entry.executable_rule_pack.executable_catalog_sha256,
            "executable_rule_pack_sha256": entry.executable_rule_pack_sha256,
        }
        record = RulePackReleaseResolutionRecordV2(
            **values, resolution_sha256=resolution_record_v2_sha256(**values)
        )
        return RulePackReleaseResolutionOutcomeV2(
            status=RulePackReleaseResolutionStatusV2.RESOLVED,
            executable_rule_pack=entry.executable_rule_pack,
            resolution_record=record,
            not_found_record=None,
            blocking_reason=None,
        )
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise


def _blocked(
    reason: RulePackReleaseResolutionBlockingReasonV2,
) -> RulePackReleaseResolutionOutcomeV2:
    return RulePackReleaseResolutionOutcomeV2(
        status=RulePackReleaseResolutionStatusV2.BLOCKED,
        executable_rule_pack=None,
        resolution_record=None,
        not_found_record=None,
        blocking_reason=reason,
    )
