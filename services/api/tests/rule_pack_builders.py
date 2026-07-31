from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path


def valid_source() -> dict[str, object]:
    return {
        "source_id": "SOURCE.001",
        "source_version": "1",
        "title": "Official source",
        "source_type": "OFFICIAL_DOCUMENT",
        "official_uri": "https://example.invalid/source.pdf",
        "publication_date": "2026-01-15",
        "retrieved_at": "2026-07-31T10:00:00+02:00",
        "verification_status": "VERIFIED",
        "content_sha256": "a" * 64,
    }


def valid_interpretation() -> dict[str, object]:
    return {
        "interpretation_id": "INT.GEO.001",
        "interpretation_version": "1.0.0",
        "title": "Territorial interpretation",
        "status": "DRAFT",
        "source_refs": [
            {
                "source_id": "SOURCE.001",
                "source_version": "1",
                "locator": "article 1",
            }
        ],
        "rationale": "Documented editorial rationale.",
        "authored_by": "author-id",
        "reviewed_by": None,
        "decision_record_id": None,
    }


def valid_rule() -> dict[str, object]:
    return {
        "schema_version": "afos.rule/v0",
        "id": "IT.PIE.TEST.001",
        "rule_version": "1.0.0",
        "measure_id": "IT.PIE.TEST",
        "interpretation_id": "INT.GEO.001",
        "interpretation_version": "1.0.0",
        "lifecycle_status": "DRAFT",
        "binding_level": "UNVALIDATED",
        "title": "Synthetic territorial rule",
        "fact_path": "operating_unit.region_code",
        "operator": "equals",
        "expected": {"type": "string", "value": "IT-21"},
        "severity": "HARD",
        "applicability": {"mode": "always"},
        "messages": {
            "pass_message": "Requirement satisfied.",
            "fail": "Requirement not satisfied.",
            "unknown": "Information is missing.",
            "not_applicable": "Requirement is not applicable.",
            "conflict": "Evidence conflicts.",
        },
        "normative_references": [
            {
                "source_id": "SOURCE.001",
                "source_version": "1",
                "locator": "article 1",
            }
        ],
        "effective_from": "2026-01-01",
        "effective_to": None,
    }


def valid_manifest(rule_hash: str = "PENDING") -> dict[str, object]:
    return {
        "schema_version": "afos.rule-pack/v0",
        "pack_id": "IT.PIE.TEST",
        "pack_version": "0.1.0",
        "measure_id": "IT.PIE.TEST",
        "measure_version": "PENDING",
        "country": "IT",
        "jurisdiction": "IT-21",
        "locale": "it-IT",
        "title": "Synthetic draft pack",
        "lifecycle_status": "DRAFT",
        "binding_level": "UNVALIDATED",
        "effective_from": None,
        "effective_to": None,
        "measure_owner": "owner-id",
        "reviewer": None,
        "normative_sources": [valid_source()],
        "interpretations": [valid_interpretation()],
        "rule_files": [
            {
                "path": "rules/RULE-001.yaml",
                "rule_id": "IT.PIE.TEST.001",
                "rule_version": "1.0.0",
                "source_sha256": rule_hash,
            }
        ],
        "test_vector_files": [],
    }


def approved_interpretation() -> dict[str, object]:
    interpretation = valid_interpretation()
    interpretation.update(
        status="APPROVED",
        reviewed_by="reviewer-id",
        decision_record_id="decision-id",
    )
    return interpretation


def valid_evidence(evidence_id: str = "ev-001") -> dict[str, object]:
    return {
        "evidence_id": evidence_id,
        "source_id": "synthetic-test-source",
        "source_type": "HUMAN_DECLARATION",
        "document_id": None,
        "document_version": None,
        "page": None,
        "locator": "test-vector",
        "extraction_method": "HUMAN_DECLARED",
    }


def valid_rule_test_case(
    test_case_id: str = "GEO-001-pass",
    *,
    evidence_id: str = "ev-001",
) -> dict[str, object]:
    return {
        "test_case_id": test_case_id,
        "rule_id": "IT.PIE.TEST.001",
        "rule_version": "1.0.0",
        "evaluation_context": {
            "evaluation_id": test_case_id,
            "as_of": "2026-07-31",
        },
        "facts": {
            "facts": [
                {
                    "path": "operating_unit.region_code",
                    "observations": [
                        {
                            "value": {"type": "string", "value": "IT-21"},
                            "evidence": valid_evidence(evidence_id),
                            "observed_at": "2026-07-30T10:00:00Z",
                            "effective_date": None,
                            "observation_version": "test-v1",
                        }
                    ],
                }
            ]
        },
        "expected_result": {
            "evaluation_id": test_case_id,
            "rule_id": "IT.PIE.TEST.001",
            "rule_version": "1.0.0",
            "state": "PASS",
            "reason_code": "PREDICATE_SATISFIED",
            "evaluation_stage": "REQUIREMENT",
            "severity": "HARD",
            "message": "Requirement satisfied.",
            "observed": {"type": "string", "value": "IT-21"},
            "expected": {"type": "string", "value": "IT-21"},
            "applicability_evidence_ids": [],
            "used_evidence_ids": [evidence_id],
            "conflicting_evidence_ids": [],
            "normative_references": [
                {
                    "source_id": "SOURCE.001",
                    "source_version": "1",
                    "locator": "article 1",
                }
            ],
            "as_of": "2026-07-31",
        },
    }


def valid_rule_test_suite(
    cases: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "schema_version": "afos.rule-test-suite/v0",
        "suite_id": "GEO-001-rules",
        "pack_id": "IT.PIE.TEST",
        "pack_version": "0.1.0",
        "cases": cases if cases is not None else [valid_rule_test_case()],
    }


def valid_aggregate_test_case(
    test_case_id: str = "aggregate-positive",
) -> dict[str, object]:
    return {
        "test_case_id": test_case_id,
        "evaluation_context": {
            "evaluation_id": test_case_id,
            "as_of": "2026-07-31",
        },
        "facts": {"facts": []},
        "expected_result": {
            "evaluation_id": test_case_id,
            "as_of": "2026-07-31",
            "aggregate_state": "ELIGIBLE",
            "aggregate_reason_code": "ALL_APPLICABLE_RULES_PASSED",
            "total_rules": 1,
            "counts": {
                "passed": 1,
                "failed": 0,
                "unknown": 0,
                "not_applicable": 0,
                "conflict": 0,
            },
            "evaluated_rule_ids": ["IT.PIE.TEST.001"],
            "blocking_rule_ids": [],
            "unknown_rule_ids": [],
            "conflicting_rule_ids": [],
            "applicable_rule_ids": ["IT.PIE.TEST.001"],
        },
    }


def valid_aggregate_test_suite() -> dict[str, object]:
    return {
        "schema_version": "afos.aggregate-test-suite/v0",
        "suite_id": "pack-aggregate",
        "pack_id": "IT.PIE.TEST",
        "pack_version": "0.1.0",
        "cases": [valid_aggregate_test_case()],
    }


def encode_yaml_compatible(payload: object) -> bytes:
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def write_pack(
    root: Path,
    *,
    manifest_changes: dict[str, object] | None = None,
    rule_changes: dict[str, object] | None = None,
    test_vectors: dict[str, bytes] | None = None,
) -> Path:
    root.mkdir()
    (root / "rules").mkdir()
    rule = valid_rule()
    if rule_changes:
        rule.update(copy.deepcopy(rule_changes))
    rule_bytes = encode_yaml_compatible(rule)
    (root / "rules" / "RULE-001.yaml").write_bytes(rule_bytes)
    manifest = valid_manifest(hashlib.sha256(rule_bytes).hexdigest())
    if test_vectors:
        (root / "tests").mkdir()
        declarations = []
        for name, content in sorted(test_vectors.items()):
            (root / "tests" / name).write_bytes(content)
            declarations.append(
                {
                    "path": f"tests/{name}",
                    "source_sha256": hashlib.sha256(content).hexdigest(),
                }
            )
        manifest["test_vector_files"] = declarations
    if manifest_changes:
        manifest.update(copy.deepcopy(manifest_changes))
    (root / "manifest.yaml").write_bytes(encode_yaml_compatible(manifest))
    return root
