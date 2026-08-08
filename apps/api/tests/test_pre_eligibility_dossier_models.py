from __future__ import annotations

from datetime import timedelta

import pytest
from pre_eligibility_dossier_builders import completed_dossier, dossier_values
from pydantic import ValidationError

from afos_api.rule_packs.pre_eligibility_dossier_hashes import (
    pre_eligibility_dossier_record_sha256,
)
from afos_api.rule_packs.pre_eligibility_dossier_models import (
    DossierScopeAndLimitations,
    EvidenceInventoryItem,
    PreEligibilityDossier,
    PreEligibilityDossierFinding,
    PreEligibilityDossierOutcome,
    PreEligibilityDossierReasonCode,
    PreEligibilityDossierStatus,
)
from afos_api.rules.models import AggregateState, ExtractionMethod, SourceType


def assert_hash_coherent_rejected(dossier, **changes):
    values = {**dossier_values(dossier), **changes}
    digest = pre_eligibility_dossier_record_sha256(**values)
    with pytest.raises(ValidationError):
        PreEligibilityDossier(**values, pre_eligibility_dossier_sha256=digest)


def test_models_are_strict_frozen_and_extra_forbid():
    dossier = completed_dossier()
    with pytest.raises(ValidationError):
        dossier.total_rules = 2
    payload = dossier.model_dump(mode="json")
    payload["unexpected"] = True
    with pytest.raises(ValidationError):
        PreEligibilityDossier.model_validate(payload)


def test_public_collections_require_builtin_tuples():
    dossier = completed_dossier()
    payload = dossier.model_dump(mode="python")
    payload["requirements"] = list(dossier.requirements)
    with pytest.raises(ValidationError):
        PreEligibilityDossier.model_validate(payload)


def test_counts_actions_and_evidence_inventory_are_coherent_and_minimal():
    unresolved = completed_dossier(value=None)
    assert unresolved.counts.unknown == 1
    assert len(unresolved.actions) == 1
    dossier = completed_dossier()
    serialized = dossier.model_dump_json()
    for forbidden in ("content", "ocr", "binary"):
        assert f'"{forbidden}"' not in serialized
    assert set(type(dossier.evidence_inventory[0]).model_fields) == {
        "evidence_id",
        "fact_path",
        "source_type",
        "document_id",
        "document_version",
        "extraction_method",
    }


def test_hash_coherent_wrong_dossier_identity_is_rejected():
    assert_hash_coherent_rejected(completed_dossier(), dossier_id="dossier-wrong")


@pytest.mark.parametrize(
    ("value", "wrong_state"),
    [
        ("IT-21", AggregateState.NOT_DETERMINABLE),
        ("IT-99", AggregateState.ELIGIBLE),
        (None, AggregateState.ELIGIBLE),
    ],
)
def test_hash_coherent_incompatible_eligibility_state_is_rejected(value, wrong_state):
    assert_hash_coherent_rejected(completed_dossier(value=value), eligibility_state=wrong_state)


def test_hash_coherent_semantic_pack_divergence_is_rejected():
    assert_hash_coherent_rejected(completed_dossier(), pack_semantic_sha256="0" * 64)


@pytest.mark.parametrize("field", ["measure_id", "measure_version", "as_of", "pack_version"])
def test_hash_coherent_scope_divergence_is_rejected(field):
    dossier = completed_dossier()
    scope_values = dict(dossier.scope_and_limitations.__dict__)
    scope_values[field] = {
        "as_of": dossier.as_of + timedelta(days=1),
        "pack_version": "9.9.9",
    }.get(field, "changed")
    assert_hash_coherent_rejected(
        dossier, scope_and_limitations=DossierScopeAndLimitations(**scope_values)
    )


def test_hash_coherent_changed_static_scope_is_rejected():
    dossier = completed_dossier()
    scope = DossierScopeAndLimitations.model_construct(
        **{
            **dossier.scope_and_limitations.__dict__,
            "areas_not_modeled": ("invented area",),
        }
    )
    assert_hash_coherent_rejected(dossier, scope_and_limitations=scope)


@pytest.mark.parametrize("period_case", ["future_start", "past_end", "reversed"])
def test_hash_coherent_invalid_effective_period_is_rejected(period_case):
    dossier = completed_dossier()
    changes = {
        "future_start": {"effective_from": dossier.as_of + timedelta(days=1)},
        "past_end": {"effective_to": dossier.as_of - timedelta(days=1)},
        "reversed": {
            "effective_from": dossier.as_of,
            "effective_to": dossier.as_of - timedelta(days=1),
        },
    }[period_case]
    assert_hash_coherent_rejected(dossier, **changes)


def test_duplicate_rule_id_with_different_versions_is_rejected():
    dossier = completed_dossier(rule_count=2)
    second = dossier.requirements[1].model_copy(
        update={"rule_id": dossier.requirements[0].rule_id, "rule_version": "2.0.0"}
    )
    assert_hash_coherent_rejected(dossier, requirements=(dossier.requirements[0], second))


def test_duplicate_and_unreferenced_evidence_are_rejected():
    dossier = completed_dossier()
    original = dossier.evidence_inventory[0]
    duplicate = original.model_copy(update={"fact_path": "other.fact"})
    assert_hash_coherent_rejected(dossier, evidence_inventory=(original, duplicate))
    added = original.model_copy(update={"evidence_id": "unreferenced-evidence"})
    assert_hash_coherent_rejected(dossier, evidence_inventory=(original, added))


def test_missing_substituted_or_uninventoried_evidence_is_rejected():
    dossier = completed_dossier()
    assert_hash_coherent_rejected(dossier, evidence_inventory=())
    substituted = dossier.evidence_inventory[0].model_copy(
        update={"evidence_id": "substituted-evidence"}
    )
    assert_hash_coherent_rejected(dossier, evidence_inventory=(substituted,))
    finding = dossier.requirements[0].model_copy(
        update={"used_evidence_ids": ("missing-evidence",)}
    )
    assert_hash_coherent_rejected(dossier, requirements=(finding,))


@pytest.mark.parametrize(
    ("source_type", "method", "document_id", "document_version"),
    [
        (SourceType.DOCUMENT, ExtractionMethod.HUMAN_DECLARED, "doc", "v1"),
        (SourceType.DOCUMENT, ExtractionMethod.DOCUMENT_EXTRACTED, None, None),
        (SourceType.HUMAN_DECLARATION, ExtractionMethod.HUMAN_DECLARED, "doc", "v1"),
        (SourceType.OFFICIAL_REGISTRY, ExtractionMethod.DOCUMENT_EXTRACTED, None, None),
    ],
)
def test_evidence_source_document_extraction_matrix_is_enforced(
    source_type, method, document_id, document_version
):
    with pytest.raises(ValidationError):
        EvidenceInventoryItem(
            evidence_id="evidence-1",
            fact_path="some.fact",
            source_type=source_type,
            document_id=document_id,
            document_version=document_version,
            extraction_method=method,
        )


def test_missing_fact_paths_must_be_builtin_ordered_and_unique():
    dossier = completed_dossier(value=None)
    for invalid in (("z.fact", "a.fact"), ("a.fact", "a.fact")):
        scope = DossierScopeAndLimitations.model_construct(
            **{
                **dossier.scope_and_limitations.__dict__,
                "missing_fact_paths": invalid,
            }
        )
        assert_hash_coherent_rejected(dossier, scope_and_limitations=scope)
    with pytest.raises(ValidationError):
        DossierScopeAndLimitations(
            **{
                **dossier.scope_and_limitations.__dict__,
                "missing_fact_paths": ["a.fact"],
            }
        )


def test_outcome_state_machine_rejects_contradictions():
    dossier = completed_dossier()
    finding = PreEligibilityDossierFinding(
        reason_code=PreEligibilityDossierReasonCode.INPUT_REVALIDATION_FAILED,
        message="dossier input revalidation failed",
    )
    invalid = (
        {
            "status": PreEligibilityDossierStatus.COMPLETED,
            "dossier": None,
            "blocking_findings": (),
        },
        {
            "status": PreEligibilityDossierStatus.COMPLETED,
            "dossier": dossier,
            "blocking_findings": (finding,),
        },
        {
            "status": PreEligibilityDossierStatus.BLOCKED,
            "dossier": dossier,
            "blocking_findings": (finding,),
        },
        {
            "status": PreEligibilityDossierStatus.BLOCKED,
            "dossier": None,
            "blocking_findings": (),
        },
    )
    for values in invalid:
        with pytest.raises(ValidationError):
            PreEligibilityDossierOutcome(**values)


@pytest.mark.parametrize(
    "available",
    [
        (),
        ("ev-runtime-001", "extra-evidence"),
        ("substituted-evidence",),
        ("z-evidence", "a-evidence"),
        ("ev-runtime-001", "ev-runtime-001"),
    ],
)
def test_hash_coherent_available_evidence_contradictions_are_rejected(available):
    assert_hash_coherent_rejected(completed_dossier(), available_evidence_ids=available)


def test_missing_available_evidence_field_is_rejected():
    payload = completed_dossier().model_dump(mode="json")
    payload.pop("available_evidence_ids")
    with pytest.raises(ValidationError):
        PreEligibilityDossier.model_validate(payload)


def test_101_actions_are_rejected_even_with_recalculated_hash():
    dossier = completed_dossier(rule_count=100, value="IT-99")
    assert len(dossier.actions) == 100
    assert_hash_coherent_rejected(dossier, actions=(*dossier.actions, dossier.actions[-1]))
