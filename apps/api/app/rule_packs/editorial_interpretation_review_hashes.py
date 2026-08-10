from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from app.models.editorial_interpretation_review import PACKET_SCHEMA_VERSION
from app.rule_packs.canonical import canonicalize_semantic_projection

if TYPE_CHECKING:
    from app.models.editorial_interpretation_review import (
        EditorialInterpretationReviewDecisionV1,
        EditorialInterpretationReviewPacketV1,
        EditorialInterpretationReviewRecordSetV1,
        EditorialInterpretationReviewSnapshotV1,
    )

HASH_CONTRACT = "afos.sha256/v0"


def _digest(*, artifact_type: str, schema_version: str, payload: object) -> str:
    envelope = {
        "hash_contract": HASH_CONTRACT,
        "artifact_type": artifact_type,
        "schema_version": schema_version,
        "payload": payload,
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def editorial_interpretation_snapshot_projection(**values: object) -> dict[str, object]:
    return {
        "interpretation_id": values["interpretation_id"],
        "interpretation_version": values["interpretation_version"],
        "lifecycle_status": values["lifecycle_status"],
        "authored_by": values["authored_by"],
        "title": values["title"],
        "rationale": values["rationale"],
        "source_references": values["source_references"],
    }


def editorial_interpretation_snapshot_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="editorial-interpretation-snapshot",
        schema_version=PACKET_SCHEMA_VERSION,
        payload=editorial_interpretation_snapshot_projection(**values),
    )


def editorial_interpretation_snapshot_sha256(
    snapshot: EditorialInterpretationReviewSnapshotV1,
) -> str:
    return editorial_interpretation_snapshot_record_sha256(
        **snapshot.model_dump(mode="python", exclude={"interpretation_snapshot_sha256"})
    )


def editorial_interpretation_review_packet_projection(
    **values: object,
) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "packet_id": values["packet_id"],
        "prepared_at": values["prepared_at"],
        "prepared_by": values["prepared_by"],
        "pack_id": values["pack_id"],
        "pack_version": values["pack_version"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "manifest_source_sha256": values["manifest_source_sha256"],
        "pack_semantic_sha256": values["pack_semantic_sha256"],
        "normative_sources": values["normative_sources"],
        "interpretations": values["interpretations"],
    }


def editorial_interpretation_review_packet_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="editorial-interpretation-review-packet",
        schema_version=str(values["schema_version"]),
        payload=editorial_interpretation_review_packet_projection(**values),
    )


def editorial_interpretation_review_packet_sha256(
    packet: EditorialInterpretationReviewPacketV1,
) -> str:
    return editorial_interpretation_review_packet_record_sha256(
        **packet.model_dump(mode="python", exclude={"packet_sha256"})
    )


def editorial_interpretation_review_decision_projection(
    **values: object,
) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "packet_id": values["packet_id"],
        "packet_sha256": values["packet_sha256"],
        "interpretation_id": values["interpretation_id"],
        "interpretation_version": values["interpretation_version"],
        "interpretation_snapshot_sha256": values["interpretation_snapshot_sha256"],
        "reviewer_actor_kind": values["reviewer_actor_kind"],
        "reviewer_id": values["reviewer_id"],
        "reviewer_platform": values["reviewer_platform"],
        "reviewer_model_id": values["reviewer_model_id"],
        "reviewed_at": values["reviewed_at"],
        "outcome": values["outcome"],
        "rationale": values["rationale"],
    }


def editorial_interpretation_review_decision_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="editorial-interpretation-review-decision",
        schema_version=str(values["schema_version"]),
        payload=editorial_interpretation_review_decision_projection(**values),
    )


def editorial_interpretation_review_decision_sha256(
    decision: EditorialInterpretationReviewDecisionV1,
) -> str:
    return editorial_interpretation_review_decision_record_sha256(
        **decision.model_dump(mode="python", exclude={"decision_sha256"})
    )


def editorial_interpretation_review_record_set_projection(
    **values: object,
) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "record_set_id": values["record_set_id"],
        "recorded_at": values["recorded_at"],
        "recorded_by": values["recorded_by"],
        "status": values["status"],
        "packet": values["packet"],
        "decisions": values["decisions"],
        "approved_count": values["approved_count"],
        "changes_requested_count": values["changes_requested_count"],
        "rejected_count": values["rejected_count"],
    }


def editorial_interpretation_review_record_set_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="editorial-interpretation-review-record-set",
        schema_version=str(values["schema_version"]),
        payload=editorial_interpretation_review_record_set_projection(**values),
    )


def editorial_interpretation_review_record_set_sha256(
    record_set: EditorialInterpretationReviewRecordSetV1,
) -> str:
    return editorial_interpretation_review_record_set_record_sha256(
        **record_set.model_dump(mode="python", exclude={"record_set_sha256"})
    )
