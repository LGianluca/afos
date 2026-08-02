from __future__ import annotations

from pathlib import Path

from afos_api.rule_packs import (
    build_piemonte_editorial_review_packet,
    evaluate_piemonte_editorial_review,
    load_declared_candidate_documents,
    validate_draft_rule_pack,
)
from afos_api.rule_packs.editorial_review_hashes import (
    editorial_interpretation_snapshot_record_sha256,
    editorial_interpretation_snapshot_sha256,
    editorial_review_decision_record_sha256,
    editorial_review_decision_sha256,
    editorial_review_packet_record_sha256,
    editorial_review_packet_sha256,
    editorial_review_record_set_record_sha256,
    editorial_review_record_set_sha256,
)
from afos_api.rule_packs.editorial_review_models import (
    EDITORIAL_REVIEW_CONTRACT_VERSION,
    EditorialReviewDecision,
    EditorialReviewDecisionV0,
    EditorialReviewPacketV0,
    EditorialReviewRecordSetV0,
)

PACK_ROOT = (
    Path(__file__).resolve().parents[3]
    / "rule-packs"
    / "it"
    / "piemonte"
    / "voucher-digitalizzazione-pmi-2026"
)


def artifacts() -> tuple[
    EditorialReviewPacketV0, EditorialReviewDecisionV0, EditorialReviewRecordSetV0
]:
    draft = validate_draft_rule_pack(PACK_ROOT)
    documents = load_declared_candidate_documents(PACK_ROOT, draft)
    packet_outcome = build_piemonte_editorial_review_packet(
        draft,
        documents,
        packet_id="PIEMONTE.EDITORIAL.PACKET.001",
        prepared_at="2026-08-02T10:00:00Z",
        prepared_by="SYNTHETIC.PACKET.OPERATOR",
    )
    assert packet_outcome.packet is not None
    packet = packet_outcome.packet
    decisions = []
    for index, snapshot in enumerate(packet.interpretations, start=1):
        values = {
            "schema_version": "afos.editorial-review-decision/v0",
            "editorial_review_contract_version": EDITORIAL_REVIEW_CONTRACT_VERSION,
            "packet_id": packet.packet_id,
            "packet_sha256": packet.packet_sha256,
            "interpretation_id": snapshot.interpretation_id,
            "interpretation_version": snapshot.interpretation_version,
            "interpretation_snapshot_sha256": snapshot.interpretation_snapshot_sha256,
            "reviewer_id": "SYNTHETIC.EDITORIAL.REVIEWER",
            "decision": EditorialReviewDecision.APPROVE,
            "reviewed_at": "2026-08-02T11:00:00Z",
            "decision_record_id": f"SYNTHETIC.EDITORIAL.DECISION.{index:03d}",
            "rationale_reference_id": f"SYNTHETIC.REVIEW.BASIS.{index:03d}",
        }
        decisions.append(
            EditorialReviewDecisionV0(
                **values,  # type: ignore[arg-type]
                decision_sha256=editorial_review_decision_record_sha256(**values),
            )
        )
    outcome = evaluate_piemonte_editorial_review(
        packet,
        tuple(decisions),
        record_set_id="PIEMONTE.EDITORIAL.RECORD-SET.001",
        recorded_at="2026-08-02T12:00:00Z",
        recorded_by="SYNTHETIC.RECORD.OPERATOR",
    )
    assert outcome.record_set is not None
    return packet, decisions[0], outcome.record_set


def test_four_artifact_golden_hashes() -> None:
    packet, decision, record_set = artifacts()
    assert packet.interpretations[0].interpretation_snapshot_sha256 == (
        "d1fbc8ab7664dfd8562e09e201c2a007aa0d53763f45fce8e5567f92df0779d7"
    )
    assert packet.packet_sha256 == (
        "d08ac1e5832c992de53be4067e82c815ea20f1341f9bf915a40b86d04fa3f2c5"
    )
    assert decision.decision_sha256 == (
        "087e3983110495a9818dbe0f77ff9f571e6d64fa514b2024b40daa8add85b9b0"
    )
    assert record_set.record_set_sha256 == (
        "516f3f3af240e485094f3dafdecc53fc4d3c7beb2f230e7753d4031e65c3ee9f"
    )


def test_public_hash_helpers_reproduce_all_artifacts() -> None:
    packet, decision, record_set = artifacts()
    assert editorial_interpretation_snapshot_sha256(packet.interpretations[0]) == (
        packet.interpretations[0].interpretation_snapshot_sha256
    )
    assert editorial_review_packet_sha256(packet) == packet.packet_sha256
    assert editorial_review_decision_sha256(decision) == decision.decision_sha256
    assert editorial_review_record_set_sha256(record_set) == record_set.record_set_sha256


def test_every_semantic_field_is_hash_relevant() -> None:
    packet, decision, record_set = artifacts()
    samples = (
        (
            packet.model_dump(mode="python", exclude={"packet_sha256"}),
            editorial_review_packet_record_sha256,
        ),
        (
            decision.model_dump(mode="python", exclude={"decision_sha256"}),
            editorial_review_decision_record_sha256,
        ),
        (
            record_set.model_dump(mode="python", exclude={"record_set_sha256"}),
            editorial_review_record_set_record_sha256,
        ),
        (
            packet.interpretations[0].model_dump(
                mode="python", exclude={"interpretation_snapshot_sha256"}
            ),
            editorial_interpretation_snapshot_record_sha256,
        ),
    )
    for values, digest in samples:
        baseline = digest(**values)
        for field in values:
            changed = {**values, field: f"changed-{field}"}
            assert digest(**changed) != baseline


def test_domain_separation_produces_distinct_hashes() -> None:
    packet, decision, record_set = artifacts()
    assert len(
        {
            packet.interpretations[0].interpretation_snapshot_sha256,
            packet.packet_sha256,
            decision.decision_sha256,
            record_set.record_set_sha256,
        }
    ) == 4
