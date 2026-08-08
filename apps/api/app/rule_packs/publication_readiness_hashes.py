from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from afos_api.rule_packs.canonical import canonicalize_semantic_projection

if TYPE_CHECKING:
    from afos_api.rule_packs.loader import LoadedEditorialDocument
    from afos_api.rule_packs.publication_readiness_models import (
        PublicationReadinessBundleV0,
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


def draft_artifact_source_catalog_projection(
    documents: tuple[LoadedEditorialDocument, ...],
) -> tuple[dict[str, str], ...]:
    return tuple(
        {
            "source_file": document.source_file,
            "source_sha256": document.source_sha256,
        }
        for document in sorted(documents, key=lambda item: item.source_file)
    )


def draft_artifact_source_catalog_sha256(
    documents: tuple[LoadedEditorialDocument, ...],
) -> str:
    return _digest(
        artifact_type="draft-artifact-source-catalog",
        schema_version="afos.draft-artifact-source-catalog/v0",
        payload=draft_artifact_source_catalog_projection(documents),
    )


def publication_readiness_bundle_record_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "contract_version": values["contract_version"],
        "pack_id": values["pack_id"],
        "pack_version": values["pack_version"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "manifest_source_sha256": values["manifest_source_sha256"],
        "draft_artifact_source_catalog_sha256": values[
            "draft_artifact_source_catalog_sha256"
        ],
        "draft_pack_semantic_sha256": values["draft_pack_semantic_sha256"],
        "candidate_sha256": values["candidate_sha256"],
        "test_report_sha256": values["test_report_sha256"],
        "test_report_passed": values["test_report_passed"],
        "policy_sha256": values["policy_sha256"],
        "policy_evaluation_sha256": values["policy_evaluation_sha256"],
        "publication_policy_satisfied": values["publication_policy_satisfied"],
        "declared_rule_count": values["declared_rule_count"],
        "declared_suite_count": values["declared_suite_count"],
        "declared_case_count": values["declared_case_count"],
        "official_completed_case_count": values["official_completed_case_count"],
        "official_passed_case_count": values["official_passed_case_count"],
        "official_failed_case_count": values["official_failed_case_count"],
        "official_blocked_case_count": values["official_blocked_case_count"],
        "official_direct_coverage_basis_points": values[
            "official_direct_coverage_basis_points"
        ],
        "official_execution_coverage_basis_points": values[
            "official_execution_coverage_basis_points"
        ],
        "warning_summary": values["warning_summary"],
        "source_reference_catalog": values["source_reference_catalog"],
        "interpretation_review_catalog": values["interpretation_review_catalog"],
        "human_review_checklist": values["human_review_checklist"],
        "status": values["status"],
        "findings": values["findings"],
    }


def publication_readiness_bundle_projection(
    bundle: PublicationReadinessBundleV0,
) -> dict[str, object]:
    values = bundle.model_dump(mode="python", exclude={"readiness_bundle_sha256"})
    return publication_readiness_bundle_record_projection(**values)


def publication_readiness_bundle_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="publication-readiness-bundle",
        schema_version=str(values["schema_version"]),
        payload=publication_readiness_bundle_record_projection(**values),
    )


def publication_readiness_bundle_sha256(bundle: PublicationReadinessBundleV0) -> str:
    return _digest(
        artifact_type="publication-readiness-bundle",
        schema_version=bundle.schema_version,
        payload=publication_readiness_bundle_projection(bundle),
    )
