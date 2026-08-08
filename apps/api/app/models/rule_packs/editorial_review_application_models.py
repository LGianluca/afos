from __future__ import annotations

import hmac
from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from afos_api.rule_packs.editorial_review_models import (
    EXPECTED_INTERPRETATION_COUNT,
    EditorialReviewDecisionV0,
    EditorialReviewPacketV0,
)
from afos_api.rule_packs.models import validate_safe_relative_path

EDITORIAL_REVIEW_APPLICATION_CONTRACT_VERSION = (
    "afos.piemonte-editorial-review-application/v0"
)
SOURCE_PACK_VERSION = "0.2.0"
TARGET_PACK_VERSION = "0.2.1"
AUTHORIZED_PACKET_FILE_SHA256 = (
    "e8b90e4d4caef6dfaa9a68002bca325145f7c58f1a06d7f40d4cce76f88a0615"
)
AUTHORIZED_PACKET_ID = "IT.PIE.VDPMI2026.EDITORIAL-REVIEW.PACKET.002"
AUTHORIZED_PACKET_SHA256 = (
    "b546bb826a714091bbb03eefcfa6ab10ca369948b389a3364d8accad27c3180f"
)
AUTHORIZED_RECORD_SET_FILE_SHA256 = (
    "1725157f174204a9728a2507e51e8e8bf1357570bc06d74d4cd341657bf7dc4d"
)
AUTHORIZED_RECORD_SET_INPUT_FILE_SHA256 = (
    "c429c58b9dc39f01d3384bd2741fa7068c573cf568e66e10da8256d8a76e8aac"
)
AUTHORIZED_RECORD_SET_ID = "IT.PIE.VDPMI2026.EDITORIAL-RECORD-SET.002"
AUTHORIZED_RECORD_SET_SHA256 = (
    "52fa65dfa05bc248ac7ed479c5c2a67509aa0a206d3d25fd7adf6518f8a9d547"
)
AUTHORIZED_RECORDED_BY = "YEPA_RESEARCH_GIANLUCA_LAMMINO"
AUTHORIZED_REVIEWER = "YEPA_RESEARCH_LLM_REVIEWER"
EXPECTED_APPLICATION_FILE_COUNT = 13
SHA256_PATTERN = r"^[0-9a-f]{64}$"


class EditorialReviewApplicationModel(BaseModel):
    __test__: ClassVar[bool] = False
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )


class EditorialReviewApplicationStatus(StrEnum):
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"


class EditorialReviewApplicationFindingCode(StrEnum):
    INPUT_TYPE_INVALID = "INPUT_TYPE_INVALID"
    AUTHORIZED_ARTIFACT_INVALID = "AUTHORIZED_ARTIFACT_INVALID"
    RECORD_SET_NOT_APPROVED = "RECORD_SET_NOT_APPROVED"
    PRE_APPLICATION_SNAPSHOT_MISMATCH = "PRE_APPLICATION_SNAPSHOT_MISMATCH"
    APPLICATION_BUILD_FAILED = "APPLICATION_BUILD_FAILED"


FINDING_MESSAGES = {
    EditorialReviewApplicationFindingCode.INPUT_TYPE_INVALID: (
        "editorial review application input type is invalid"
    ),
    EditorialReviewApplicationFindingCode.AUTHORIZED_ARTIFACT_INVALID: (
        "authorized editorial review artifact is invalid"
    ),
    EditorialReviewApplicationFindingCode.RECORD_SET_NOT_APPROVED: (
        "editorial review record set is not fully approved"
    ),
    EditorialReviewApplicationFindingCode.PRE_APPLICATION_SNAPSHOT_MISMATCH: (
        "current Rule Pack does not match the authorized snapshot"
    ),
    EditorialReviewApplicationFindingCode.APPLICATION_BUILD_FAILED: (
        "editorial review application plan construction failed"
    ),
}


class EditorialReviewApplicationFinding(EditorialReviewApplicationModel):
    reason_code: EditorialReviewApplicationFindingCode
    message: str = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_static_message(self) -> EditorialReviewApplicationFinding:
        if self.message != FINDING_MESSAGES[self.reason_code]:
            raise ValueError("application finding message must be static")
        return self


class EditorialReviewAppliedFileV0(EditorialReviewApplicationModel):
    source_file: str = Field(min_length=1, max_length=200)
    previous_source_sha256: str = Field(pattern=SHA256_PATTERN)
    applied_source_sha256: str = Field(pattern=SHA256_PATTERN)
    content_utf8: str = Field(min_length=1, max_length=200_000)

    @model_validator(mode="after")
    def validate_file(self) -> EditorialReviewAppliedFileV0:
        import hashlib

        validate_safe_relative_path(self.source_file)
        encoded = self.content_utf8.encode("utf-8", errors="strict")
        if encoded.startswith(b"\xef\xbb\xbf"):
            raise ValueError("applied content cannot contain a UTF-8 BOM")
        if not hmac.compare_digest(
            hashlib.sha256(encoded).hexdigest(), self.applied_source_sha256
        ):
            raise ValueError("applied file hash mismatch")
        return self


class EditorialReviewRecordSetInputV0(EditorialReviewApplicationModel):
    packet: EditorialReviewPacketV0
    decisions: tuple[EditorialReviewDecisionV0, ...] = Field(
        min_length=EXPECTED_INTERPRETATION_COUNT,
        max_length=EXPECTED_INTERPRETATION_COUNT,
    )


class EditorialReviewApplicationPlanV0(EditorialReviewApplicationModel):
    schema_version: Literal["afos.editorial-review-application-plan/v0"] = (
        "afos.editorial-review-application-plan/v0"
    )
    application_contract_version: Literal[
        EDITORIAL_REVIEW_APPLICATION_CONTRACT_VERSION
    ] = EDITORIAL_REVIEW_APPLICATION_CONTRACT_VERSION
    source_pack_version: Literal[SOURCE_PACK_VERSION] = SOURCE_PACK_VERSION
    target_pack_version: Literal[TARGET_PACK_VERSION] = TARGET_PACK_VERSION
    packet_id: Literal[AUTHORIZED_PACKET_ID] = AUTHORIZED_PACKET_ID
    packet_sha256: Literal[AUTHORIZED_PACKET_SHA256] = AUTHORIZED_PACKET_SHA256
    record_set_id: Literal[AUTHORIZED_RECORD_SET_ID] = AUTHORIZED_RECORD_SET_ID
    record_set_sha256: Literal[AUTHORIZED_RECORD_SET_SHA256] = (
        AUTHORIZED_RECORD_SET_SHA256
    )
    record_set_input_file_sha256: Literal[
        AUTHORIZED_RECORD_SET_INPUT_FILE_SHA256
    ] = AUTHORIZED_RECORD_SET_INPUT_FILE_SHA256
    reviewer_id: Literal[AUTHORIZED_REVIEWER] = AUTHORIZED_REVIEWER
    previous_manifest_source_sha256: str = Field(pattern=SHA256_PATTERN)
    applied_manifest_source_sha256: str = Field(pattern=SHA256_PATTERN)
    previous_pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    applied_pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    applied_files: tuple[EditorialReviewAppliedFileV0, ...] = Field(
        min_length=EXPECTED_APPLICATION_FILE_COUNT,
        max_length=EXPECTED_APPLICATION_FILE_COUNT,
    )
    application_plan_sha256: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_plan(self) -> EditorialReviewApplicationPlanV0:
        from afos_api.rule_packs.editorial_review_application_hashes import (
            editorial_review_application_plan_sha256,
        )

        paths = tuple(item.source_file for item in self.applied_files)
        expected = ("manifest.yaml", *(f"tests/SUBJ-{i:03d}.yaml" for i in range(1, 13)))
        if paths != expected:
            raise ValueError("application file catalog is invalid")
        manifest = self.applied_files[0]
        if (
            manifest.previous_source_sha256 != self.previous_manifest_source_sha256
            or manifest.applied_source_sha256 != self.applied_manifest_source_sha256
            or self.previous_pack_semantic_sha256 == self.applied_pack_semantic_sha256
        ):
            raise ValueError("application plan manifest binding is invalid")
        if not hmac.compare_digest(
            editorial_review_application_plan_sha256(self),
            self.application_plan_sha256,
        ):
            raise ValueError("application plan hash mismatch")
        return self


class EditorialReviewApplicationOutcome(EditorialReviewApplicationModel):
    status: EditorialReviewApplicationStatus
    plan: EditorialReviewApplicationPlanV0 | None
    blocking_findings: tuple[EditorialReviewApplicationFinding, ...] = Field(max_length=5)

    @model_validator(mode="after")
    def validate_outcome(self) -> EditorialReviewApplicationOutcome:
        keys = tuple(item.reason_code.value for item in self.blocking_findings)
        if keys != tuple(sorted(set(keys))):
            raise ValueError("application findings must be unique and ordered")
        completed = self.status is EditorialReviewApplicationStatus.COMPLETED
        if completed != (self.plan is not None and not self.blocking_findings):
            raise ValueError("application outcome state is invalid")
        if not completed and (self.plan is not None or not self.blocking_findings):
            raise ValueError("blocked application cannot expose a plan")
        return self
