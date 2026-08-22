from __future__ import annotations

import hmac
from pathlib import Path

import pytest
from editorial_interpretation_review_application_builders import application_plan_for
from pydantic import ValidationError

from app.models.editorial_interpretation_review_application import (
    EditorialInterpretationReviewApplicationPlanV1,
)
from app.api.rule_packs.editorial_interpretation_review_application_hashes import (
    editorial_interpretation_review_application_plan_projection,
    editorial_interpretation_review_application_plan_record_sha256,
)


def test_plan_round_trip_strict_frozen_and_extra_forbid(tmp_path: Path) -> None:
    plan = application_plan_for(tmp_path / "pack")
    assert EditorialInterpretationReviewApplicationPlanV1.model_validate_json(
        plan.model_dump_json()
    ) == plan
    with pytest.raises(ValidationError):
        EditorialInterpretationReviewApplicationPlanV1.model_validate(
            {**plan.model_dump(mode="python"), "unexpected": "field"}
        )
    with pytest.raises(ValidationError):
        EditorialInterpretationReviewApplicationPlanV1.model_validate(
            {**plan.model_dump(mode="python"), "interpretation_count": "3"}
        )
    with pytest.raises(ValidationError):
        plan.plan_id = "CHANGED"  # type: ignore[misc]


def test_synthetic_application_plan_hash_golden(tmp_path: Path) -> None:
    plan = application_plan_for(tmp_path / "pack")
    assert plan.application_plan_sha256 == (
        "c74c3cf21f729bd2126b8758eb41dacfb4f1ccf4da234c36152ff60d8ae50704"
    )


def test_every_plan_field_except_own_hash_is_in_preimage(tmp_path: Path) -> None:
    plan = application_plan_for(tmp_path / "pack")
    values = plan.model_dump(mode="python", exclude={"application_plan_sha256"})
    projection = editorial_interpretation_review_application_plan_projection(**values)
    assert set(projection) == set(values)

    original = editorial_interpretation_review_application_plan_record_sha256(**values)
    replacements: dict[str, object] = {
        "schema_version": "different-schema",
        "plan_id": "DIFFERENT.PLAN",
        "planned_at": "2026-08-10T14:00:00Z",
        "planned_by": "DIFFERENT_PLANNER",
        "packet_id": "DIFFERENT.PACKET",
        "packet_sha256": "1" * 64,
        "record_set_id": "DIFFERENT.RECORD.SET",
        "record_set_sha256": "2" * 64,
        "pack_id": "DIFFERENT.PACK",
        "current_pack_version": "9.9.8",
        "target_pack_version": "9.9.9",
        "measure_id": "DIFFERENT.MEASURE",
        "measure_version": "DIFFERENT_BASELINE",
        "current_manifest_source_sha256": "3" * 64,
        "current_pack_semantic_sha256": "4" * 64,
        "interpretation_count": 4,
        "changes": values["changes"][:-1],
        "status": "DIFFERENT_STATUS",
    }
    for field, replacement in replacements.items():
        changed = {**values, field: replacement}
        assert (
            editorial_interpretation_review_application_plan_record_sha256(**changed)
            != original
        ), field

    first = values["changes"][0]
    for field in first:
        replacement = {
            "interpretation_id": "DIFFERENT.INTERPRETATION",
            "interpretation_version": "9.9.9",
            "interpretation_snapshot_sha256": "5" * 64,
            "decision_sha256": "6" * 64,
            "current_status": "DIFFERENT_CURRENT",
            "target_status": "DIFFERENT_TARGET",
            "reviewed_by": "DIFFERENT_REVIEWER",
            "decision_record_id": "7" * 64,
        }[field]
        changed_first = {**first, field: replacement}
        changed = {**values, "changes": (changed_first, *values["changes"][1:])}
        assert (
            editorial_interpretation_review_application_plan_record_sha256(**changed)
            != original
        ), f"changes.{field}"


def test_tampered_hash_and_decision_record_id_are_rejected(tmp_path: Path) -> None:
    plan = application_plan_for(tmp_path / "pack")
    with pytest.raises(ValidationError, match="plan hash"):
        EditorialInterpretationReviewApplicationPlanV1.model_validate(
            {**plan.model_dump(mode="python"), "application_plan_sha256": "0" * 64}
        )
    first = plan.changes[0]
    changed = first.model_copy(update={"decision_record_id": "0" * 64})
    with pytest.raises(ValidationError, match="decision record ID"):
        type(first).model_validate(changed.model_dump(mode="python"))

    duplicate = plan.changes[1].model_copy(
        update={
            "decision_sha256": first.decision_sha256,
            "decision_record_id": first.decision_record_id,
        }
    )
    values = plan.model_dump(mode="python", exclude={"application_plan_sha256"})
    values["changes"] = (first, duplicate, *plan.changes[2:])
    values["application_plan_sha256"] = (
        editorial_interpretation_review_application_plan_record_sha256(**values)
    )
    with pytest.raises(ValidationError, match="must be unique"):
        EditorialInterpretationReviewApplicationPlanV1.model_validate(values)


def test_hash_validation_uses_constant_time_comparison(
    tmp_path: Path, monkeypatch
) -> None:
    import app.models.editorial_interpretation_review_application as models

    calls = 0
    original = hmac.compare_digest

    def counted(left, right):
        nonlocal calls
        calls += 1
        return original(left, right)

    monkeypatch.setattr(models.hmac, "compare_digest", counted)
    application_plan_for(tmp_path / "pack")
    assert calls >= 2
