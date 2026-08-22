from __future__ import annotations

import json
from pathlib import Path

import pytest
from editorial_interpretation_review_builders import (
    decision_for,
    packet_for,
    record_set_for,
    write_manifest_only_pack,
)

from app.models.editorial_interpretation_review import (
    EditorialInterpretationReviewOutcome,
    EditorialInterpretationReviewPacketV1,
    EditorialInterpretationReviewSnapshotV1,
)
from app.models.rules import LifecycleStatus
from app.api.rule_packs.candidate import load_declared_candidate_documents
from app.api.rule_packs.editorial_interpretation_review import (
    EditorialInterpretationReviewNotProducibleError,
    build_editorial_interpretation_review_packet,
    build_editorial_interpretation_review_record_set,
)
from app.api.rule_packs.editorial_interpretation_review_hashes import (
    editorial_interpretation_review_packet_record_sha256,
    editorial_interpretation_snapshot_record_sha256,
)
from app.api.rule_packs.loader import LoadedEditorialDocument
from app.api.rule_packs.validator import validate_draft_rule_pack


@pytest.mark.parametrize("count", [1, 2, 7])
def test_manifest_only_pack_supports_dynamic_cardinality(
    tmp_path: Path, count: int
) -> None:
    packet = packet_for(tmp_path / f"pack-{count}", count)
    assert packet.pack_id == "IT.NAT.TEST"
    assert len(packet.interpretations) == count
    assert len(packet.interpretations[-1].source_references) == 2
    assert all(not hasattr(item, "linked_rule_id") for item in packet.interpretations)


def test_real_approved_national_pack_is_not_review_packet_eligible() -> None:
    root = Path(__file__).resolve().parents[3] / "rule-packs/it/national/iperammortamento-2026-2028"
    before = {
        path.relative_to(root): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }
    validation = validate_draft_rule_pack(root)
    assert validation.manifest is not None
    interpretations = validation.manifest.interpretations
    assert len(interpretations) == 12
    assert all(item.status is LifecycleStatus.APPROVED for item in interpretations)
    assert all(item.reviewed_by is not None for item in interpretations)
    assert all(item.decision_record_id is not None for item in interpretations)

    packet = None
    with pytest.raises(ValueError):
        packet = build_editorial_interpretation_review_packet(
            validation,
            load_declared_candidate_documents(root, validation),
            packet_id="IT.NAT.IPERAMM2026.REVIEW.PACKET.TEST",
            prepared_at="2026-08-10T10:00:00Z",
            prepared_by="SYNTHETIC_TEST_PREPARER",
        )

    assert packet is None
    assert {
        path.relative_to(root): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    } == before
    revalidated = validate_draft_rule_pack(root)
    assert revalidated.manifest == validation.manifest


def test_mixed_interpretation_states_are_not_review_packet_eligible(
    tmp_path: Path,
) -> None:
    root = write_manifest_only_pack(tmp_path / "mixed-pack", 2)
    manifest_path = root / "manifest.yaml"
    payload = json.loads(manifest_path.read_bytes())
    approved = payload["interpretations"][0]
    approved["status"] = "APPROVED"
    approved["reviewed_by"] = "SYNTHETIC_REVIEWER"
    approved["decision_record_id"] = "c" * 64
    manifest_path.write_bytes(
        json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    )
    validation = validate_draft_rule_pack(root)
    assert validation.manifest is not None
    before = manifest_path.read_bytes()

    packet = None
    with pytest.raises(ValueError):
        packet = build_editorial_interpretation_review_packet(
            validation,
            load_declared_candidate_documents(root, validation),
            packet_id="IT.NAT.TEST.REVIEW.PACKET.MIXED",
            prepared_at="2026-08-10T10:00:00Z",
            prepared_by="SYNTHETIC_TEST_PREPARER",
        )

    assert packet is None
    assert manifest_path.read_bytes() == before
    revalidated = validate_draft_rule_pack(root)
    assert revalidated.manifest == validation.manifest
    assert revalidated.manifest.interpretations[0].status is LifecycleStatus.APPROVED
    assert revalidated.manifest.interpretations[0].reviewed_by == "SYNTHETIC_REVIEWER"
    assert revalidated.manifest.interpretations[0].decision_record_id == "c" * 64
    assert revalidated.manifest.interpretations[1].status is LifecycleStatus.DRAFT
    assert revalidated.manifest.interpretations[1].reviewed_by is None
    assert revalidated.manifest.interpretations[1].decision_record_id is None


def test_three_outcomes_complete_and_order_deterministically(tmp_path: Path) -> None:
    packet = packet_for(tmp_path / "pack")
    decisions = (
        decision_for(packet, 2, outcome=EditorialInterpretationReviewOutcome.REJECTED),
        decision_for(packet, 0, outcome=EditorialInterpretationReviewOutcome.APPROVED),
        decision_for(
            packet,
            1,
            outcome=EditorialInterpretationReviewOutcome.CHANGES_REQUESTED,
        ),
    )
    record_set = record_set_for(packet, decisions)
    counts = (
        record_set.approved_count,
        record_set.changes_requested_count,
        record_set.rejected_count,
    )
    assert counts == (
        1,
        1,
        1,
    )
    assert sum(counts) == len(packet.interpretations)
    assert tuple(item.interpretation_id for item in record_set.decisions) == tuple(
        sorted(item.interpretation_id for item in decisions)
    )


@pytest.mark.parametrize("mode", ["missing", "duplicate", "unexpected"])
def test_incomplete_duplicate_or_unexpected_catalog_is_not_producible(
    tmp_path: Path, mode: str
) -> None:
    packet = packet_for(tmp_path / "pack", 2)
    decisions = [decision_for(packet, 0), decision_for(packet, 1)]
    if mode == "missing":
        decisions.pop()
    elif mode == "duplicate":
        decisions[1] = decisions[0]
    else:
        from app.models.editorial_interpretation_review import (
            EditorialInterpretationReviewDecisionV1,
        )
        from app.api.rule_packs.editorial_interpretation_review_hashes import (
            editorial_interpretation_review_decision_record_sha256,
        )

        values = decisions[1].model_dump(mode="python", exclude={"decision_sha256"})
        values["interpretation_id"] = "IT.NAT.TEST.INT.UNEXPECTED.999"
        decisions[1] = EditorialInterpretationReviewDecisionV1(
            **values,
            decision_sha256=editorial_interpretation_review_decision_record_sha256(
                **values
            ),
        )
    with pytest.raises(EditorialInterpretationReviewNotProducibleError):
        build_editorial_interpretation_review_record_set(
            packet,
            tuple(decisions),
            record_set_id="RECORD.SET",
            recorded_at="2026-08-10T12:00:00Z",
            recorded_by="RECORDER",
        )


def test_changed_manifest_document_is_rejected(tmp_path: Path) -> None:
    root = write_manifest_only_pack(tmp_path / "pack", 1)
    draft = validate_draft_rule_pack(root)
    document = load_declared_candidate_documents(root, draft)[0]
    hostile = LoadedEditorialDocument(
        source_file=document.source_file,
        content=document.content + b" ",
        source_sha256=document.source_sha256,
    )
    with pytest.raises(ValueError, match="digest"):
        build_editorial_interpretation_review_packet(
            draft,
            (hostile,),
            packet_id="PACKET",
            prepared_at="2026-08-10T10:00:00Z",
            prepared_by="PREPARER",
        )


def test_cross_packet_hash_coherent_decision_is_rejected(tmp_path: Path) -> None:
    first = packet_for(tmp_path / "first", 1)
    second = packet_for(tmp_path / "second", 2)
    decision = decision_for(first, 0)
    with pytest.raises(EditorialInterpretationReviewNotProducibleError):
        build_editorial_interpretation_review_record_set(
            second,
            (decision, decision_for(second, 1)),
            record_set_id="RECORD.SET",
            recorded_at="2026-08-10T12:00:00Z",
            recorded_by="RECORDER",
        )


def test_locally_rehashed_snapshot_invalidates_existing_decision(tmp_path: Path) -> None:
    packet = packet_for(tmp_path / "pack", 1)
    decision = decision_for(packet, 0)
    snapshot_values = packet.interpretations[0].model_dump(
        mode="python", exclude={"interpretation_snapshot_sha256"}
    )
    snapshot_values["rationale"] = "Locally changed and rehashed rationale."
    changed_snapshot = EditorialInterpretationReviewSnapshotV1(
        **snapshot_values,
        interpretation_snapshot_sha256=editorial_interpretation_snapshot_record_sha256(
            **snapshot_values
        ),
    )
    packet_values = packet.model_dump(mode="python", exclude={"packet_sha256"})
    packet_values["interpretations"] = (changed_snapshot,)
    changed_packet = EditorialInterpretationReviewPacketV1(
        **packet_values,
        packet_sha256=editorial_interpretation_review_packet_record_sha256(
            **packet_values
        ),
    )
    with pytest.raises(EditorialInterpretationReviewNotProducibleError):
        build_editorial_interpretation_review_record_set(
            changed_packet,
            (decision,),
            record_set_id="RECORD.SET",
            recorded_at="2026-08-10T12:00:00Z",
            recorded_by="RECORDER",
        )


def test_exact_builtin_container_and_metadata_types_are_required(tmp_path: Path) -> None:
    packet = packet_for(tmp_path / "pack", 1)

    class TupleSubclass(tuple):
        def __iter__(self):
            raise AssertionError("tuple subclass must not be iterated")

    class StringSubclass(str):
        pass

    root = write_manifest_only_pack(tmp_path / "second-pack", 1)
    draft = validate_draft_rule_pack(root)
    documents = load_declared_candidate_documents(root, draft)
    with pytest.raises(TypeError):
        build_editorial_interpretation_review_packet(
            draft,
            documents,
            packet_id=StringSubclass("PACKET"),
            prepared_at="2026-08-10T10:00:00Z",
            prepared_by="PREPARER",
        )

    with pytest.raises(TypeError):
        build_editorial_interpretation_review_record_set(
            packet,
            TupleSubclass((decision_for(packet, 0),)),  # type: ignore[arg-type]
            record_set_id="RECORD.SET",
            recorded_at="2026-08-10T12:00:00Z",
            recorded_by="RECORDER",
        )
    with pytest.raises(TypeError):
        build_editorial_interpretation_review_record_set(
            packet,
            (decision_for(packet, 0),),
            record_set_id=StringSubclass("RECORD.SET"),
            recorded_at="2026-08-10T12:00:00Z",
            recorded_by="RECORDER",
        )
