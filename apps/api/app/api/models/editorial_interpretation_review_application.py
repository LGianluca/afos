from __future__ import annotations

import hmac
import unicodedata
from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.editorial_interpretation_review import (
    IDENTIFIER_PATTERN,
    MAX_INTERPRETATIONS,
    SEMVER_PATTERN,
    SHA256_PATTERN,
)
from app.models.rules import LifecycleStatus
from app.models.rule_pack_test import validate_utc_timestamp

APPLICATION_PLAN_SCHEMA_VERSION = (
    "afos.editorial-interpretation-review-application-plan/v1"
)


class EditorialInterpretationReviewApplicationModel(BaseModel):
    __test__: ClassVar[bool] = False
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )


class EditorialInterpretationReviewApplicationPlanStatus(StrEnum):
    READY_FOR_DELIBERATE_APPLICATION = "READY_FOR_DELIBERATE_APPLICATION"


class EditorialInterpretationReviewApplicationChangeV1(
    EditorialInterpretationReviewApplicationModel
):
    interpretation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    interpretation_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    interpretation_snapshot_sha256: str = Field(pattern=SHA256_PATTERN)
    decision_sha256: str = Field(pattern=SHA256_PATTERN)
    current_status: Literal[LifecycleStatus.DRAFT] = LifecycleStatus.DRAFT
    target_status: Literal[LifecycleStatus.APPROVED] = LifecycleStatus.APPROVED
    reviewed_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    decision_record_id: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_content_addressed_decision(
        self,
    ) -> EditorialInterpretationReviewApplicationChangeV1:
        if not hmac.compare_digest(self.decision_record_id, self.decision_sha256):
            raise ValueError("decision record ID must equal decision SHA-256")
        return self


class EditorialInterpretationReviewApplicationPlanV1(
    EditorialInterpretationReviewApplicationModel
):
    schema_version: Literal[APPLICATION_PLAN_SCHEMA_VERSION] = (
        APPLICATION_PLAN_SCHEMA_VERSION
    )
    plan_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    planned_at: str
    planned_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    packet_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    packet_sha256: str = Field(pattern=SHA256_PATTERN)
    record_set_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    record_set_sha256: str = Field(pattern=SHA256_PATTERN)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    current_pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    target_pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    current_manifest_source_sha256: str = Field(pattern=SHA256_PATTERN)
    current_pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    interpretation_count: int = Field(ge=1, le=MAX_INTERPRETATIONS)
    changes: tuple[EditorialInterpretationReviewApplicationChangeV1, ...] = Field(
        min_length=1, max_length=MAX_INTERPRETATIONS
    )
    status: Literal[
        EditorialInterpretationReviewApplicationPlanStatus.READY_FOR_DELIBERATE_APPLICATION
    ] = (
        EditorialInterpretationReviewApplicationPlanStatus.READY_FOR_DELIBERATE_APPLICATION
    )
    application_plan_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("planned_at")
    @classmethod
    def validate_planned_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @field_validator("measure_version")
    @classmethod
    def validate_measure_version(cls, value: str) -> str:
        if (
            not value.strip()
            or unicodedata.normalize("NFC", value) != value
            or any(
                unicodedata.category(character) in {"Cc", "Cf", "Cs"}
                for character in value
            )
        ):
            raise ValueError("measure version must be unambiguous text")
        return value

    @model_validator(mode="after")
    def validate_plan(self) -> EditorialInterpretationReviewApplicationPlanV1:
        from app.api.rule_packs.editorial_interpretation_review_application_hashes import (
            editorial_interpretation_review_application_plan_sha256,
        )

        keys = tuple(
            (item.interpretation_id, item.interpretation_version)
            for item in self.changes
        )
        if keys != tuple(sorted(set(keys))):
            raise ValueError("application changes must be unique and ordered")
        if self.interpretation_count != len(self.changes):
            raise ValueError("interpretation count does not match application changes")
        decision_records = tuple(item.decision_record_id for item in self.changes)
        if len(set(decision_records)) != len(decision_records):
            raise ValueError("decision record IDs must be unique")
        current = tuple(int(part) for part in self.current_pack_version.split("."))
        target = tuple(int(part) for part in self.target_pack_version.split("."))
        if target != (current[0], current[1], current[2] + 1):
            raise ValueError("target pack version must be the next patch version")
        if not hmac.compare_digest(
            editorial_interpretation_review_application_plan_sha256(self),
            self.application_plan_sha256,
        ):
            raise ValueError("application plan hash mismatch")
        return self
