from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError
from rule_pack_builders import (
    valid_interpretation,
    valid_manifest,
    valid_rule,
    valid_source,
)

from afos_api.rule_packs.models import (
    DraftRulePackManifest,
    EditorialInterpretation,
    EditorialRule,
    NormativeSource,
)
from afos_api.rules import BindingLevel, LifecycleStatus, Operator


def test_valid_draft_manifest_accepts_placeholders() -> None:
    manifest = DraftRulePackManifest.model_validate(valid_manifest())
    assert manifest.measure_version == "PENDING"
    assert manifest.effective_from is None
    assert isinstance(manifest.rule_files, tuple)


@pytest.mark.parametrize("value", ["", "\t", "x" * 101])
def test_manifest_measure_version_is_non_blank_and_bounded(value: str) -> None:
    payload = valid_manifest()
    payload["measure_version"] = value
    with pytest.raises(ValidationError):
        DraftRulePackManifest.model_validate(payload)


def test_manifest_measure_version_preserves_non_blank_whitespace_at_limit() -> None:
    value = f" {'x' * 98} "
    payload = valid_manifest()
    payload["measure_version"] = value
    assert DraftRulePackManifest.model_validate(payload).measure_version == value


def test_manifest_rejects_extra_fields_and_invalid_semver() -> None:
    payload = valid_manifest()
    payload["unexpected"] = True
    with pytest.raises(ValidationError):
        DraftRulePackManifest.model_validate(payload)
    payload = valid_manifest()
    payload["pack_version"] = "v1"
    with pytest.raises(ValidationError):
        DraftRulePackManifest.model_validate(payload)


def test_manifest_rejects_effective_to_before_effective_from() -> None:
    payload = valid_manifest()
    payload["effective_from"] = "2026-02-01"
    payload["effective_to"] = "2026-01-31"
    with pytest.raises(ValidationError):
        DraftRulePackManifest.model_validate(payload)


def test_non_draft_manifest_requires_effective_from() -> None:
    payload = valid_manifest()
    payload["lifecycle_status"] = "IN_REVIEW"
    with pytest.raises(ValidationError):
        DraftRulePackManifest.model_validate(payload)


def test_normative_source_requires_stable_uppercase_type() -> None:
    for source_type in ("official_document", "OFFICIAL-DOCUMENT", " OFFICIAL_DOCUMENT"):
        payload = valid_source()
        payload["source_type"] = source_type
        with pytest.raises(ValidationError):
            NormativeSource.model_validate(payload)


def test_normative_source_rejects_unsafe_official_uri() -> None:
    for uri in (
        "http://example.invalid/source",
        "https:///source",
        "https://user@example.invalid/source",
        "https://example.invalid/source#fragment",
    ):
        payload = valid_source()
        payload["official_uri"] = uri
        with pytest.raises(ValidationError):
            NormativeSource.model_validate(payload)


def test_normative_source_rejects_invalid_retrieval_metadata() -> None:
    payload = valid_source()
    payload["retrieved_at"] = "2026-07-31T10:00:00"
    with pytest.raises(ValidationError):
        NormativeSource.model_validate(payload)
    payload = valid_source()
    payload["content_sha256"] = "A" * 64
    with pytest.raises(ValidationError):
        NormativeSource.model_validate(payload)


def test_draft_normative_source_accepts_pending_fields() -> None:
    payload = valid_source()
    payload.update(
        official_uri="PENDING",
        publication_date=None,
        retrieved_at=None,
        verification_status="PENDING",
        content_sha256="PENDING",
    )
    source = NormativeSource.model_validate(payload)
    assert source.content_sha256 == "PENDING"


def test_approved_interpretation_requires_independent_review_metadata() -> None:
    payload = valid_interpretation()
    payload["status"] = "APPROVED"
    with pytest.raises(ValidationError):
        EditorialInterpretation.model_validate(payload)
    payload = valid_interpretation()
    payload.update(
        status="APPROVED",
        reviewed_by="author-id",
        decision_record_id="decision-id",
    )
    with pytest.raises(ValidationError):
        EditorialInterpretation.model_validate(payload)


def test_interpretation_rejects_duplicate_source_refs() -> None:
    payload = valid_interpretation()
    payload["source_refs"] = payload["source_refs"] * 2  # type: ignore[operator]
    with pytest.raises(ValidationError):
        EditorialInterpretation.model_validate(payload)


def test_interpretation_without_sources_is_rejected() -> None:
    payload = valid_interpretation()
    payload["source_refs"] = []
    with pytest.raises(ValidationError):
        EditorialInterpretation.model_validate(payload)


def test_rule_requires_interpretation_identity_and_version() -> None:
    payload = valid_rule()
    del payload["interpretation_id"]
    with pytest.raises(ValidationError):
        EditorialRule.model_validate(payload)


def test_typed_value_requires_exact_discriminator() -> None:
    payload = valid_rule()
    payload["expected"] = {"value": "IT-21"}
    with pytest.raises(ValidationError):
        EditorialRule.model_validate(payload)


def test_decimal_rejects_float_exponent_and_non_finite() -> None:
    for value in (1.5, "1e3", "NaN"):
        payload = valid_rule()
        payload["expected"] = {"type": "decimal", "value": value}
        with pytest.raises(ValidationError):
            EditorialRule.model_validate(payload)


def test_in_operator_requires_non_empty_homogeneous_values() -> None:
    payload = valid_rule()
    payload["operator"] = "in"
    payload["expected"] = []
    with pytest.raises(ValidationError):
        EditorialRule.model_validate(payload).to_engine()
    payload["expected"] = [
        {"type": "string", "value": "one"},
        {"type": "integer", "value": 2},
    ]
    with pytest.raises(ValidationError):
        EditorialRule.model_validate(payload).to_engine()


def test_rule_requires_all_engine_messages() -> None:
    payload = valid_rule()
    messages = copy.deepcopy(payload["messages"])
    assert isinstance(messages, dict)
    del messages["conflict"]
    payload["messages"] = messages
    with pytest.raises(ValidationError):
        EditorialRule.model_validate(payload)


def test_rule_without_normative_references_is_rejected() -> None:
    payload = valid_rule()
    payload["normative_references"] = []
    with pytest.raises(ValidationError):
        EditorialRule.model_validate(payload)


def test_rule_with_duplicate_normative_reference_is_rejected() -> None:
    payload = valid_rule()
    payload["normative_references"] *= 2  # type: ignore[operator]
    with pytest.raises(ValidationError):
        EditorialRule.model_validate(payload)


def test_editorial_rule_converts_explicitly_to_strict_rule() -> None:
    rule = EditorialRule.model_validate(valid_rule()).to_engine()
    assert rule.lifecycle_status is LifecycleStatus.DRAFT
    assert rule.binding_level is BindingLevel.UNVALIDATED
    assert rule.operator is Operator.EQUALS
    assert isinstance(rule.normative_references, tuple)
    assert not rule.is_executable
