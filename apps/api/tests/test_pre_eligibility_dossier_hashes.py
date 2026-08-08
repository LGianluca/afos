from __future__ import annotations

import hmac

import pytest
from pre_eligibility_dossier_builders import (
    completed_dossier,
    dossier_values,
    rebound_dossier,
)

from afos_api.rule_packs.pre_eligibility_dossier_hashes import (
    pre_eligibility_dossier_record_sha256,
    pre_eligibility_dossier_sha256,
)
from afos_api.rule_packs.pre_eligibility_dossier_models import PreEligibilityDossier


def test_golden_hash_and_round_trip_json():
    dossier = completed_dossier()
    assert dossier.dossier_id == (
        "dossier-85161920d322a90cdecbfc8ea77bbdbe6a1c639fd2fa552439e51fb40242fca8"
    )
    assert dossier.pre_eligibility_dossier_sha256 == (
        "6c4b7406cada3fa0ad445878b4556cc412a2e789ee7198bbd35dda27fb0135b2"
    )
    rebound = PreEligibilityDossier.model_validate_json(dossier.model_dump_json())
    assert rebound == dossier
    assert hmac.compare_digest(
        pre_eligibility_dossier_sha256(rebound), rebound.pre_eligibility_dossier_sha256
    )


def test_semantic_change_propagates_to_hash():
    dossier = completed_dossier()
    changed = rebound_dossier(dossier, prepared_at="2026-07-31T10:00:01Z")
    assert changed.pre_eligibility_dossier_sha256 != dossier.pre_eligibility_dossier_sha256


def test_declared_semantic_order_is_hash_sensitive():
    dossier = completed_dossier(rule_count=2)
    values = dossier.model_dump(mode="python")
    values["requirements"] = tuple(reversed(dossier.requirements))
    assert pre_eligibility_dossier_sha256(dossier) != pre_eligibility_dossier_sha256(
        PreEligibilityDossier.model_construct(**values)
    )


@pytest.mark.parametrize(
    "field",
    [
        "applicant_id",
        "project_id",
        "release_id",
        "case_snapshot_sha256",
        "document_catalog_sha256",
    ],
)
def test_complete_case_provenance_is_hash_relevant(field):
    dossier = completed_dossier()
    values = dossier_values(dossier)
    values[field] = "0" * 64 if field.endswith("sha256") else f"changed-{field}"
    assert pre_eligibility_dossier_record_sha256(**values) != (
        dossier.pre_eligibility_dossier_sha256
    )
