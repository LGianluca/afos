from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from editorial_interpretation_review_builders import decision_for, packet_for, record_set_for
from pydantic import ValidationError

from app.models.editorial_interpretation_review import PACKET_SCHEMA_VERSION
from app.models.editorial_review_application import (
    AUTHORIZED_PACKET_SHA256,
    AUTHORIZED_RECORD_SET_SHA256,
)
from app.api.rule_packs.canonical import canonicalize_semantic_projection
from app.api.rule_packs.editorial_interpretation_review import (
    EditorialInterpretationReviewNotProducibleError,
    build_editorial_interpretation_review_record_set,
)
from app.api.rule_packs.editorial_interpretation_review_hashes import (
    editorial_interpretation_review_decision_projection,
    editorial_interpretation_review_packet_projection,
    editorial_interpretation_review_record_set_projection,
    editorial_interpretation_snapshot_projection,
)


def test_synthetic_hash_goldens_and_piemonte_v0_goldens_are_preserved(
    tmp_path: Path,
) -> None:
    packet = packet_for(tmp_path / "pack")
    decision = decision_for(packet, 0)
    record_set = record_set_for(packet)

    assert packet.packet_sha256 == (
        "397efae6a14f12ba8d0182d0e1efd82da0739df9d2951ffdaeeb14bc375751d0"
    )
    assert decision.decision_sha256 == (
        "63336e67b756d1ffa92337fd3b7262b852db897b8bcaeb5ae0d024f115265e7c"
    )
    assert record_set.record_set_sha256 == (
        "cf311ab7cc95a2d7c62e3805b36a1c23afd033e3d5587aee4acdc9524942d2f9"
    )
    assert AUTHORIZED_PACKET_SHA256 == (
        "b546bb826a714091bbb03eefcfa6ab10ca369948b389a3364d8accad27c3180f"
    )
    assert AUTHORIZED_RECORD_SET_SHA256 == (
        "52fa65dfa05bc248ac7ed479c5c2a67509aa0a206d3d25fd7adf6518f8a9d547"
    )


@pytest.mark.parametrize(
    "field",
    ["title", "rationale", "interpretation_version", "source_references"],
)
def test_snapshot_content_changes_invalidate_hash(tmp_path: Path, field: str) -> None:
    packet = packet_for(tmp_path / "pack", 1)
    snapshot = packet.interpretations[0]
    values = snapshot.model_dump(mode="python")
    if field == "source_references":
        reference = snapshot.source_references[0]
        values[field] = (reference.model_copy(update={"locator": "changed locator"}),)
    else:
        values[field] = "9.9.9" if field == "interpretation_version" else "changed"
    with pytest.raises(ValidationError, match="snapshot hash mismatch"):
        type(snapshot).model_validate(values)


@pytest.mark.parametrize("field", ["manifest_source_sha256", "pack_semantic_sha256"])
def test_pack_anchor_changes_invalidate_packet_hash(tmp_path: Path, field: str) -> None:
    packet = packet_for(tmp_path / "pack", 1)
    values = packet.model_dump(mode="python")
    values[field] = "f" * 64
    with pytest.raises(ValidationError, match="packet hash mismatch"):
        type(packet).model_validate(values)


def test_source_digest_change_invalidates_existing_decision_binding(tmp_path: Path) -> None:
    packet = packet_for(tmp_path / "pack", 1)
    decision = decision_for(packet, 0)
    source = packet.normative_sources[0]
    packet_values = packet.model_dump(mode="python", exclude={"packet_sha256"})
    packet_values["normative_sources"] = (
        source.model_copy(update={"content_sha256": "f" * 64}),
        *packet.normative_sources[1:],
    )
    from app.models.editorial_interpretation_review import (
        EditorialInterpretationReviewPacketV1,
    )
    from app.api.rule_packs.editorial_interpretation_review_hashes import (
        editorial_interpretation_review_packet_record_sha256,
    )

    changed = EditorialInterpretationReviewPacketV1(
        **packet_values,
        packet_sha256=editorial_interpretation_review_packet_record_sha256(
            **packet_values
        ),
    )
    with pytest.raises(EditorialInterpretationReviewNotProducibleError):
        build_editorial_interpretation_review_record_set(
            changed,
            (decision,),
            record_set_id="RECORD.SET",
            recorded_at="2026-08-10T12:00:00Z",
            recorded_by="RECORDER",
        )


def test_four_domain_separators_and_goldens_have_independent_preimages(
    tmp_path: Path,
) -> None:
    packet = packet_for(tmp_path / "pack")
    snapshot = packet.interpretations[0]
    decision = decision_for(packet, 0)
    record_set = record_set_for(packet)

    snapshot_payload = snapshot.model_dump(
        mode="python", exclude={"interpretation_snapshot_sha256"}
    )
    packet_payload = packet.model_dump(mode="python", exclude={"packet_sha256"})
    decision_payload = decision.model_dump(mode="python", exclude={"decision_sha256"})
    record_payload = record_set.model_dump(mode="python", exclude={"record_set_sha256"})
    cases = (
        (
            "editorial-interpretation-snapshot",
            PACKET_SCHEMA_VERSION,
            snapshot_payload,
            snapshot.interpretation_snapshot_sha256,
        ),
        (
            "editorial-interpretation-review-packet",
            packet.schema_version,
            packet_payload,
            packet.packet_sha256,
        ),
        (
            "editorial-interpretation-review-decision",
            decision.schema_version,
            decision_payload,
            decision.decision_sha256,
        ),
        (
            "editorial-interpretation-review-record-set",
            record_set.schema_version,
            record_payload,
            record_set.record_set_sha256,
        ),
    )
    independent = tuple(
        hashlib.sha256(
            canonicalize_semantic_projection(
                {
                    "hash_contract": "afos.sha256/v0",
                    "artifact_type": domain,
                    "schema_version": schema,
                    "payload": payload,
                }
            )
        ).hexdigest()
        for domain, schema, payload, _expected in cases
    )
    assert independent == tuple(expected for *_rest, expected in cases)
    assert len(set(independent)) == 4


def test_every_v1_artifact_field_except_own_hash_is_in_its_projection(
    tmp_path: Path,
) -> None:
    packet = packet_for(tmp_path / "pack")
    snapshot = packet.interpretations[0]
    decision = decision_for(packet, 0)
    record_set = record_set_for(packet)
    cases = (
        (
            snapshot,
            "interpretation_snapshot_sha256",
            editorial_interpretation_snapshot_projection,
        ),
        (packet, "packet_sha256", editorial_interpretation_review_packet_projection),
        (
            decision,
            "decision_sha256",
            editorial_interpretation_review_decision_projection,
        ),
        (
            record_set,
            "record_set_sha256",
            editorial_interpretation_review_record_set_projection,
        ),
    )
    for artifact, own_hash, projection in cases:
        values = artifact.model_dump(mode="python", exclude={own_hash})
        assert set(projection(**values)) == set(values)
