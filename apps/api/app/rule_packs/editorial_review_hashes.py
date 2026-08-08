from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from afos_api.rule_packs.canonical import canonicalize_semantic_projection

if TYPE_CHECKING:
    from afos_api.rule_packs.editorial_review_models import (
        EditorialInterpretationSnapshotV0,
        EditorialReviewDecisionV0,
        EditorialReviewPacketV0,
        EditorialReviewRecordSetV0,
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
        "schema_version": values["schema_version"],
        "editorial_review_contract_version": values[
            "editorial_review_contract_version"
        ],
        "interpretation_id": values["interpretation_id"],
        "interpretation_version": values["interpretation_version"],
        "lifecycle_status": values["lifecycle_status"],
        "authored_by": values["authored_by"],
        "title": values["title"],
        "rationale": values["rationale"],
        "source_references": values["source_references"],
        "linked_rule_id": values["linked_rule_id"],
        "linked_rule_version": values["linked_rule_version"],
        "linked_rule_semantic_sha256": values["linked_rule_semantic_sha256"],
    }


def editorial_interpretation_snapshot_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="editorial-review-interpretation-snapshot",
        schema_version=str(values["schema_version"]),
        payload=editorial_interpretation_snapshot_projection(**values),
    )


def editorial_interpretation_snapshot_sha256(
    snapshot: EditorialInterpretationSnapshotV0,
) -> str:
    values = snapshot.model_dump(
        mode="python", exclude={"interpretation_snapshot_sha256"}
    )
    return editorial_interpretation_snapshot_record_sha256(**values)


def editorial_review_packet_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "editorial_review_contract_version": values[
            "editorial_review_contract_version"
        ],
        "packet_id": values["packet_id"],
        "prepared_at": values["prepared_at"],
        "prepared_by": values["prepared_by"],
        "pack_id": values["pack_id"],
        "pack_version": values["pack_version"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "manifest_source_sha256": values["manifest_source_sha256"],
        "draft_pack_semantic_sha256": values["draft_pack_semantic_sha256"],
        "artifact_catalog": values["artifact_catalog"],
        "normative_sources": values["normative_sources"],
        "interpretations": values["interpretations"],
    }


def editorial_review_packet_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="editorial-review-packet",
        schema_version=str(values["schema_version"]),
        payload=editorial_review_packet_projection(**values),
    )


def editorial_review_packet_sha256(packet: EditorialReviewPacketV0) -> str:
    values = packet.model_dump(mode="python", exclude={"packet_sha256"})
    return editorial_review_packet_record_sha256(**values)


def editorial_review_decision_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "editorial_review_contract_version": values[
            "editorial_review_contract_version"
        ],
        "packet_id": values["packet_id"],
        "packet_sha256": values["packet_sha256"],
        "interpretation_id": values["interpretation_id"],
        "interpretation_version": values["interpretation_version"],
        "interpretation_snapshot_sha256": values[
            "interpretation_snapshot_sha256"
        ],
        "reviewer_id": values["reviewer_id"],
        "decision": values["decision"],
        "reviewed_at": values["reviewed_at"],
        "decision_record_id": values["decision_record_id"],
        "rationale_reference_id": values["rationale_reference_id"],
    }


def editorial_review_decision_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="editorial-review-decision",
        schema_version=str(values["schema_version"]),
        payload=editorial_review_decision_projection(**values),
    )


def editorial_review_decision_sha256(decision: EditorialReviewDecisionV0) -> str:
    values = decision.model_dump(mode="python", exclude={"decision_sha256"})
    return editorial_review_decision_record_sha256(**values)


def editorial_review_record_set_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "editorial_review_contract_version": values[
            "editorial_review_contract_version"
        ],
        "record_set_id": values["record_set_id"],
        "recorded_at": values["recorded_at"],
        "recorded_by": values["recorded_by"],
        "packet": values["packet"],
        "decisions": values["decisions"],
        "approve_count": values["approve_count"],
        "reject_count": values["reject_count"],
        "all_approved": values["all_approved"],
    }


def editorial_review_record_set_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="editorial-review-record-set",
        schema_version=str(values["schema_version"]),
        payload=editorial_review_record_set_projection(**values),
    )


def editorial_review_record_set_sha256(record_set: EditorialReviewRecordSetV0) -> str:
    values = record_set.model_dump(mode="python", exclude={"record_set_sha256"})
    return editorial_review_record_set_record_sha256(**values)
