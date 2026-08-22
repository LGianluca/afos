from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from pydantic import BaseModel

from app.api.models.rule_packs import CompiledEditorialRule, DraftRulePackManifest


def evidence_policy_projection(policy: BaseModel) -> dict[str, object]:
    qualifications = policy.model_dump(mode="python")["allowed_qualifications"]
    return {
        "allowed_qualifications": tuple(
            sorted(
                qualifications,
                key=lambda item: (
                    item["source_type"].value,
                    item["extraction_method"].value,
                ),
            )
        )
    }


def canonicalize_semantic_projection(projection: object) -> bytes:
    normalized = _to_json_value(projection)
    return json.dumps(
        normalized,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def semantic_sha256(projection: object) -> str:
    return hashlib.sha256(canonicalize_semantic_projection(projection)).hexdigest()


def editorial_rule_projection(
    *,
    rule: object,
    measure_id: str,
    interpretation_id: str,
    interpretation_version: str,
) -> dict[str, object]:
    if isinstance(rule, BaseModel):
        rule_payload = rule.model_dump(mode="python")
        references = rule_payload.get("normative_references")
        if isinstance(references, tuple):
            rule_payload["normative_references"] = tuple(
                sorted(
                    references,
                    key=lambda item: (
                        item["source_id"],
                        item["source_version"],
                        item["locator"],
                    ),
                )
            )
        for field_name in (
            "requirement_evidence_policy",
            "applicability_evidence_policy",
        ):
            policy = getattr(rule, field_name, None)
            if policy is None:
                rule_payload.pop(field_name, None)
            else:
                rule_payload[field_name] = evidence_policy_projection(policy)
    else:
        rule_payload = rule
    return {
        "measure_id": measure_id,
        "interpretation_id": interpretation_id,
        "interpretation_version": interpretation_version,
        "rule": rule_payload,
    }


def manifest_projection(manifest: DraftRulePackManifest) -> dict[str, object]:
    return {
        "schema_version": manifest.schema_version,
        "pack_id": manifest.pack_id,
        "pack_version": manifest.pack_version,
        "measure_id": manifest.measure_id,
        "measure_version": manifest.measure_version,
        "country": manifest.country,
        "jurisdiction": manifest.jurisdiction,
        "locale": manifest.locale,
        "title": manifest.title,
        "lifecycle_status": manifest.lifecycle_status,
        "binding_level": manifest.binding_level,
        "effective_from": manifest.effective_from,
        "effective_to": manifest.effective_to,
        "measure_owner": manifest.measure_owner,
        "reviewer": manifest.reviewer,
        "normative_sources": tuple(
            sorted(
                manifest.normative_sources,
                key=lambda source: (source.source_id, source.source_version),
            )
        ),
        "interpretations": tuple(
            _interpretation_projection(interpretation)
            for interpretation in sorted(
                manifest.interpretations,
                key=lambda item: (item.interpretation_id, item.interpretation_version),
            )
        ),
        "rule_files": tuple(
            {
                "path": declaration.path,
                "rule_id": declaration.rule_id,
                "rule_version": declaration.rule_version,
            }
            for declaration in sorted(manifest.rule_files, key=lambda item: item.path)
        ),
    }


def pack_projection(
    manifest: DraftRulePackManifest,
    compiled_rules: tuple[CompiledEditorialRule, ...],
) -> dict[str, object]:
    projection = manifest_projection(manifest)
    projection["rules"] = tuple(
        editorial_rule_projection(
            rule=compiled.rule,
            measure_id=compiled.measure_id,
            interpretation_id=compiled.interpretation_id,
            interpretation_version=compiled.interpretation_version,
        )
        for compiled in sorted(
            compiled_rules, key=lambda item: (item.rule.id, item.rule.rule_version)
        )
    )
    return projection


def _interpretation_projection(interpretation: BaseModel) -> dict[str, object]:
    payload = interpretation.model_dump(mode="python")
    payload["source_refs"] = tuple(
        sorted(
            payload["source_refs"],
            key=lambda item: (item["source_id"], item["source_version"], item["locator"]),
        )
    )
    return payload


def _to_json_value(value: object) -> Any:
    if isinstance(value, BaseModel):
        return _to_json_value(value.model_dump(mode="python"))
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            raise TypeError("semantic projection mapping keys must be strings")
        return {key: _to_json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_to_json_value(item) for item in value]
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise TypeError("semantic projection datetimes must include a timezone")
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, float):
        raise TypeError("semantic projection cannot contain floats")
    if value is None or isinstance(value, (str, int, bool)):
        return value
    raise TypeError("semantic projection contains an unsupported value")
