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
        packet_id="SYNTHETIC.PIEMONTE.EDITORIAL.PACKET",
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
        record_set_id="SYNTHETIC.PIEMONTE.EDITORIAL.RECORD-SET",
        recorded_at="2026-08-02T12:00:00Z",
        recorded_by="SYNTHETIC.RECORD.OPERATOR",
    )
    assert outcome.record_set is not None
    return packet, decisions[0], outcome.record_set


def test_four_artifact_golden_hashes() -> None:
    packet, decision, record_set = artifacts()
    assert packet.interpretations[0].interpretation_snapshot_sha256 == (
        "f2c21891cef46caf3b2d9937d1ac2f6dd5118bdb3c7e7433619dd639266126bb"
    )
    assert packet.packet_sha256 == (
        "928d598f283a1f1c8ed6edd88705974cc9b34fcba5eb750ca26a376499e8240f"
    )
    assert decision.decision_sha256 == (
        "c7641d202699d32df6dc66f1005d6f6d23f6bd8fbcae5235ed93d6c576282566"
    )
    assert record_set.record_set_sha256 == (
        "515115e56be1f01e80c5b15e3f08bc4fd2bc4fd2fb3efe9d81c7a9d2c9f37b5a"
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
