from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from app.rule_packs.canonical import canonicalize_semantic_projection

if TYPE_CHECKING:
    from app.models.editorial_interpretation_review_application import (
        EditorialInterpretationReviewApplicationPlanV1,
    )

HASH_CONTRACT = "afos.sha256/v0"
APPLICATION_PLAN_ARTIFACT_TYPE = (
    "editorial-interpretation-review-application-plan"
)


def editorial_interpretation_review_application_plan_projection(
    **values: object,
) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "plan_id": values["plan_id"],
        "planned_at": values["planned_at"],
        "planned_by": values["planned_by"],
        "packet_id": values["packet_id"],
        "packet_sha256": values["packet_sha256"],
        "record_set_id": values["record_set_id"],
        "record_set_sha256": values["record_set_sha256"],
        "pack_id": values["pack_id"],
        "current_pack_version": values["current_pack_version"],
        "target_pack_version": values["target_pack_version"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "current_manifest_source_sha256": values[
            "current_manifest_source_sha256"
        ],
        "current_pack_semantic_sha256": values["current_pack_semantic_sha256"],
        "interpretation_count": values["interpretation_count"],
        "changes": values["changes"],
        "status": values["status"],
    }


def editorial_interpretation_review_application_plan_record_sha256(
    **values: object,
) -> str:
    envelope = {
        "hash_contract": HASH_CONTRACT,
        "artifact_type": APPLICATION_PLAN_ARTIFACT_TYPE,
        "schema_version": values["schema_version"],
        "payload": editorial_interpretation_review_application_plan_projection(
            **values
        ),
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def editorial_interpretation_review_application_plan_sha256(
    plan: EditorialInterpretationReviewApplicationPlanV1,
) -> str:
    return editorial_interpretation_review_application_plan_record_sha256(
        **plan.model_dump(mode="python", exclude={"application_plan_sha256"})
    )
