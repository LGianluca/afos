from __future__ import annotations

import hmac
from datetime import UTC, datetime
from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from afos_api.rule_packs.models import validate_safe_relative_path
from afos_api.rule_packs.test_models import validate_utc_timestamp
from afos_api.rules.models import LifecycleStatus

IDENTIFIER_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]*$"
SEMVER_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"
RELATIVE_PATH_PATTERN = r"^[A-Za-z0-9._/-]+$"
EDITORIAL_REVIEW_CONTRACT_VERSION = "afos.piemonte-editorial-review/v0"
EXPECTED_PACK_ID = "IT.PIE.VDPMI2026"
EXPECTED_PACK_VERSION = "0.2.0"
EXPECTED_MEASURE_ID = "IT.PIE.VDPMI2026"
EXPECTED_MEASURE_VERSION = "V7_17.07.2026"
EXPECTED_ARTIFACT_COUNT = 25
EXPECTED_INTERPRETATION_COUNT = 12
EXPECTED_MANIFEST_PATH = "manifest.yaml"
EXPECTED_RULE_PATHS = tuple(
    f"rules/SUBJ-{index:03d}.yaml"
    for index in range(1, EXPECTED_INTERPRETATION_COUNT + 1)
)
EXPECTED_TEST_PATHS = tuple(
    f"tests/SUBJ-{index:03d}.yaml"
    for index in range(1, EXPECTED_INTERPRETATION_COUNT + 1)
)
EXPECTED_ARTIFACT_PATHS = (
    EXPECTED_MANIFEST_PATH,
    *EXPECTED_RULE_PATHS,
    *EXPECTED_TEST_PATHS,
)
EXPECTED_INTERPRETATION_IDENTITIES = tuple(
    (
        f"IT.PIE.VDPMI2026.INT.SUBJ.{index:03d}",
        "0.2.0" if index in {1, 2, 3, 8} else "0.1.0",
    )
    for index in range(1, EXPECTED_INTERPRETATION_COUNT + 1)
)
EXPECTED_RULE_IDENTITIES = tuple(
    (
        f"IT.PIE.VDPMI2026.SUBJ.{index:03d}",
        "0.2.0" if index in {1, 2, 3, 8} else "0.1.0",
    )
    for index in range(1, EXPECTED_INTERPRETATION_COUNT + 1)
)


class EditorialReviewModel(BaseModel):
    __test__: ClassVar[bool] = False
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )


class EditorialReviewEnum(StrEnum):
    __test__ = False


class EditorialReviewDecision(EditorialReviewEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class EditorialReviewOutcomeStatus(EditorialReviewEnum):
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"


class EditorialReviewFindingCode(EditorialReviewEnum):
    INPUT_DRAFT_INCOHERENT = "INPUT_DRAFT_INCOHERENT"
    DOCUMENT_CATALOG_INCOHERENT = "DOCUMENT_CATALOG_INCOHERENT"
    PACKET_METADATA_INVALID = "PACKET_METADATA_INVALID"
    PACKET_BUILD_FAILED = "PACKET_BUILD_FAILED"
    INPUT_PACKET_INCOHERENT = "INPUT_PACKET_INCOHERENT"
    DECISION_CATALOG_INCOHERENT = "DECISION_CATALOG_INCOHERENT"
    DECISION_BINDING_MISMATCH = "DECISION_BINDING_MISMATCH"
    RECORD_SET_METADATA_INVALID = "RECORD_SET_METADATA_INVALID"
    RECORD_SET_BUILD_FAILED = "RECORD_SET_BUILD_FAILED"


FINDING_MESSAGES = {
    EditorialReviewFindingCode.INPUT_DRAFT_INCOHERENT: (
        "draft validation input is not coherent"
    ),
    EditorialReviewFindingCode.DOCUMENT_CATALOG_INCOHERENT: (
        "declared document catalog is not coherent"
    ),
    EditorialReviewFindingCode.PACKET_METADATA_INVALID: (
        "editorial review packet metadata is invalid"
    ),
    EditorialReviewFindingCode.PACKET_BUILD_FAILED: (
        "editorial review packet construction failed"
    ),
    EditorialReviewFindingCode.INPUT_PACKET_INCOHERENT: (
        "editorial review packet input is not coherent"
    ),
    EditorialReviewFindingCode.DECISION_CATALOG_INCOHERENT: (
        "editorial review decision catalog is not coherent"
    ),
    EditorialReviewFindingCode.DECISION_BINDING_MISMATCH: (
        "editorial review decision binding does not match"
    ),
    EditorialReviewFindingCode.RECORD_SET_METADATA_INVALID: (
        "editorial review record set metadata is invalid"
    ),
    EditorialReviewFindingCode.RECORD_SET_BUILD_FAILED: (
        "editorial review record set construction failed"
    ),
}


class EditorialReviewFinding(EditorialReviewModel):
    reason_code: EditorialReviewFindingCode
    message: str = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_static_message(self) -> EditorialReviewFinding:
        if self.message != FINDING_MESSAGES[self.reason_code]:
            raise ValueError("editorial review finding message must be static")
        return self


class EditorialReviewArtifactV0(EditorialReviewModel):
    source_file: str = Field(min_length=1, max_length=200, pattern=RELATIVE_PATH_PATTERN)
    source_sha256: str = Field(pattern=SHA256_PATTERN)
    semantic_sha256: str | None = Field(default=None, pattern=SHA256_PATTERN)

    @field_validator("source_file")
    @classmethod
    def validate_source_file(cls, value: str) -> str:
        return validate_safe_relative_path(value)


class EditorialReviewNormativeSourceV0(EditorialReviewModel):
    source_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    source_version: str = Field(min_length=1, max_length=100)
    content_sha256: str = Field(pattern=SHA256_PATTERN)


class EditorialReviewSourceReferenceV0(EditorialReviewModel):
    source_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    source_version: str = Field(min_length=1, max_length=100)
    locator: str = Field(min_length=1, max_length=500)


class EditorialInterpretationSnapshotV0(EditorialReviewModel):
    schema_version: Literal["afos.editorial-interpretation-snapshot/v0"] = (
        "afos.editorial-interpretation-snapshot/v0"
    )
    editorial_review_contract_version: Literal[EDITORIAL_REVIEW_CONTRACT_VERSION] = (
        EDITORIAL_REVIEW_CONTRACT_VERSION
    )
    interpretation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    interpretation_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    lifecycle_status: Literal[LifecycleStatus.DRAFT]
    authored_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    title: str = Field(min_length=1, max_length=500)
    rationale: str = Field(min_length=1, max_length=4_000)
    source_references: tuple[EditorialReviewSourceReferenceV0, ...] = Field(
        min_length=1, max_length=20
    )
    linked_rule_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    linked_rule_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    linked_rule_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    interpretation_snapshot_sha256: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_snapshot(self) -> EditorialInterpretationSnapshotV0:
        from afos_api.rule_packs.editorial_review_hashes import (
            editorial_interpretation_snapshot_sha256,
        )

        keys = tuple(
            (item.source_id, item.source_version, item.locator)
            for item in self.source_references
        )
        if keys != tuple(sorted(set(keys))):
            raise ValueError("snapshot source references must be unique and ordered")
        if not hmac.compare_digest(
            editorial_interpretation_snapshot_sha256(self),
            self.interpretation_snapshot_sha256,
        ):
            raise ValueError("interpretation snapshot hash mismatch")
        return self


class EditorialReviewPacketV0(EditorialReviewModel):
    schema_version: Literal["afos.editorial-review-packet/v0"] = (
        "afos.editorial-review-packet/v0"
    )
    editorial_review_contract_version: Literal[EDITORIAL_REVIEW_CONTRACT_VERSION] = (
        EDITORIAL_REVIEW_CONTRACT_VERSION
    )
    packet_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    prepared_at: str
    prepared_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    pack_id: Literal[EXPECTED_PACK_ID]
    pack_version: Literal[EXPECTED_PACK_VERSION]
    measure_id: Literal[EXPECTED_MEASURE_ID]
    measure_version: Literal[EXPECTED_MEASURE_VERSION]
    manifest_source_sha256: str = Field(pattern=SHA256_PATTERN)
    draft_pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    artifact_catalog: tuple[EditorialReviewArtifactV0, ...] = Field(
        min_length=EXPECTED_ARTIFACT_COUNT, max_length=EXPECTED_ARTIFACT_COUNT
    )
    normative_sources: tuple[EditorialReviewNormativeSourceV0, ...] = Field(
        min_length=1, max_length=20
    )
    interpretations: tuple[EditorialInterpretationSnapshotV0, ...] = Field(
        min_length=EXPECTED_INTERPRETATION_COUNT,
        max_length=EXPECTED_INTERPRETATION_COUNT,
    )
    packet_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("prepared_at")
    @classmethod
    def validate_prepared_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_packet(self) -> EditorialReviewPacketV0:
        from afos_api.rule_packs.editorial_review_hashes import editorial_review_packet_sha256

        artifact_paths = tuple(item.source_file for item in self.artifact_catalog)
        if artifact_paths != EXPECTED_ARTIFACT_PATHS:
            raise ValueError("packet artifact catalog does not match Piemonte scope")
        artifact_by_path = {item.source_file: item for item in self.artifact_catalog}
        manifest_artifact = artifact_by_path[EXPECTED_MANIFEST_PATH]
        if (
            manifest_artifact.semantic_sha256 is None
            or self.manifest_source_sha256 != manifest_artifact.source_sha256
        ):
            raise ValueError("packet manifest artifact binding is inconsistent")
        rule_artifacts = tuple(artifact_by_path[path] for path in EXPECTED_RULE_PATHS)
        if any(item.semantic_sha256 is None for item in rule_artifacts):
            raise ValueError("packet rule semantic hashes are incomplete")
        if any(
            artifact_by_path[path].semantic_sha256 is not None
            for path in EXPECTED_TEST_PATHS
        ):
            raise ValueError("packet test artifact semantic hashes are inconsistent")
        source_keys = tuple(
            (item.source_id, item.source_version) for item in self.normative_sources
        )
        if source_keys != tuple(sorted(set(source_keys))):
            raise ValueError("packet normative sources must be unique and ordered")
        interpretation_keys = tuple(
            (item.interpretation_id, item.interpretation_version)
            for item in self.interpretations
        )
        if interpretation_keys != EXPECTED_INTERPRETATION_IDENTITIES:
            raise ValueError("packet interpretations do not match Piemonte scope")
        rule_keys = tuple(
            (item.linked_rule_id, item.linked_rule_version)
            for item in self.interpretations
        )
        if rule_keys != EXPECTED_RULE_IDENTITIES:
            raise ValueError("packet linked rules do not match Piemonte scope")
        linked_semantic_hashes = tuple(
            item.linked_rule_semantic_sha256 for item in self.interpretations
        )
        artifact_semantic_hashes = tuple(
            item.semantic_sha256 for item in rule_artifacts
        )
        if (
            len(set(linked_semantic_hashes)) != EXPECTED_INTERPRETATION_COUNT
            or linked_semantic_hashes != artifact_semantic_hashes
        ):
            raise ValueError("packet linked rule semantic hashes are inconsistent")
        for index, item in enumerate(self.interpretations, start=1):
            suffix = f"{index:03d}"
            if not (
                item.interpretation_id.endswith(f".{suffix}")
                and item.linked_rule_id.endswith(f".{suffix}")
            ):
                raise ValueError("interpretation and linked rule suffixes do not match")
        available_sources = set(source_keys)
        if any(
            (reference.source_id, reference.source_version) not in available_sources
            for item in self.interpretations
            for reference in item.source_references
        ):
            raise ValueError("snapshot source is not present in packet source catalog")
        if not hmac.compare_digest(
            editorial_review_packet_sha256(self), self.packet_sha256
        ):
            raise ValueError("editorial review packet hash mismatch")
        return self


class EditorialReviewDecisionV0(EditorialReviewModel):
    schema_version: Literal["afos.editorial-review-decision/v0"] = (
        "afos.editorial-review-decision/v0"
    )
    editorial_review_contract_version: Literal[EDITORIAL_REVIEW_CONTRACT_VERSION] = (
        EDITORIAL_REVIEW_CONTRACT_VERSION
    )
    packet_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    packet_sha256: str = Field(pattern=SHA256_PATTERN)
    interpretation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    interpretation_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    interpretation_snapshot_sha256: str = Field(pattern=SHA256_PATTERN)
    reviewer_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    decision: EditorialReviewDecision
    reviewed_at: str
    decision_record_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    rationale_reference_id: str | None = Field(
        default=None, pattern=IDENTIFIER_PATTERN, max_length=100
    )
    decision_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("reviewed_at")
    @classmethod
    def validate_reviewed_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_decision_hash(self) -> EditorialReviewDecisionV0:
        from afos_api.rule_packs.editorial_review_hashes import (
            editorial_review_decision_sha256,
        )

        if not hmac.compare_digest(
            editorial_review_decision_sha256(self), self.decision_sha256
        ):
            raise ValueError("editorial review decision hash mismatch")
        return self


class EditorialReviewRecordSetV0(EditorialReviewModel):
    schema_version: Literal["afos.editorial-review-record-set/v0"] = (
        "afos.editorial-review-record-set/v0"
    )
    editorial_review_contract_version: Literal[EDITORIAL_REVIEW_CONTRACT_VERSION] = (
        EDITORIAL_REVIEW_CONTRACT_VERSION
    )
    record_set_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    recorded_at: str
    recorded_by: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    packet: EditorialReviewPacketV0
    decisions: tuple[EditorialReviewDecisionV0, ...] = Field(
        min_length=EXPECTED_INTERPRETATION_COUNT,
        max_length=EXPECTED_INTERPRETATION_COUNT,
    )
    approve_count: int = Field(ge=0, le=EXPECTED_INTERPRETATION_COUNT)
    reject_count: int = Field(ge=0, le=EXPECTED_INTERPRETATION_COUNT)
    all_approved: bool
    record_set_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("recorded_at")
    @classmethod
    def validate_recorded_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_record_set(self) -> EditorialReviewRecordSetV0:
        from afos_api.rule_packs.editorial_review_hashes import (
            editorial_review_record_set_sha256,
        )

        decision_keys = tuple(
            (item.interpretation_id, item.interpretation_version)
            for item in self.decisions
        )
        if decision_keys != tuple(sorted(set(decision_keys))):
            raise ValueError("editorial review decisions must be unique and ordered")
        record_ids = tuple(item.decision_record_id for item in self.decisions)
        if len(set(record_ids)) != EXPECTED_INTERPRETATION_COUNT:
            raise ValueError("editorial decision record identifiers must be unique")
        snapshots = {
            (item.interpretation_id, item.interpretation_version): item
            for item in self.packet.interpretations
        }
        if set(decision_keys) != set(snapshots):
            raise ValueError("editorial decisions must cover every packet snapshot")
        for decision in self.decisions:
            snapshot = snapshots[(decision.interpretation_id, decision.interpretation_version)]
            if (
                decision.packet_id != self.packet.packet_id
                or decision.packet_sha256 != self.packet.packet_sha256
                or decision.interpretation_snapshot_sha256
                != snapshot.interpretation_snapshot_sha256
                or decision.reviewer_id == snapshot.authored_by
            ):
                raise ValueError("editorial decision binding does not match packet")
        approve_count = sum(
            item.decision is EditorialReviewDecision.APPROVE for item in self.decisions
        )
        reject_count = EXPECTED_INTERPRETATION_COUNT - approve_count
        if (
            self.approve_count != approve_count
            or self.reject_count != reject_count
            or self.all_approved != (approve_count == EXPECTED_INTERPRETATION_COUNT)
        ):
            raise ValueError("editorial review decision counters are inconsistent")
        prepared_at = _utc(self.packet.prepared_at)
        recorded_at = _utc(self.recorded_at)
        if recorded_at < prepared_at or any(
            _utc(item.reviewed_at) < prepared_at
            or _utc(item.reviewed_at) > recorded_at
            for item in self.decisions
        ):
            raise ValueError("editorial review timestamps are inconsistent")
        if not hmac.compare_digest(
            editorial_review_record_set_sha256(self), self.record_set_sha256
        ):
            raise ValueError("editorial review record set hash mismatch")
        return self


class EditorialReviewPacketOutcome(EditorialReviewModel):
    status: EditorialReviewOutcomeStatus
    packet: EditorialReviewPacketV0 | None
    blocking_findings: tuple[EditorialReviewFinding, ...] = Field(max_length=10)

    @model_validator(mode="after")
    def validate_outcome(self) -> EditorialReviewPacketOutcome:
        _validate_findings(self.blocking_findings)
        completed = self.status is EditorialReviewOutcomeStatus.COMPLETED
        if completed != (self.packet is not None and not self.blocking_findings):
            raise ValueError("editorial review packet outcome state is inconsistent")
        if not completed and (self.packet is not None or not self.blocking_findings):
            raise ValueError("blocked packet outcome cannot expose a packet")
        return self


class EditorialReviewRecordSetOutcome(EditorialReviewModel):
    status: EditorialReviewOutcomeStatus
    record_set: EditorialReviewRecordSetV0 | None
    blocking_findings: tuple[EditorialReviewFinding, ...] = Field(max_length=10)

    @model_validator(mode="after")
    def validate_outcome(self) -> EditorialReviewRecordSetOutcome:
        _validate_findings(self.blocking_findings)
        completed = self.status is EditorialReviewOutcomeStatus.COMPLETED
        if completed != (self.record_set is not None and not self.blocking_findings):
            raise ValueError("editorial review record set outcome state is inconsistent")
        if not completed and (self.record_set is not None or not self.blocking_findings):
            raise ValueError("blocked record set outcome cannot expose a record set")
        return self


def _validate_findings(findings: tuple[EditorialReviewFinding, ...]) -> None:
    keys = tuple(item.reason_code.value for item in findings)
    if keys != tuple(sorted(set(keys))):
        raise ValueError("editorial review findings must be unique and ordered")


def _utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
