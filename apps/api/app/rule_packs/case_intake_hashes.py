from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from afos_api.rule_packs.canonical import canonicalize_semantic_projection
from afos_api.rule_packs.runtime_evaluation_hashes import fact_set_projection

if TYPE_CHECKING:
    from afos_api.rule_packs.case_intake_models import (
        CaseDocument,
        PreEligibilityCaseSnapshot,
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


def _utc(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise TypeError("canonical datetime requires an explicit timezone")
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def document_catalog_projection(
    documents: tuple[CaseDocument, ...],
) -> dict[str, object]:
    return {
        "documents": tuple(
            {
                "document_id": item.document_id,
                "document_version": item.document_version,
                "document_type": item.document_type,
                "media_type": item.media_type,
                "content_sha256": item.content_sha256,
                "received_at": _utc(item.received_at),
                "source_label": item.source_label,
            }
            for item in sorted(
                documents, key=lambda value: (value.document_id, value.document_version)
            )
        )
    }


def document_catalog_sha256(documents: tuple[CaseDocument, ...]) -> str:
    return _digest(
        artifact_type="case-document-catalog",
        schema_version="afos.case-document-catalog/v0",
        payload=document_catalog_projection(documents),
    )


def case_snapshot_record_projection(**values: object) -> dict[str, object]:
    catalog = values["expected_fact_catalog"]
    return {
        "schema_version": values["schema_version"],
        "contract_version": values["contract_version"],
        "case_id": values["case_id"],
        "applicant_id": values["applicant_id"],
        "project_id": values["project_id"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "pack_id": values["pack_id"],
        "pack_version": values["pack_version"],
        "pack_semantic_sha256": values["pack_semantic_sha256"],
        "pack_effective_from": values["pack_effective_from"],
        "pack_effective_to": values["pack_effective_to"],
        "as_of": values["as_of"],
        "prepared_at": values["prepared_at"],
        "prepared_by": values["prepared_by"],
        "document_catalog": document_catalog_projection(values["document_catalog"]),  # type: ignore[arg-type]
        "facts": fact_set_projection(values["facts"]),  # type: ignore[arg-type]
        "evaluation_context": values["evaluation_context"],
        "expected_fact_catalog": tuple(
            {
                "rule_id": item.rule_id,
                "rule_version": item.rule_version,
                "fact_path": item.fact_path,
                "value_type": item.value_type,
                "fact_roles": item.fact_roles,
            }
            for item in catalog  # type: ignore[union-attr]
        ),
        "present_fact_paths": values["present_fact_paths"],
        "missing_fact_paths": values["missing_fact_paths"],
        "document_catalog_sha256": values["document_catalog_sha256"],
        "fact_set_sha256": values["fact_set_sha256"],
    }


def case_snapshot_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="pre-eligibility-case-snapshot",
        schema_version="afos.pre-eligibility-case-snapshot/v0",
        payload=case_snapshot_record_projection(**values),
    )


def case_snapshot_sha256(snapshot: PreEligibilityCaseSnapshot) -> str:
    return case_snapshot_record_sha256(
        schema_version=snapshot.schema_version,
        contract_version=snapshot.contract_version,
        case_id=snapshot.case_id,
        applicant_id=snapshot.applicant_id,
        project_id=snapshot.project_id,
        measure_id=snapshot.measure_id,
        measure_version=snapshot.measure_version,
        pack_id=snapshot.pack_id,
        pack_version=snapshot.pack_version,
        pack_semantic_sha256=snapshot.pack_semantic_sha256,
        pack_effective_from=snapshot.pack_effective_from,
        pack_effective_to=snapshot.pack_effective_to,
        as_of=snapshot.as_of,
        prepared_at=snapshot.prepared_at,
        prepared_by=snapshot.prepared_by,
        document_catalog=snapshot.document_catalog,
        facts=snapshot.facts,
        evaluation_context=snapshot.evaluation_context,
        expected_fact_catalog=snapshot.expected_fact_catalog,
        present_fact_paths=snapshot.present_fact_paths,
        missing_fact_paths=snapshot.missing_fact_paths,
        document_catalog_sha256=snapshot.document_catalog_sha256,
        fact_set_sha256=snapshot.fact_set_sha256,
    )
