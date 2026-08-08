from __future__ import annotations

import copy
import hashlib
from datetime import UTC, datetime

import pytest
from rule_pack_builders import valid_interpretation, valid_manifest, valid_rule, valid_source

from afos_api.rule_packs.canonical import (
    canonicalize_semantic_projection,
    editorial_rule_projection,
    manifest_projection,
    semantic_sha256,
)
from afos_api.rule_packs.loader import parse_editorial_yaml
from afos_api.rule_packs.models import DraftRulePackManifest, EditorialRule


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
