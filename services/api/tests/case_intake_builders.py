from __future__ import annotations

import copy
import json
from collections.abc import Callable
from pathlib import Path

from afos_api.rule_packs.canonical import (
    editorial_rule_projection,
    manifest_projection,
    pack_projection,
    semantic_sha256,
)
from afos_api.rule_packs.case_intake_models import PreEligibilityCaseIntakeV0
from afos_api.rule_packs.models import DraftRulePackValidation
from afos_api.rule_packs.validator import validate_draft_rule_pack

PACK_ROOT = (
    Path(__file__).parents[3]
    / "rule-packs"
    / "it"
    / "piemonte"
    / "voucher-digitalizzazione-pmi-2026"
)


def real_draft() -> DraftRulePackValidation:
    return validate_draft_rule_pack(PACK_ROOT)


def evidence(
    evidence_id: str,
    *,
    document_id: str | None = None,
    document_version: str | None = None,
) -> dict[str, object]:
    if document_id is not None:
        return {
            "evidence_id": evidence_id,
            "source_id": "case-document-source",
            "source_type": "DOCUMENT",
            "document_id": document_id,
            "document_version": document_version,
            "page": 1,
            "locator": None,
            "extraction_method": "DOCUMENT_EXTRACTED",
        }
    return {
        "evidence_id": evidence_id,
        "source_id": "case-human-source",
        "source_type": "HUMAN_DECLARATION",
        "document_id": None,
        "document_version": None,
        "page": None,
        "locator": "declaration-field",
        "extraction_method": "HUMAN_DECLARED",
    }


def observation(
    evidence_id: str,
    *,
    value_type: str = "boolean",
    value: object = True,
    observed_at: str = "2026-08-01T09:00:00Z",
    effective_date: str | None = "2026-10-22",
    document_id: str | None = None,
    document_version: str | None = None,
) -> dict[str, object]:
    return {
        "value": {"type": value_type, "value": value},
        "evidence": evidence(
            evidence_id,
            document_id=document_id,
            document_version=document_version,
        ),
        "observed_at": observed_at,
        "effective_date": effective_date,
        "observation_version": "case-v1",
    }


def document(document_id: str = "document-001", document_version: str = "v1") -> dict[str, object]:
    return {
        "document_id": document_id,
        "document_version": document_version,
        "document_type": "TECHNICAL_OFFER",
        "media_type": "application/pdf",
        "content_sha256": "a" * 64,
        "received_at": "2026-08-01T08:00:00Z",
        "source_label": "customer-upload",
    }


def intake_payload(draft: DraftRulePackValidation | None = None) -> dict[str, object]:
    validated = draft or real_draft()
    assert validated.manifest is not None
    assert validated.report.pack_semantic_sha256 is not None
    return {
        "schema_version": "afos.pre-eligibility-case-intake/v0",
        "case_id": "case-001",
        "applicant_id": "applicant-001",
        "project_id": "project-001",
        "pack_id": validated.manifest.pack_id,
        "pack_version": validated.manifest.pack_version,
        "pack_semantic_sha256": validated.report.pack_semantic_sha256,
        "as_of": "2026-10-22",
        "prepared_at": "2026-08-01T10:00:00Z",
        "prepared_by": "case-worker-001",
        "documents": [],
        "facts": [],
    }


def intake(
    draft: DraftRulePackValidation | None = None,
    **changes: object,
) -> PreEligibilityCaseIntakeV0:
    payload = intake_payload(draft)
    payload.update(copy.deepcopy(changes))
    return PreEligibilityCaseIntakeV0.model_validate_json(json.dumps(payload))


def complete_facts(draft: DraftRulePackValidation) -> list[dict[str, object]]:
    facts = []
    for index, compiled in enumerate(draft.compiled_rules, start=1):
        value_type = (
            "string" if compiled.rule.fact_path == "applicant.eu_enterprise_size" else "boolean"
        )
        value: object = "MICRO" if value_type == "string" else True
        facts.append(
            {
                "path": compiled.rule.fact_path,
                "observations": [
                    observation(f"evidence-{index:03}", value_type=value_type, value=value)
                ],
            }
        )
    return facts


def hash_coherent_draft_mutation(
    draft: DraftRulePackValidation,
    mutate: Callable[[dict[str, object]], None],
) -> DraftRulePackValidation:
    """Mutate a draft payload and coherently recalculate every semantic digest."""
    payload = draft.model_dump(mode="json")
    mutate(payload)
    intermediate = DraftRulePackValidation.model_validate_json(json.dumps(payload))
    assert intermediate.manifest is not None

    semantic_by_path: dict[str, str] = {}
    for compiled in intermediate.compiled_rules:
        semantic_by_path[compiled.source_file] = semantic_sha256(
            editorial_rule_projection(
                rule=compiled.rule,
                measure_id=compiled.measure_id,
                interpretation_id=compiled.interpretation_id,
                interpretation_version=compiled.interpretation_version,
            )
        )
    for compiled_payload in payload["compiled_rules"]:  # type: ignore[union-attr]
        source_file = compiled_payload["source_file"]
        compiled_payload["semantic_sha256"] = semantic_by_path[source_file]
    for digest in payload["report"]["artifact_digests"]:  # type: ignore[index]
        if digest["source_file"] == "manifest.yaml":
            digest["semantic_sha256"] = semantic_sha256(manifest_projection(intermediate.manifest))
        elif digest["source_file"] in semantic_by_path:
            digest["semantic_sha256"] = semantic_by_path[digest["source_file"]]

    rebound = DraftRulePackValidation.model_validate_json(json.dumps(payload))
    assert rebound.manifest is not None
    payload["report"]["pack_semantic_sha256"] = semantic_sha256(  # type: ignore[index]
        pack_projection(rebound.manifest, rebound.compiled_rules)
    )
    return DraftRulePackValidation.model_validate_json(json.dumps(payload))
