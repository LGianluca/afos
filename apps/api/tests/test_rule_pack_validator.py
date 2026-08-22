from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError
from rule_pack_builders import valid_interpretation, valid_manifest, valid_source, write_pack

from app.api.rule_packs import (
    DraftRulePackValidation,
    IssueCode,
    IssueSeverity,
    LoaderLimits,
    validate_draft_rule_pack,
)
from app.rules import EvaluationContext, FactSet, RuleNotExecutableError, evaluate_rule


def issue_codes(result) -> set[IssueCode]:
    return {issue.issue_code for issue in result.report.issues}


def test_valid_draft_pack_is_structural_compiled_and_publication_deferred(
    tmp_path: Path,
) -> None:
    result = validate_draft_rule_pack(write_pack(tmp_path / "pack"))
    assert result.report.is_structurally_valid
    assert len(result.compiled_rules) == 1
    assert result.report.pack_semantic_sha256 is not None
    assert IssueCode.PUBLICATION_GATE_NOT_EVALUATED in issue_codes(result)
    assert IssueCode.TEST_VECTOR_CONTENT_NOT_EVALUATED not in issue_codes(result)
    assert not result.report.publication_gate_evaluated
    assert not result.report.is_publishable
    assert not result.report.is_executable


def test_test_vector_is_opaque_and_warned_when_declared(tmp_path: Path) -> None:
    root = write_pack(
        tmp_path / "pack",
        test_vectors={"opaque.yaml": b"value: !!python/object:builtins.object {}\n"},
    )
    result = validate_draft_rule_pack(root)
    assert result.report.is_structurally_valid
    assert IssueCode.TEST_VECTOR_CONTENT_NOT_EVALUATED in issue_codes(result)
    digest = next(
        item for item in result.report.artifact_digests if item.source_file == "tests/opaque.yaml"
    )
    assert digest.semantic_sha256 is None


def test_non_draft_manifest_is_unsupported_in_draft_boundary(tmp_path: Path) -> None:
    root = write_pack(
        tmp_path / "pack",
        manifest_changes={"lifecycle_status": "IN_REVIEW", "effective_from": "2026-01-01"},
    )
    result = validate_draft_rule_pack(root)
    assert IssueCode.NON_DRAFT_ARTIFACT_UNSUPPORTED in issue_codes(result)
    assert result.compiled_rules == ()


def test_validated_manifest_is_unsupported_in_draft_boundary(tmp_path: Path) -> None:
    root = write_pack(tmp_path / "pack", manifest_changes={"binding_level": "VALIDATED"})
    result = validate_draft_rule_pack(root)
    assert IssueCode.NON_DRAFT_ARTIFACT_UNSUPPORTED in issue_codes(result)
    assert result.compiled_rules == ()


def test_non_draft_rule_is_not_compiled(tmp_path: Path) -> None:
    root = write_pack(tmp_path / "pack", rule_changes={"lifecycle_status": "IN_REVIEW"})
    result = validate_draft_rule_pack(root)
    assert IssueCode.NON_DRAFT_ARTIFACT_UNSUPPORTED in issue_codes(result)
    assert result.compiled_rules == ()


def test_validated_rule_is_not_compiled(tmp_path: Path) -> None:
    root = write_pack(tmp_path / "pack", rule_changes={"binding_level": "VALIDATED"})
    result = validate_draft_rule_pack(root)
    assert IssueCode.NON_DRAFT_ARTIFACT_UNSUPPORTED in issue_codes(result)
    assert result.compiled_rules == ()


def test_compiled_draft_rule_is_not_executable_by_engine(tmp_path: Path) -> None:
    result = validate_draft_rule_pack(write_pack(tmp_path / "pack"))
    compiled = result.compiled_rules[0]
    assert not compiled.rule.is_executable
    with pytest.raises(RuleNotExecutableError):
        evaluate_rule(
            compiled.rule,
            FactSet(facts=()),
            EvaluationContext(as_of=date(2026, 7, 31), evaluation_id="draft-boundary"),
        )


def test_reports_missing_declared_rule_file(tmp_path: Path) -> None:
    manifest = valid_manifest("a" * 64)
    manifest["rule_files"][0]["path"] = "rules/MISSING.yaml"  # type: ignore[index]
    root = write_pack(tmp_path / "pack", manifest_changes=manifest)
    result = validate_draft_rule_pack(root)
    assert IssueCode.FILE_MISSING in issue_codes(result)
    assert IssueCode.FILE_ORPHAN in issue_codes(result)


def test_reports_rule_source_hash_mismatch(tmp_path: Path) -> None:
    manifest = valid_manifest("a" * 64)
    result = validate_draft_rule_pack(write_pack(tmp_path / "pack", manifest_changes=manifest))
    assert IssueCode.SOURCE_HASH_MISMATCH in issue_codes(result)
    assert result.compiled_rules == ()


def test_reports_rule_identity_measure_and_effective_period_mismatch(tmp_path: Path) -> None:
    root = write_pack(
        tmp_path / "pack",
        rule_changes={"id": "IT.PIE.OTHER.001", "measure_id": "IT.PIE.OTHER"},
        manifest_changes={"effective_from": "2026-02-01", "effective_to": "2026-12-31"},
    )
    result = validate_draft_rule_pack(root)
    assert IssueCode.RULE_IDENTITY_MISMATCH in issue_codes(result)
    assert IssueCode.MEASURE_ID_MISMATCH in issue_codes(result)
    assert IssueCode.EFFECTIVE_PERIOD_MISMATCH in issue_codes(result)
    assert result.compiled_rules == ()


def test_reports_missing_or_version_mismatched_interpretation(tmp_path: Path) -> None:
    root = write_pack(tmp_path / "pack", manifest_changes={"interpretations": []})
    result = validate_draft_rule_pack(root)
    assert IssueCode.INTERPRETATION_NOT_FOUND in issue_codes(result)
    assert result.compiled_rules == ()
    interpretation = valid_interpretation()
    interpretation["interpretation_version"] = "2.0.0"
    root = write_pack(
        tmp_path / "version-pack", manifest_changes={"interpretations": [interpretation]}
    )
    result = validate_draft_rule_pack(root)
    assert IssueCode.INTERPRETATION_VERSION_MISMATCH in issue_codes(result)


def test_reports_interpretation_source_not_found(tmp_path: Path) -> None:
    interpretation = valid_interpretation()
    interpretation["source_refs"][0]["source_id"] = "SOURCE.404"  # type: ignore[index]
    root = write_pack(tmp_path / "pack", manifest_changes={"interpretations": [interpretation]})
    result = validate_draft_rule_pack(root)
    assert IssueCode.INTERPRETATION_SOURCE_NOT_FOUND in issue_codes(result)
    assert IssueCode.RULE_SOURCE_NOT_LINKED_BY_INTERPRETATION in issue_codes(result)


def test_missing_normative_source_returns_no_compiled_rules(tmp_path: Path) -> None:
    root = write_pack(tmp_path / "pack", manifest_changes={"normative_sources": []})
    result = validate_draft_rule_pack(root)
    assert IssueCode.INTERPRETATION_SOURCE_NOT_FOUND in issue_codes(result)
    assert IssueCode.SOURCE_REFERENCE_NOT_FOUND in issue_codes(result)
    assert result.compiled_rules == ()


def test_pending_source_and_draft_interpretation_are_warnings(tmp_path: Path) -> None:
    source = valid_source()
    source.update(
        official_uri="PENDING",
        retrieved_at=None,
        verification_status="PENDING",
        content_sha256="PENDING",
    )
    root = write_pack(tmp_path / "pack", manifest_changes={"normative_sources": [source]})
    result = validate_draft_rule_pack(root)
    assert IssueCode.SOURCE_PENDING in issue_codes(result)
    assert IssueCode.INTERPRETATION_NOT_APPROVED in issue_codes(result)
    assert all(
        issue.severity is IssueSeverity.WARNING
        for issue in result.report.issues
        if issue.issue_code in {IssueCode.SOURCE_PENDING, IssueCode.INTERPRETATION_NOT_APPROVED}
    )
    assert result.report.is_structurally_valid
    assert len(result.compiled_rules) == 1


def test_reports_duplicate_source_and_interpretation(tmp_path: Path) -> None:
    source = valid_source()
    interpretation = valid_interpretation()
    root = write_pack(
        tmp_path / "pack",
        manifest_changes={
            "normative_sources": [source, copy.deepcopy(source)],
            "interpretations": [interpretation, copy.deepcopy(interpretation)],
        },
    )
    result = validate_draft_rule_pack(root)
    assert IssueCode.DUPLICATE_SOURCE in issue_codes(result)
    assert IssueCode.DUPLICATE_INTERPRETATION in issue_codes(result)
    assert result.compiled_rules == ()


def test_reports_duplicate_or_case_colliding_declaration(tmp_path: Path) -> None:
    manifest = valid_manifest()
    duplicate = copy.deepcopy(manifest["rule_files"][0])  # type: ignore[index]
    duplicate["path"] = "rules/rule-001.yaml"
    manifest["rule_files"].append(duplicate)  # type: ignore[union-attr]
    root = write_pack(tmp_path / "pack", manifest_changes=manifest)
    result = validate_draft_rule_pack(root)
    assert IssueCode.DUPLICATE_FILE_PATH in issue_codes(result)
    assert result.compiled_rules == ()


def test_report_is_deterministic_and_contains_no_sensitive_leaks(tmp_path: Path) -> None:
    root = write_pack(tmp_path / "pack")
    manifest_path = root / "manifest.yaml"
    manifest_path.write_text("secret_customer_value: [", encoding="utf-8")
    first = validate_draft_rule_pack(root).report
    second = validate_draft_rule_pack(root).report
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    serialized = json.dumps(first.model_dump(mode="json"))
    assert "secret_customer_value" not in serialized
    assert str(tmp_path) not in serialized
    assert "Traceback" not in serialized
    assert first.pack_semantic_sha256 is None


@pytest.mark.parametrize(
    ("declared_path", "expected_code"),
    (
        ("rules/../../secret.yaml", IssueCode.PATH_TRAVERSAL),
        ("rules/%2e%2e/secret.yaml", IssueCode.PATH_INVALID),
        ("C:/secret.yaml", IssueCode.PATH_INVALID),
        ("/secret.yaml", IssueCode.PATH_INVALID),
        ("rules\\secret.yaml", IssueCode.PATH_INVALID),
        ("rules/rulè.yaml", IssueCode.PATH_INVALID),
        ("rules/\x00secret.yaml", IssueCode.PATH_INVALID),
        ("rules/secret.json", IssueCode.FILE_EXTENSION_FORBIDDEN),
        ("tests/secret.yaml", IssueCode.PATH_INVALID),
    ),
)
def test_invalid_declared_rule_path_is_sanitized_end_to_end(
    tmp_path: Path, declared_path: str, expected_code: IssueCode
) -> None:
    manifest = valid_manifest()
    manifest["rule_files"][0]["path"] = declared_path  # type: ignore[index]
    result = validate_draft_rule_pack(write_pack(tmp_path / "pack", manifest_changes=manifest))
    assert expected_code in issue_codes(result)
    serialized = json.dumps(result.report.model_dump(mode="json"), ensure_ascii=False)
    assert declared_path not in serialized
    assert all(issue.source_file == "manifest.yaml" for issue in result.report.issues)


def test_test_vector_declared_under_rules_is_sanitized_end_to_end(tmp_path: Path) -> None:
    manifest = valid_manifest()
    manifest["test_vector_files"] = [{"path": "rules/test.yaml", "source_sha256": "a" * 64}]
    result = validate_draft_rule_pack(write_pack(tmp_path / "pack", manifest_changes=manifest))
    assert IssueCode.PATH_INVALID in issue_codes(result)
    serialized = json.dumps(result.report.model_dump(mode="json"))
    assert "rules/test.yaml" not in serialized


def test_invalid_pack_identity_and_extra_field_are_not_leaked(tmp_path: Path) -> None:
    marker = "SENSITIVE CUSTOMER MARKER"
    root = write_pack(
        tmp_path / "pack",
        manifest_changes={
            "pack_id": marker,
            "pack_version": marker,
            marker: marker,
        },
    )
    report = validate_draft_rule_pack(root).report
    serialized = json.dumps(report.model_dump(mode="json"))
    assert report.pack_id is None
    assert report.pack_version is None
    assert marker not in serialized
    assert any(issue.field_path == "/<extra>" for issue in report.issues)


def test_issue_limit_is_deterministic_and_preserves_publication_warning(
    tmp_path: Path,
) -> None:
    rule_files = valid_manifest("a" * 64)["rule_files"]
    root = write_pack(
        tmp_path / "pack",
        manifest_changes={"rule_files": rule_files},
        test_vectors={"opaque.yaml": b"arbitrary"},
    )
    first = validate_draft_rule_pack(root, limits=LoaderLimits(max_issues=3)).report
    second = validate_draft_rule_pack(root, limits=LoaderLimits(max_issues=3)).report
    assert len(first.issues) == 3
    assert IssueCode.ISSUE_LIMIT_EXCEEDED in {issue.issue_code for issue in first.issues}
    assert IssueCode.PUBLICATION_GATE_NOT_EVALUATED in {issue.issue_code for issue in first.issues}
    assert not first.is_structurally_valid
    assert first.model_dump(mode="json") == second.model_dump(mode="json")


def test_manual_incoherent_draft_validation_is_rejected(tmp_path: Path) -> None:
    valid = validate_draft_rule_pack(write_pack(tmp_path / "valid-pack"))
    invalid = validate_draft_rule_pack(
        write_pack(
            tmp_path / "invalid-pack",
            rule_changes={"measure_id": "IT.PIE.OTHER"},
        )
    )
    with pytest.raises(ValidationError, match="invalid packs cannot expose compiled rules"):
        DraftRulePackValidation(
            report=invalid.report,
            manifest=invalid.manifest,
            compiled_rules=valid.compiled_rules,
        )


def test_validator_compiles_both_qualified_evidence_policies(tmp_path: Path) -> None:
    root = write_pack(
        tmp_path / "pack",
        rule_changes={
            "applicability": {
                "mode": "predicate",
                "fact_path": "company.active",
                "operator": "equals",
                "expected": {"type": "boolean", "value": True},
            },
            "requirement_evidence_policy": {
                "allowed_qualifications": [
                    {"source_type": "DOCUMENT", "extraction_method": "HUMAN_VERIFIED"}
                ]
            },
            "applicability_evidence_policy": {
                "allowed_qualifications": [
                    {
                        "source_type": "OFFICIAL_REGISTRY",
                        "extraction_method": "REGISTRY_IMPORTED",
                    }
                ]
            },
        },
    )
    result = validate_draft_rule_pack(root)
    assert result.report.is_structurally_valid
    rule = result.compiled_rules[0].rule
    assert rule.requirement_evidence_policy is not None
    assert rule.applicability_evidence_policy is not None
    assert rule.requirement_evidence_policy.allowed_qualifications[0].key == (
        "DOCUMENT",
        "HUMAN_VERIFIED",
    )
    assert rule.applicability_evidence_policy.allowed_qualifications[0].key == (
        "OFFICIAL_REGISTRY",
        "REGISTRY_IMPORTED",
    )


def test_validator_rejects_cartesian_policy_shape_without_leaking_input(
    tmp_path: Path,
) -> None:
    marker = "SENSITIVE_POLICY_MARKER"
    root = write_pack(
        tmp_path / "pack",
        rule_changes={
            "requirement_evidence_policy": {
                "allowed_source_types": ["DOCUMENT"],
                "allowed_extraction_methods": ["HUMAN_VERIFIED"],
                marker: marker,
            }
        },
    )
    result = validate_draft_rule_pack(root)
    assert IssueCode.SCHEMA_INVALID in issue_codes(result)
    assert marker not in json.dumps(result.report.model_dump(mode="json"))
