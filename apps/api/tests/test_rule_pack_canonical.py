from __future__ import annotations

import copy
import hashlib
from datetime import UTC, datetime

import pytest
from rule_pack_builders import valid_interpretation, valid_manifest, valid_rule, valid_source

from app.api.models.rule_packs import DraftRulePackManifest, EditorialRule
from app.models.rules import (
    EvidenceQualification,
    ExtractionMethod,
    QualifiedEvidencePolicy,
    SourceType,
)
from app.api.rule_packs.canonical import (
    canonicalize_semantic_projection,
    editorial_rule_projection,
    manifest_projection,
    semantic_sha256,
)
from app.api.rule_packs.loader import parse_editorial_yaml
from app.api.rule_packs.release_hashes import (
    executable_rule_record_sha256,
    rule_pack_release_record_sha256,
)
from app.api.rule_packs.release_hashes import rule_projection as release_rule_projection


def test_source_hash_changes_between_crlf_and_lf() -> None:
    lf = b"title: value\n"
    crlf = b"title: value\r\n"
    assert hashlib.sha256(lf).digest() != hashlib.sha256(crlf).digest()
    assert hashlib.sha256(b"a: 1\n").digest() != hashlib.sha256(b"a: 1 # note\n").digest()


def test_semantic_hash_ignores_crlf_and_lf() -> None:
    lf = parse_editorial_yaml(b"title: value\n", source_file="one.yaml")
    crlf = parse_editorial_yaml(b"title: value\r\n", source_file="two.yaml")
    assert semantic_sha256(lf) == semantic_sha256(crlf)
    first = parse_editorial_yaml(b"outer:\n  value: one\n", source_file="one.yaml")
    second = parse_editorial_yaml(
        b"outer: {value: one} # editorial comment\n", source_file="two.yaml"
    )
    assert semantic_sha256(first) == semantic_sha256(second)


def test_semantic_hash_ignores_mapping_order_and_equivalent_quoting() -> None:
    first = {"a": 1, "b": 2}
    second = {"b": 2, "a": 1}
    assert canonicalize_semantic_projection(first) == canonicalize_semantic_projection(second)
    plain = parse_editorial_yaml(b"title: Example\n", source_file="plain.yaml")
    quoted = parse_editorial_yaml(b'title: "Example"\n', source_file="quoted.yaml")
    assert semantic_sha256(plain) == semantic_sha256(quoted)


def test_semantic_hash_sorts_set_like_registries() -> None:
    first_payload = valid_manifest()
    second_source = valid_source()
    second_source.update(source_id="SOURCE.002", content_sha256="b" * 64)
    second_interpretation = valid_interpretation()
    second_interpretation.update(
        interpretation_id="INT.GEO.002",
        source_refs=[
            {
                "source_id": "SOURCE.002",
                "source_version": "1",
                "locator": "article 2",
            }
        ],
    )
    first_payload["normative_sources"] = [valid_source(), second_source]
    first_payload["interpretations"] = [valid_interpretation(), second_interpretation]
    second_payload = copy.deepcopy(first_payload)
    second_payload["normative_sources"].reverse()  # type: ignore[union-attr]
    second_payload["interpretations"].reverse()  # type: ignore[union-attr]
    first = DraftRulePackManifest.model_validate(first_payload)
    second = DraftRulePackManifest.model_validate(second_payload)
    assert semantic_sha256(manifest_projection(first)) == semantic_sha256(
        manifest_projection(second)
    )


def test_semantic_hash_preserves_ordered_in_values() -> None:
    first_payload = valid_rule()
    first_payload.update(
        operator="in",
        expected=[
            {"type": "string", "value": "one"},
            {"type": "string", "value": "two"},
        ],
    )
    second_payload = copy.deepcopy(first_payload)
    second_payload["expected"].reverse()  # type: ignore[union-attr]
    first = EditorialRule.model_validate(first_payload)
    second = EditorialRule.model_validate(second_payload)
    first_projection = editorial_rule_projection(
        rule=first.to_engine(),
        measure_id=first.measure_id,
        interpretation_id=first.interpretation_id,
        interpretation_version=first.interpretation_version,
    )
    second_projection = editorial_rule_projection(
        rule=second.to_engine(),
        measure_id=second.measure_id,
        interpretation_id=second.interpretation_id,
        interpretation_version=second.interpretation_version,
    )
    assert semantic_sha256(first_projection) != semantic_sha256(second_projection)


def test_semantic_hash_includes_normative_content_hash() -> None:
    first_payload = valid_manifest()
    second_payload = copy.deepcopy(first_payload)
    second_payload["normative_sources"][0]["content_sha256"] = "b" * 64  # type: ignore[index]
    first = DraftRulePackManifest.model_validate(first_payload)
    second = DraftRulePackManifest.model_validate(second_payload)
    assert semantic_sha256(manifest_projection(first)) != semantic_sha256(
        manifest_projection(second)
    )


def test_semantic_hash_excludes_expected_artifact_hashes() -> None:
    first_payload = valid_manifest("a" * 64)
    second_payload = valid_manifest("b" * 64)
    first = DraftRulePackManifest.model_validate(first_payload)
    second = DraftRulePackManifest.model_validate(second_payload)
    assert semantic_sha256(manifest_projection(first)) == semantic_sha256(
        manifest_projection(second)
    )


def test_decimal_semantic_hash_preserves_validated_scale() -> None:
    first_payload = valid_rule()
    first_payload["expected"] = {"type": "decimal", "value": "10.0"}
    second_payload = copy.deepcopy(first_payload)
    second_payload["expected"] = {"type": "decimal", "value": "10.00"}
    first = EditorialRule.model_validate(first_payload).to_engine()
    second = EditorialRule.model_validate(second_payload).to_engine()
    assert semantic_sha256(first) != semantic_sha256(second)


def test_repeated_canonicalization_returns_identical_bytes() -> None:
    projection = {"unicode": "Piemonte", "values": [1, 2, 3]}
    assert canonicalize_semantic_projection(projection) == canonicalize_semantic_projection(
        projection
    )


def test_canonicalization_rejects_non_string_mapping_key() -> None:
    with pytest.raises(TypeError, match="mapping keys"):
        canonicalize_semantic_projection({1: "value"})


def test_canonicalization_rejects_stringified_key_collision() -> None:
    with pytest.raises(TypeError, match="mapping keys"):
        canonicalize_semantic_projection({1: "first", "1": "second"})


def test_canonicalization_rejects_finite_float() -> None:
    with pytest.raises(TypeError, match="floats"):
        canonicalize_semantic_projection({"value": 1.25})


@pytest.mark.parametrize("value", (float("nan"), float("inf"), float("-inf")))
def test_canonicalization_rejects_non_finite_float(value: float) -> None:
    with pytest.raises(TypeError, match="floats"):
        canonicalize_semantic_projection({"value": value})


def test_canonicalization_rejects_naive_datetime() -> None:
    with pytest.raises(TypeError, match="timezone"):
        canonicalize_semantic_projection({"at": datetime(2026, 7, 31, 10, 0)})


def test_canonicalization_serializes_timezone_aware_datetime_deterministically() -> None:
    value = {"at": datetime(2026, 7, 31, 10, 0, tzinfo=UTC)}
    assert canonicalize_semantic_projection(value) == b'{"at":"2026-07-31T10:00:00+00:00"}'


def policy(
    *pairs: tuple[SourceType, ExtractionMethod],
) -> QualifiedEvidencePolicy:
    return QualifiedEvidencePolicy(
        allowed_qualifications=tuple(
            EvidenceQualification(source_type=source, extraction_method=method)
            for source, method in pairs
        )
    )


def rule_with_policy(
    *,
    requirement: QualifiedEvidencePolicy | None = None,
    applicability: QualifiedEvidencePolicy | None = None,
):
    payload = valid_rule()
    if applicability is not None:
        payload["applicability"] = {
            "mode": "predicate",
            "fact_path": "company.active",
            "operator": "equals",
            "expected": {"type": "boolean", "value": True},
        }
    rule = EditorialRule.model_validate(payload).to_engine()
    rule_payload = rule.model_dump()
    rule_payload.update(
        requirement_evidence_policy=requirement,
        applicability_evidence_policy=applicability,
    )
    return type(rule).model_validate(rule_payload)


def editorial_projection_for(rule) -> dict[str, object]:
    return editorial_rule_projection(
        rule=rule,
        measure_id="IT.PIE.TEST",
        interpretation_id="INT.GEO.001",
        interpretation_version="1.0.0",
    )


def test_absent_policy_preserves_legacy_semantic_and_release_preimages() -> None:
    rule = rule_with_policy()
    semantic = editorial_projection_for(rule)
    release = release_rule_projection(rule)
    assert "requirement_evidence_policy" not in semantic["rule"]  # type: ignore[operator]
    assert "applicability_evidence_policy" not in semantic["rule"]  # type: ignore[operator]
    assert "requirement_evidence_policy" not in release
    assert "applicability_evidence_policy" not in release


def test_synthetic_policy_golden_hashes_with_and_without_policy() -> None:
    qualified = policy((SourceType.DOCUMENT, ExtractionMethod.HUMAN_VERIFIED))
    legacy = rule_with_policy()
    with_policy = rule_with_policy(requirement=qualified)
    assert semantic_sha256(editorial_projection_for(legacy)) == (
        "bd44dc1ef843f2dde8ea276e0e48d9207e829b3fb791f211455d1d28473b2c8a"
    )
    assert semantic_sha256(editorial_projection_for(with_policy)) == (
        "427d737b5794e58e76eda101cd190af6af6e291ad6adc8dc0c65f4cfbcb3fc1c"
    )
    assert semantic_sha256(release_rule_projection(legacy)) == (
        "44be8a46a57d839fd7b7e467413209f0ccb0d00d4669c26de49526b34ba62563"
    )
    assert semantic_sha256(release_rule_projection(with_policy)) == (
        "fcf0eb6a16d806cd0b0640d8376ae0493a9f2011e28a102f48da19019f499879"
    )


def test_policy_changes_hashes_and_preserves_equivalent_order() -> None:
    first = policy(
        (SourceType.DOCUMENT, ExtractionMethod.HUMAN_VERIFIED),
        (SourceType.OFFICIAL_REGISTRY, ExtractionMethod.REGISTRY_IMPORTED),
    )
    reversed_policy = policy(
        (SourceType.OFFICIAL_REGISTRY, ExtractionMethod.REGISTRY_IMPORTED),
        (SourceType.DOCUMENT, ExtractionMethod.HUMAN_VERIFIED),
    )
    changed_method = policy(
        (SourceType.DOCUMENT, ExtractionMethod.DOCUMENT_EXTRACTED),
        (SourceType.OFFICIAL_REGISTRY, ExtractionMethod.REGISTRY_IMPORTED),
    )
    changed_source = policy(
        (SourceType.HUMAN_DECLARATION, ExtractionMethod.HUMAN_VERIFIED),
        (SourceType.OFFICIAL_REGISTRY, ExtractionMethod.REGISTRY_IMPORTED),
    )
    baseline = rule_with_policy()
    variants = tuple(
        rule_with_policy(requirement=item)
        for item in (first, reversed_policy, changed_method, changed_source)
    )
    semantic_hashes = tuple(semantic_sha256(editorial_projection_for(item)) for item in variants)
    release_hashes = tuple(semantic_sha256(release_rule_projection(item)) for item in variants)
    assert semantic_hashes[0] == semantic_hashes[1]
    assert release_hashes[0] == release_hashes[1]
    assert len(set((semantic_hashes[0], *semantic_hashes[2:]))) == 3
    assert len(set((release_hashes[0], *release_hashes[2:]))) == 3
    assert semantic_sha256(editorial_projection_for(baseline)) != semantic_hashes[0]
    assert semantic_sha256(release_rule_projection(baseline)) != release_hashes[0]


def test_executable_and_release_hashes_preserve_equivalent_policy_order() -> None:
    first = policy(
        (SourceType.DOCUMENT, ExtractionMethod.HUMAN_VERIFIED),
        (SourceType.OFFICIAL_REGISTRY, ExtractionMethod.REGISTRY_IMPORTED),
    )
    reversed_policy = policy(
        (SourceType.OFFICIAL_REGISTRY, ExtractionMethod.REGISTRY_IMPORTED),
        (SourceType.DOCUMENT, ExtractionMethod.HUMAN_VERIFIED),
    )
    changed = policy(
        (SourceType.DOCUMENT, ExtractionMethod.HUMAN_VERIFIED),
        (SourceType.HUMAN_DECLARATION, ExtractionMethod.HUMAN_DECLARED),
    )

    def executable_digest(evidence_policy: QualifiedEvidencePolicy) -> str:
        rule = rule_with_policy(requirement=evidence_policy)
        return executable_rule_record_sha256(
            rule=rule,
            rule_id=rule.id,
            rule_version=rule.rule_version,
            source_sha256="a" * 64,
            draft_rule_semantic_sha256="b" * 64,
            interpretation_id="INT.GEO.001",
            interpretation_version="1.0.0",
        )

    def release_digest(catalog_sha256: str) -> str:
        return rule_pack_release_record_sha256(
            schema_version="afos.rule-pack-release/v0",
            release_contract_version="0.1.0",
            release_id="release-001",
            released_at="2026-08-11T10:00:00Z",
            released_by="reviewer-001",
            decision_record_id="decision-001",
            candidate_id="candidate-001",
            candidate_sha256="c" * 64,
            draft_pack_semantic_sha256="d" * 64,
            test_run_id="run-001",
            test_report_sha256="e" * 64,
            policy_id="policy-001",
            policy_version="1.0.0",
            policy_sha256="f" * 64,
            policy_evaluation_id="evaluation-001",
            policy_evaluation_sha256="1" * 64,
            approval_record_id="approval-001",
            approval_record_sha256="2" * 64,
            pack_id="pack-001",
            pack_version="1.0.0",
            measure_id="measure-001",
            measure_version="1",
            executable_catalog_sha256=catalog_sha256,
            transitions=(),
        )

    first_executable = executable_digest(first)
    reversed_executable = executable_digest(reversed_policy)
    changed_executable = executable_digest(changed)
    assert first_executable == reversed_executable
    assert first_executable != changed_executable
    assert release_digest(first_executable) == release_digest(reversed_executable)
    assert release_digest(first_executable) != release_digest(changed_executable)


def test_requirement_and_applicability_policy_positions_are_hash_distinct() -> None:
    evidence_policy = policy((SourceType.DOCUMENT, ExtractionMethod.HUMAN_VERIFIED))
    requirement = rule_with_policy(requirement=evidence_policy)
    applicability = rule_with_policy(applicability=evidence_policy)
    assert semantic_sha256(editorial_projection_for(requirement)) != semantic_sha256(
        editorial_projection_for(applicability)
    )
    assert semantic_sha256(release_rule_projection(requirement)) != semantic_sha256(
        release_rule_projection(applicability)
    )
