from __future__ import annotations

import inspect
import json
from pathlib import Path

import pytest
from editorial_interpretation_review_application_builders import (
    application_inputs,
    application_plan_for,
)
from pydantic import ValidationError

from app.models.editorial_interpretation_review import (
    EditorialInterpretationReviewOutcome,
    EditorialInterpretationReviewPacketV1,
    EditorialInterpretationReviewRecordSetV1,
)
from app.api.models.rule_packs import RuleFileDeclaration
from app.models.rules import LifecycleStatus
from app.api.rule_packs.candidate import load_declared_candidate_documents
from app.api.rule_packs.editorial_interpretation_review_application import (
    EditorialInterpretationReviewApplicationPlanNotProducibleError,
    build_editorial_interpretation_review_application_plan,
)
from app.api.rule_packs.validator import validate_draft_rule_pack


def _build(root: Path, **metadata):
    draft, documents, packet, record_set = application_inputs(root)
    values = {
        "plan_id": "IT.NAT.TEST.REVIEW.APPLICATION-PLAN.001",
        "target_pack_version": "0.1.1",
        "planned_at": "2026-08-10T13:00:00Z",
        "planned_by": "AFOS_APPLICATION_PLANNER",
        **metadata,
    }
    return build_editorial_interpretation_review_application_plan(
        draft, documents, packet, record_set, **values
    )


@pytest.mark.parametrize("count", [1, 3, 7])
def test_manifest_only_dynamic_application_plan_is_complete(
    tmp_path: Path, count: int
) -> None:
    plan = application_plan_for(tmp_path / "pack", count)
    assert plan.status.value == "READY_FOR_DELIBERATE_APPLICATION"
    assert plan.interpretation_count == count
    assert plan.current_pack_version == "0.1.0"
    assert plan.target_pack_version == "0.1.1"
    assert tuple(
        (change.current_status, change.target_status) for change in plan.changes
    ) == tuple((LifecycleStatus.DRAFT, LifecycleStatus.APPROVED) for _ in range(count))
    assert all(
        change.decision_record_id == change.decision_sha256
        for change in plan.changes
    )
    assert tuple(change.reviewed_by for change in plan.changes) == tuple(
        f"SYNTHETIC_REVIEWER_{index}" for index in range(1, count + 1)
    )


@pytest.mark.parametrize(
    "outcomes",
    [
        (
            EditorialInterpretationReviewOutcome.APPROVED,
            EditorialInterpretationReviewOutcome.CHANGES_REQUESTED,
            EditorialInterpretationReviewOutcome.REJECTED,
        ),
        (EditorialInterpretationReviewOutcome.CHANGES_REQUESTED,) * 3,
        (EditorialInterpretationReviewOutcome.REJECTED,) * 3,
    ],
)
def test_valid_non_approved_record_set_cannot_produce_plan(
    tmp_path: Path,
    outcomes: tuple[EditorialInterpretationReviewOutcome, ...],
) -> None:
    draft, documents, packet, record_set = application_inputs(
        tmp_path / "pack", outcomes=outcomes
    )
    assert record_set.status.value == "COMPLETED"
    with pytest.raises(
        EditorialInterpretationReviewApplicationPlanNotProducibleError,
        match="fully approved",
    ):
        build_editorial_interpretation_review_application_plan(
            draft,
            documents,
            packet,
            record_set,
            plan_id="PLAN",
            target_pack_version="0.1.1",
            planned_at="2026-08-10T13:00:00Z",
            planned_by="PLANNER",
        )


@pytest.mark.parametrize(
    "target", ["0.1.0", "0.0.9", "1.1.0", "0.2.0", "0.1.2", "00.1.1", "x"]
)
def test_target_must_be_exact_next_patch(tmp_path: Path, target: str) -> None:
    with pytest.raises(EditorialInterpretationReviewApplicationPlanNotProducibleError):
        _build(tmp_path / "pack", target_pack_version=target)


def test_timestamp_causality_is_fail_closed(tmp_path: Path) -> None:
    with pytest.raises(
        EditorialInterpretationReviewApplicationPlanNotProducibleError,
        match="timestamp",
    ):
        _build(tmp_path / "pack", planned_at="2026-08-10T11:59:59Z")


@pytest.mark.parametrize(
    "mode", ["raw", "semantic", "source", "interpretation", "version", "approved"]
)
def test_current_pack_must_reproduce_packet_exactly(
    tmp_path: Path, mode: str
) -> None:
    root = tmp_path / "pack"
    draft, documents, packet, record_set = application_inputs(root)
    path = root / "manifest.yaml"
    raw = path.read_bytes()
    manifest = json.loads(raw.decode("utf-8"))
    if mode == "raw":
        path.write_bytes(raw + b"\n")
    elif mode == "semantic":
        manifest["title"] = "Changed pack title"
        path.write_text(json.dumps(manifest), encoding="utf-8")
    elif mode == "source":
        manifest["normative_sources"][0]["content_sha256"] = "c" * 64
        path.write_text(json.dumps(manifest), encoding="utf-8")
    elif mode == "interpretation":
        manifest["interpretations"][0]["rationale"] = "Changed rationale."
        path.write_text(json.dumps(manifest), encoding="utf-8")
    elif mode == "version":
        manifest["interpretations"][0]["interpretation_version"] = "0.1.1"
        path.write_text(json.dumps(manifest), encoding="utf-8")
    else:
        manifest["interpretations"][0].update(
            status="APPROVED",
            reviewed_by="OTHER_REVIEWER",
            decision_record_id="d" * 64,
        )
        path.write_text(json.dumps(manifest), encoding="utf-8")
    changed_draft = validate_draft_rule_pack(root)
    changed_documents = load_declared_candidate_documents(root, changed_draft)
    with pytest.raises(EditorialInterpretationReviewApplicationPlanNotProducibleError):
        build_editorial_interpretation_review_application_plan(
            changed_draft,
            changed_documents,
            packet,
            record_set,
            plan_id="PLAN",
            target_pack_version="0.1.1",
            planned_at="2026-08-10T13:00:00Z",
            planned_by="PLANNER",
        )
    assert draft.manifest is not None and documents


def test_malformed_or_cross_bound_record_set_is_rejected(tmp_path: Path) -> None:
    draft, documents, packet, record_set = application_inputs(tmp_path / "pack")
    malformed = EditorialInterpretationReviewRecordSetV1.model_construct(
        **{
            name: (
                record_set.decisions[:-1]
                if name == "decisions"
                else getattr(record_set, name)
            )
            for name in type(record_set).model_fields
        }
    )
    with pytest.raises(ValidationError):
        build_editorial_interpretation_review_application_plan(
            draft,
            documents,
            packet,
            malformed,
            plan_id="PLAN",
            target_pack_version="0.1.1",
            planned_at="2026-08-10T13:00:00Z",
            planned_by="PLANNER",
        )


def test_cross_packet_and_tampered_packet_are_rejected(tmp_path: Path) -> None:
    draft, documents, packet, _record_set = application_inputs(tmp_path / "current")
    _other_draft, _other_documents, _other_packet, other_record_set = application_inputs(
        tmp_path / "other", count=2
    )
    with pytest.raises(EditorialInterpretationReviewApplicationPlanNotProducibleError):
        build_editorial_interpretation_review_application_plan(
            draft,
            documents,
            packet,
            other_record_set,
            plan_id="PLAN",
            target_pack_version="0.1.1",
            planned_at="2026-08-10T13:00:00Z",
            planned_by="PLANNER",
        )
    tampered = EditorialInterpretationReviewPacketV1.model_construct(
        **{
            name: ("0" * 64 if name == "packet_sha256" else getattr(packet, name))
            for name in type(packet).model_fields
        }
    )
    with pytest.raises(ValidationError):
        build_editorial_interpretation_review_application_plan(
            draft,
            documents,
            tampered,
            other_record_set,
            plan_id="PLAN",
            target_pack_version="0.1.1",
            planned_at="2026-08-10T13:00:00Z",
            planned_by="PLANNER",
        )


def test_divergent_report_semantic_hash_is_rejected(tmp_path: Path) -> None:
    draft, documents, packet, record_set = application_inputs(tmp_path / "pack")
    hostile_report = draft.report.model_copy(
        update={"pack_semantic_sha256": "0" * 64}
    )
    hostile_draft = draft.model_copy(update={"report": hostile_report})
    with pytest.raises(
        EditorialInterpretationReviewApplicationPlanNotProducibleError,
        match="reproduce",
    ):
        build_editorial_interpretation_review_application_plan(
            hostile_draft,
            documents,
            packet,
            record_set,
            plan_id="PLAN",
            target_pack_version="0.1.1",
            planned_at="2026-08-10T13:00:00Z",
            planned_by="PLANNER",
        )


def test_exact_input_types_reject_hostile_subclasses(tmp_path: Path) -> None:
    draft, documents, packet, record_set = application_inputs(tmp_path / "pack")

    class StringSubclass(str):
        pass

    class TupleSubclass(tuple):
        def __iter__(self):
            raise AssertionError("hostile tuple must not be iterated")

    with pytest.raises(TypeError):
        build_editorial_interpretation_review_application_plan(
            draft,
            documents,
            packet,
            record_set,
            plan_id=StringSubclass("PLAN"),
            target_pack_version="0.1.1",
            planned_at="2026-08-10T13:00:00Z",
            planned_by="PLANNER",
        )
    with pytest.raises(TypeError):
        build_editorial_interpretation_review_application_plan(
            draft,
            TupleSubclass(documents),  # type: ignore[arg-type]
            packet,
            record_set,
            plan_id="PLAN",
            target_pack_version="0.1.1",
            planned_at="2026-08-10T13:00:00Z",
            planned_by="PLANNER",
        )


def test_pack_with_declared_rule_is_denied_before_replay(tmp_path: Path) -> None:
    draft, documents, packet, record_set = application_inputs(tmp_path / "pack")
    assert draft.manifest is not None
    manifest = draft.manifest.model_copy(
        update={
            "rule_files": (
                RuleFileDeclaration(
                    path="rules/SYNTHETIC.yaml",
                    source_sha256="a" * 64,
                    rule_id="SYNTHETIC.001",
                    rule_version="0.1.0",
                ),
            )
        }
    )
    hostile_draft = draft.model_copy(update={"manifest": manifest})
    with pytest.raises(
        EditorialInterpretationReviewApplicationPlanNotProducibleError,
        match="manifest-only",
    ):
        build_editorial_interpretation_review_application_plan(
            hostile_draft,
            documents,
            packet,
            record_set,
            plan_id="PLAN",
            target_pack_version="0.1.1",
            planned_at="2026-08-10T13:00:00Z",
            planned_by="PLANNER",
        )


def test_inputs_are_not_mutated_and_no_manifest_is_emitted(tmp_path: Path) -> None:
    root = tmp_path / "pack"
    draft, documents, packet, record_set = application_inputs(root)
    before = (
        draft.model_dump_json(),
        packet.model_dump_json(),
        record_set.model_dump_json(),
        (root / "manifest.yaml").read_bytes(),
    )
    plan = build_editorial_interpretation_review_application_plan(
        draft,
        documents,
        packet,
        record_set,
        plan_id="PLAN",
        target_pack_version="0.1.1",
        planned_at="2026-08-10T13:00:00Z",
        planned_by="PLANNER",
    )
    after = (
        draft.model_dump_json(),
        packet.model_dump_json(),
        record_set.model_dump_json(),
        (root / "manifest.yaml").read_bytes(),
    )
    assert before == after
    assert not hasattr(plan, "manifest")
    assert not hasattr(plan, "future_manifest")


def test_core_has_no_side_effect_capability_imports() -> None:
    import app.api.rule_packs.editorial_interpretation_review_application as workflow

    source = inspect.getsource(workflow)
    assert "os.environ" not in source
    assert ".now(" not in source
    assert "random" not in source
    assert "subprocess" not in source
    assert "requests" not in source
    assert "sqlalchemy" not in source
