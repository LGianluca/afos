from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from afos_api.rule_packs.canonical import canonicalize_semantic_projection

if TYPE_CHECKING:
    from afos_api.rule_packs.pre_eligibility_dossier_models import PreEligibilityDossier


def pre_eligibility_dossier_projection(**values: object) -> dict[str, object]:
    fields = (
        "schema_version",
        "contract_version",
        "dossier_id",
        "case_id",
        "applicant_id",
        "project_id",
        "evaluation_id",
        "measure_id",
        "measure_version",
        "pack_id",
        "pack_version",
        "release_id",
        "prepared_at",
        "as_of",
        "effective_from",
        "effective_to",
        "pack_semantic_sha256",
        "draft_pack_semantic_sha256",
        "release_sha256",
        "executable_rule_pack_sha256",
        "fact_set_sha256",
        "case_snapshot_sha256",
        "document_catalog_sha256",
        "runtime_evaluation_sha256",
        "pre_eligibility_evaluation_sha256",
        "eligibility_state",
        "total_rules",
        "counts",
        "blocking_rule_ids",
        "requirements",
        "available_evidence_ids",
        "evidence_inventory",
        "actions",
        "scope_and_limitations",
    )
    return {field: values[field] for field in fields}


def pre_eligibility_dossier_record_sha256(**values: object) -> str:
    envelope = {
        "hash_contract": "afos.sha256/v0",
        "artifact_type": "pre-eligibility-dossier",
        "schema_version": "afos.pre-eligibility-dossier/v0",
        "payload": pre_eligibility_dossier_projection(**values),
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def pre_eligibility_dossier_sha256(dossier: PreEligibilityDossier) -> str:
    return pre_eligibility_dossier_record_sha256(
        **{
            name: getattr(dossier, name)
            for name in type(dossier).model_fields
            if name != "pre_eligibility_dossier_sha256"
        }
    )


def deterministic_dossier_id(*, case_id: str, evaluation_sha256: str) -> str:
    envelope = {
        "hash_contract": "afos.sha256/v0",
        "artifact_type": "pre-eligibility-dossier-identity",
        "case_id": case_id,
        "pre_eligibility_evaluation_sha256": evaluation_sha256,
    }
    return f"dossier-{hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()}"
