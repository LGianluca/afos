from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from afos_api.rule_packs.canonical import canonicalize_semantic_projection

if TYPE_CHECKING:
    from afos_api.rule_packs.editorial_review_application_models import (
        EditorialReviewApplicationPlanV0,
    )


def editorial_review_application_plan_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "application_contract_version": values["application_contract_version"],
        "source_pack_version": values["source_pack_version"],
        "target_pack_version": values["target_pack_version"],
        "packet_id": values["packet_id"],
        "packet_sha256": values["packet_sha256"],
        "record_set_id": values["record_set_id"],
        "record_set_sha256": values["record_set_sha256"],
        "record_set_input_file_sha256": values["record_set_input_file_sha256"],
        "reviewer_id": values["reviewer_id"],
        "previous_manifest_source_sha256": values[
            "previous_manifest_source_sha256"
        ],
        "applied_manifest_source_sha256": values["applied_manifest_source_sha256"],
        "previous_pack_semantic_sha256": values["previous_pack_semantic_sha256"],
        "applied_pack_semantic_sha256": values["applied_pack_semantic_sha256"],
        "applied_files": values["applied_files"],
    }


def editorial_review_application_plan_record_sha256(**values: object) -> str:
    envelope = {
        "hash_contract": "afos.sha256/v0",
        "artifact_type": "piemonte-editorial-review-application-plan",
        "schema_version": values["schema_version"],
        "payload": editorial_review_application_plan_projection(**values),
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def editorial_review_application_plan_sha256(
    plan: EditorialReviewApplicationPlanV0,
) -> str:
    return editorial_review_application_plan_record_sha256(
        **plan.model_dump(mode="python", exclude={"application_plan_sha256"})
    )
