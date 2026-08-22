from __future__ import annotations

import hmac
import unicodedata
from datetime import UTC, datetime
from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.rules import LifecycleStatus
from app.models.rule_pack_test import validate_utc_timestamp

IDENTIFIER_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]*$"
SEMVER_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"
PACKET_SCHEMA_VERSION = "afos.editorial-interpretation-review-packet/v1"
DECISION_SCHEMA_VERSION = "afos.editorial-interpretation-review-decision/v1"
RECORD_SET_SCHEMA_VERSION = "afos.editorial-interpretation-review-record-set/v1"
MAX_INTERPRETATIONS = 1_000
MAX_NORMATIVE_SOURCES = 1_000
MAX_SOURCE_REFERENCES = 20
MAX_DECISION_RATIONALE_CHARS = 4_000


class EditorialInterpretationReviewModel(BaseModel):
    __test__: ClassVar[bool] = False
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )


class EditorialInterpretationReviewEnum(StrEnum):
    __test__ = False


class EditorialInterpretationReviewOutcome(EditorialInterpretationReviewEnum):
    APPROVED = "APPROVED"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"
    REJECTED = "REJECTED"


class EditorialInterpretationReviewerActorKind(EditorialInterpretationReviewEnum):
    HUMAN = "HUMAN"
    AUTOMATED_SYSTEM = "AUTOMATED_SYSTEM"


class EditorialInterpretationReviewRecordSetStatus(EditorialInterpretationReviewEnum):
    COMPLETED = "COMPLETED"


class EditorialInterpretationReviewNormativeSourceV1(EditorialInterpretationReviewModel):
    source_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    source_version: str = Field(min_length=1, max_length=100)
    content_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("source_version")
    @classmethod
    def validate_source_version(cls, value: str) -> str:
        return _unambiguous_text(value)


class EditorialInterpretationReviewSourceRefV1(EditorialInterpretationReviewModel):
    source_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    source_version: str = Field(min_length=1, max_length=100)
    locator: str = Field(min_length=1, max_length=500)

    @field_validator("source_version", "locator")
    @classmethod
    def validate_source_text(cls, value: str) -> str:
        return _unambiguous_text(value)


class EditorialInterpretationReviewSnapshotV1(EditorialInterpretationReviewModel):
    interpretation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    interpretation_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    lifecycle_status: Literal[LifecycleStatus.DRAFT]
    authored_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    title: str = Field(min_length=1, max_length=500)
    rationale: str = Field(min_length=1, max_length=4_000)
    source_references: tuple[EditorialInterpretationReviewSourceRefV1, ...] = Field(
        min_length=1, max_length=MAX_SOURCE_REFERENCES
    )
    interpretation_snapshot_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("title", "rationale")
    @classmethod
    def validate_snapshot_text(cls, value: str) -> str:
        return _unambiguous_text(value)

    @model_validator(mode="after")
    def validate_snapshot(self) -> EditorialInterpretationReviewSnapshotV1:
        from app.api.rule_packs.editorial_interpretation_review_hashes import (
            editorial_interpretation_snapshot_sha256,
        )

        keys = tuple(
            (item.source_id, item.source_version, item.locator)
            for item in self.source_references
        )
        if keys != tuple(sorted(set(keys))):
            raise ValueError("interpretation source references must be unique and ordered")
        if not hmac.compare_digest(
            editorial_interpretation_snapshot_sha256(self),
            self.interpretation_snapshot_sha256,
        ):
            raise ValueError("interpretation snapshot hash mismatch")
        return self


class EditorialInterpretationReviewPacketV1(EditorialInterpretationReviewModel):
    schema_version: Literal[PACKET_SCHEMA_VERSION] = PACKET_SCHEMA_VERSION
    packet_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    prepared_at: str
    prepared_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    manifest_source_sha256: str = Field(pattern=SHA256_PATTERN)
    pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    normative_sources: tuple[EditorialInterpretationReviewNormativeSourceV1, ...] = Field(
        min_length=1, max_length=MAX_NORMATIVE_SOURCES
    )
    interpretations: tuple[EditorialInterpretationReviewSnapshotV1, ...] = Field(
        min_length=1, max_length=MAX_INTERPRETATIONS
    )
    packet_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("measure_version")
    @classmethod
    def validate_measure_version(cls, value: str) -> str:
        return _unambiguous_text(value)

    @field_validator("prepared_at")
    @classmethod
    def validate_prepared_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_packet(self) -> EditorialInterpretationReviewPacketV1:
        from app.api.rule_packs.editorial_interpretation_review_hashes import (
            editorial_interpretation_review_packet_sha256,
        )

        source_keys = tuple(
            (item.source_id, item.source_version) for item in self.normative_sources
        )
        if source_keys != tuple(sorted(set(source_keys))):
            raise ValueError("normative sources must be unique and ordered")
        interpretation_keys = tuple(
            (item.interpretation_id, item.interpretation_version)
            for item in self.interpretations
        )
        if interpretation_keys != tuple(sorted(set(interpretation_keys))):
            raise ValueError("interpretation snapshots must be unique and ordered")
        available_sources = set(source_keys)
        if any(
            (reference.source_id, reference.source_version) not in available_sources
            for snapshot in self.interpretations
            for reference in snapshot.source_references
        ):
            raise ValueError("interpretation source is absent from the packet catalog")
        if not hmac.compare_digest(
            editorial_interpretation_review_packet_sha256(self), self.packet_sha256
        ):
            raise ValueError("editorial interpretation review packet hash mismatch")
        return self


class EditorialInterpretationReviewDecisionV1(EditorialInterpretationReviewModel):
    schema_version: Literal[DECISION_SCHEMA_VERSION] = DECISION_SCHEMA_VERSION
    packet_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    packet_sha256: str = Field(pattern=SHA256_PATTERN)
    interpretation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    interpretation_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    interpretation_snapshot_sha256: str = Field(pattern=SHA256_PATTERN)
    reviewer_actor_kind: EditorialInterpretationReviewerActorKind
    reviewer_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    reviewer_platform: str | None = Field(default=None, min_length=1, max_length=100)
    reviewer_model_id: str | None = Field(default=None, min_length=1, max_length=200)
    reviewed_at: str
    outcome: EditorialInterpretationReviewOutcome
    rationale: str = Field(min_length=1, max_length=MAX_DECISION_RATIONALE_CHARS)
    decision_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("reviewed_at")
    @classmethod
    def validate_reviewed_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @field_validator("reviewer_platform", "reviewer_model_id")
    @classmethod
    def validate_optional_reviewer_text(cls, value: str | None) -> str | None:
        return None if value is None else _unambiguous_text(value)

    @field_validator("rationale")
    @classmethod
    def validate_rationale(cls, value: str) -> str:
        return _unambiguous_text(value)

    @model_validator(mode="after")
    def validate_decision(self) -> EditorialInterpretationReviewDecisionV1:
        from app.api.rule_packs.editorial_interpretation_review_hashes import (
            editorial_interpretation_review_decision_sha256,
        )

        automated = (
            self.reviewer_actor_kind
            is EditorialInterpretationReviewerActorKind.AUTOMATED_SYSTEM
        )
        if (
            automated
            and (self.reviewer_platform is None or self.reviewer_model_id is None)
        ) or (
            not automated
            and (self.reviewer_platform is not None or self.reviewer_model_id is not None)
        ):
            raise ValueError("reviewer platform and model do not match actor kind")
        if not hmac.compare_digest(
            editorial_interpretation_review_decision_sha256(self), self.decision_sha256
        ):
            raise ValueError("editorial interpretation review decision hash mismatch")
        return self


class EditorialInterpretationReviewRecordSetV1(EditorialInterpretationReviewModel):
    schema_version: Literal[RECORD_SET_SCHEMA_VERSION] = RECORD_SET_SCHEMA_VERSION
    record_set_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    recorded_at: str
    recorded_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    status: Literal[EditorialInterpretationReviewRecordSetStatus.COMPLETED]
    packet: EditorialInterpretationReviewPacketV1
    decisions: tuple[EditorialInterpretationReviewDecisionV1, ...] = Field(
        min_length=1, max_length=MAX_INTERPRETATIONS
    )
    approved_count: int = Field(ge=0, le=MAX_INTERPRETATIONS)
    changes_requested_count: int = Field(ge=0, le=MAX_INTERPRETATIONS)
    rejected_count: int = Field(ge=0, le=MAX_INTERPRETATIONS)
    record_set_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("recorded_at")
    @classmethod
    def validate_recorded_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_record_set(self) -> EditorialInterpretationReviewRecordSetV1:
        from app.api.rule_packs.editorial_interpretation_review_hashes import (
            editorial_interpretation_review_record_set_sha256,
        )

        snapshots = {
            (item.interpretation_id, item.interpretation_version): item
            for item in self.packet.interpretations
        }
        decision_keys = tuple(
            (item.interpretation_id, item.interpretation_version)
            for item in self.decisions
        )
        if decision_keys != tuple(sorted(snapshots)):
            raise ValueError("decisions must cover every snapshot exactly once and be ordered")
        prepared_at = _utc(self.packet.prepared_at)
        recorded_at = _utc(self.recorded_at)
        if recorded_at < prepared_at:
            raise ValueError("record set timestamp precedes packet timestamp")
        for decision in self.decisions:
            snapshot = snapshots[(decision.interpretation_id, decision.interpretation_version)]
            reviewed_at = _utc(decision.reviewed_at)
            if (
                decision.packet_id != self.packet.packet_id
                or decision.packet_sha256 != self.packet.packet_sha256
                or decision.interpretation_snapshot_sha256
                != snapshot.interpretation_snapshot_sha256
                or decision.reviewer_id == snapshot.authored_by
                or reviewed_at < prepared_at
                or reviewed_at > recorded_at
            ):
                raise ValueError("decision binding does not match packet snapshot")
        counts = {
            outcome: sum(item.outcome is outcome for item in self.decisions)
            for outcome in EditorialInterpretationReviewOutcome
        }
        if (
            self.approved_count
            != counts[EditorialInterpretationReviewOutcome.APPROVED]
            or self.changes_requested_count
            != counts[EditorialInterpretationReviewOutcome.CHANGES_REQUESTED]
            or self.rejected_count
            != counts[EditorialInterpretationReviewOutcome.REJECTED]
        ):
            raise ValueError("record set outcome counters are inconsistent")
        if not hmac.compare_digest(
            editorial_interpretation_review_record_set_sha256(self),
            self.record_set_sha256,
        ):
            raise ValueError("editorial interpretation review record set hash mismatch")
        return self


def _utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _unambiguous_text(value: str) -> str:
    if (
        not value.strip()
        or unicodedata.normalize("NFC", value) != value
        or any(unicodedata.category(character) in {"Cc", "Cf", "Cs"} for character in value)
    ):
        raise ValueError("text must be non-blank canonical Unicode without controls")
    return value
