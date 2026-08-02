from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from afos_api.rule_packs import (
    build_piemonte_editorial_review_packet,
    load_declared_candidate_documents,
    validate_draft_rule_pack,
)
from afos_api.rule_packs.editorial_review_hashes import (
    editorial_interpretation_snapshot_record_sha256,
    editorial_review_decision_record_sha256,
    editorial_review_packet_record_sha256,
)
from afos_api.rule_packs.editorial_review_models import (
    EDITORIAL_REVIEW_CONTRACT_VERSION,
    FINDING_MESSAGES,
    EditorialReviewDecision,
    EditorialReviewDecisionV0,
    EditorialReviewFinding,
    EditorialReviewFindingCode,
    EditorialReviewOutcomeStatus,
    EditorialReviewPacketOutcome,
    EditorialReviewPacketV0,
)

PACK_ROOT = (
    Path(__file__).resolve().parents[3]
    / "rule-packs"
    / "it"
    / "piemonte"
    / "voucher-digitalizzazione-pmi-2026"
)


def real_packet() -> EditorialReviewPacketV0:
    draft = validate_draft_rule_pack(PACK_ROOT)
    documents = load_declared_candidate_documents(PACK_ROOT, draft)
    outcome = build_piemonte_editorial_review_packet(
        draft,
        documents,
        packet_id="SYNTHETIC.PIEMONTE.EDITORIAL.PACKET",
        prepared_at="2026-08-02T10:00:00Z",
        prepared_by="SYNTHETIC.PACKET.OPERATOR",
    )
    assert outcome.packet is not None
    return outcome.packet


def decision_for(index: int = 0) -> EditorialReviewDecisionV0:
    packet = real_packet()
    snapshot = packet.interpretations[index]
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
        "decision_record_id": f"SYNTHETIC.EDITORIAL.DECISION.{index + 1:03d}",
        "rationale_reference_id": f"SYNTHETIC.REVIEW.BASIS.{index + 1:03d}",
    }
    digest = editorial_review_decision_record_sha256(**values)
    return EditorialReviewDecisionV0(
        **values, decision_sha256=digest  # type: ignore[arg-type]
    )


def test_models_are_strict_frozen_extra_forbid_and_round_trip() -> None:
    packet = real_packet()
    assert EditorialReviewPacketV0.model_validate_json(packet.model_dump_json()) == packet
    with pytest.raises(ValidationError):
        packet.packet_id = "changed"  # type: ignore[misc]
    payload = packet.model_dump(mode="python")
    payload["unexpected"] = True
    with pytest.raises(ValidationError):
        EditorialReviewPacketV0.model_validate(payload)
    payload = packet.model_dump(mode="python")
    payload["interpretations"] = list(payload["interpretations"])
    with pytest.raises(ValidationError):
        EditorialReviewPacketV0.model_validate(payload)


@pytest.mark.parametrize(
    "field,value",
    [
        ("packet_id", "bad id"),
        ("prepared_at", "2026-08-02T10:00:00+00:00"),
        ("artifact_catalog", ()),
        ("interpretations", ()),
    ],
)
def test_packet_rejects_invalid_bounded_fields(field: str, value: object) -> None:
    payload = real_packet().model_dump(mode="python", exclude={"packet_sha256"})
    payload[field] = value
    payload["packet_sha256"] = editorial_review_packet_record_sha256(**payload)
    with pytest.raises(ValidationError):
        EditorialReviewPacketV0.model_validate(payload)


def test_decision_requires_canonical_utc_and_hash() -> None:
    decision = decision_for()
    assert EditorialReviewDecisionV0.model_validate_json(decision.model_dump_json()) == decision
    payload = decision.model_dump(mode="python")
    payload["reviewed_at"] = "2026-08-02T11:00:00+00:00"
    with pytest.raises(ValidationError):
        EditorialReviewDecisionV0.model_validate(payload)
    payload = decision.model_dump(mode="python")
    payload["decision_sha256"] = "0" * 64
    with pytest.raises(ValidationError):
        EditorialReviewDecisionV0.model_validate(payload)


def test_finding_messages_are_closed_and_static() -> None:
    finding = EditorialReviewFinding(
        reason_code=EditorialReviewFindingCode.INPUT_PACKET_INCOHERENT,
        message=FINDING_MESSAGES[EditorialReviewFindingCode.INPUT_PACKET_INCOHERENT],
    )
    payload = finding.model_dump(mode="python")
    payload["message"] = "SECRET upstream marker"
    with pytest.raises(ValidationError):
        EditorialReviewFinding.model_validate(payload)


def test_packet_outcome_state_machine_rejects_partial_artifacts() -> None:
    finding = EditorialReviewFinding(
        reason_code=EditorialReviewFindingCode.PACKET_BUILD_FAILED,
        message=FINDING_MESSAGES[EditorialReviewFindingCode.PACKET_BUILD_FAILED],
    )
    with pytest.raises(ValidationError):
        EditorialReviewPacketOutcome(
            status=EditorialReviewOutcomeStatus.BLOCKED,
            packet=real_packet(),
            blocking_findings=(finding,),
        )
    with pytest.raises(ValidationError):
        EditorialReviewPacketOutcome(
            status=EditorialReviewOutcomeStatus.COMPLETED,
            packet=None,
            blocking_findings=(),
        )


def test_rehashed_packet_scope_tampering_is_rejected() -> None:
    payload = real_packet().model_dump(mode="python", exclude={"packet_sha256"})
    payload["pack_id"] = "IT.OTHER"
    payload["packet_sha256"] = editorial_review_packet_record_sha256(**payload)
    with pytest.raises(ValidationError):
        EditorialReviewPacketV0.model_validate(payload)


@pytest.mark.parametrize("catalog", ["artifacts", "snapshots"])
@pytest.mark.parametrize("variant", ["missing", "extra", "duplicate", "oversized"])
def test_rehashed_packet_catalog_shape_tampering_is_rejected(
    catalog: str, variant: str
) -> None:
    payload = real_packet().model_dump(mode="python", exclude={"packet_sha256"})
    field = "artifact_catalog" if catalog == "artifacts" else "interpretations"
    values = payload[field]
    assert isinstance(values, tuple)
    if variant == "missing":
        payload[field] = values[:-1]
    elif variant == "extra":
        payload[field] = (*values, values[0])
    elif variant == "duplicate":
        payload[field] = (*values[:-1], values[0])
    else:
        payload[field] = (*values, *values)
    payload["packet_sha256"] = editorial_review_packet_record_sha256(**payload)
    with pytest.raises(ValidationError):
        EditorialReviewPacketV0.model_validate(payload)


def _hash_coherent_binding_tampering(variant: str) -> dict[str, object]:
    payload = real_packet().model_dump(mode="python", exclude={"packet_sha256"})
    artifacts = [dict(item) for item in payload["artifact_catalog"]]
    snapshots = [dict(item) for item in payload["interpretations"]]

    def rehash_snapshot(index: int) -> None:
        values = dict(snapshots[index])
        values.pop("interpretation_snapshot_sha256", None)
        snapshots[index] = {
            **values,
            "interpretation_snapshot_sha256": (
                editorial_interpretation_snapshot_record_sha256(**values)
            ),
        }

    if variant == "manifest_source":
        payload["manifest_source_sha256"] = "a" * 64
    elif variant == "source_path":
        artifacts[1]["source_file"] = "rules/SUBJ-999.yaml"
    elif variant == "interpretation_id":
        snapshots[0]["interpretation_id"] = "IT.PIE.VDPMI2026.INT.SUBJ.999"
        rehash_snapshot(0)
    elif variant == "linked_rule_id":
        snapshots[0]["linked_rule_id"] = "IT.PIE.VDPMI2026.SUBJ.999"
        rehash_snapshot(0)
    elif variant == "linked_rule_version":
        snapshots[0]["linked_rule_version"] = "9.9.9"
        rehash_snapshot(0)
    elif variant == "interpretation_rule_link":
        for field in (
            "linked_rule_id",
            "linked_rule_version",
            "linked_rule_semantic_sha256",
        ):
            snapshots[0][field], snapshots[1][field] = (
                snapshots[1][field],
                snapshots[0][field],
            )
        rehash_snapshot(0)
        rehash_snapshot(1)
    elif variant == "linked_rule_semantic":
        snapshots[0]["linked_rule_semantic_sha256"] = "b" * 64
        rehash_snapshot(0)
    elif variant == "duplicate_semantic":
        snapshots[0]["linked_rule_semantic_sha256"] = snapshots[1][
            "linked_rule_semantic_sha256"
        ]
        rehash_snapshot(0)
    elif variant == "other_rule_semantic":
        snapshots[0]["linked_rule_semantic_sha256"], snapshots[1][
            "linked_rule_semantic_sha256"
        ] = (
            snapshots[1]["linked_rule_semantic_sha256"],
            snapshots[0]["linked_rule_semantic_sha256"],
        )
        rehash_snapshot(0)
        rehash_snapshot(1)
    elif variant == "manifest_semantic_missing":
        artifacts[0]["semantic_sha256"] = None
    elif variant == "rule_semantic_missing":
        artifacts[1]["semantic_sha256"] = None
    else:
        artifacts[-1]["semantic_sha256"] = "c" * 64
    payload["artifact_catalog"] = tuple(artifacts)
    payload["interpretations"] = tuple(snapshots)
    payload["packet_sha256"] = editorial_review_packet_record_sha256(**payload)
    return payload


@pytest.mark.parametrize(
    "variant",
    [
        "manifest_source",
        "source_path",
        "interpretation_id",
        "linked_rule_id",
        "linked_rule_version",
        "interpretation_rule_link",
        "linked_rule_semantic",
        "duplicate_semantic",
        "other_rule_semantic",
        "manifest_semantic_missing",
        "rule_semantic_missing",
        "test_semantic_present",
    ],
)
def test_hash_coherent_packet_binding_tampering_is_rejected(variant: str) -> None:
    with pytest.raises(ValidationError):
        EditorialReviewPacketV0.model_validate(
            _hash_coherent_binding_tampering(variant)
        )
