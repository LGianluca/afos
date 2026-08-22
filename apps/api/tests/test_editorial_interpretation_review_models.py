from __future__ import annotations

from pathlib import Path

import pytest
from editorial_interpretation_review_builders import (
    decision_for,
    packet_for,
    record_set_for,
)
from pydantic import ValidationError

from app.models.editorial_interpretation_review import (
    EditorialInterpretationReviewDecisionV1,
    EditorialInterpretationReviewerActorKind,
    EditorialInterpretationReviewPacketV1,
    EditorialInterpretationReviewRecordSetV1,
)
from app.rule_packs.editorial_interpretation_review import (
    EditorialInterpretationReviewNotProducibleError,
)


def test_packet_decision_and_record_set_round_trip(tmp_path: Path) -> None:
    packet = packet_for(tmp_path / "pack")
    decision = decision_for(packet, 0)
    record_set = record_set_for(packet)

    assert (
        EditorialInterpretationReviewPacketV1.model_validate_json(packet.model_dump_json())
        == packet
    )
    assert (
        EditorialInterpretationReviewDecisionV1.model_validate_json(decision.model_dump_json())
        == decision
    )
    assert (
        EditorialInterpretationReviewRecordSetV1.model_validate_json(record_set.model_dump_json())
        == record_set
    )
    assert record_set.status.value == "COMPLETED"


@pytest.mark.parametrize(
    ("platform", "model_id"),
    [("OpenAI", "model"), ("OpenAI", None), (None, "model")],
)
def test_human_forbids_platform_and_model(
    tmp_path: Path, platform: str | None, model_id: str | None
) -> None:
    packet = packet_for(tmp_path / "pack", 1)
    with pytest.raises(ValidationError, match="actor kind"):
        decision_for(packet, 0, platform=platform, model_id=model_id)


@pytest.mark.parametrize(("platform", "model_id"), [(None, "model"), ("OpenAI", None)])
def test_automated_system_requires_platform_and_model(
    tmp_path: Path, platform: str | None, model_id: str | None
) -> None:
    packet = packet_for(tmp_path / "pack", 1)
    with pytest.raises(ValidationError, match="actor kind"):
        decision_for(
            packet,
            0,
            actor_kind=EditorialInterpretationReviewerActorKind.AUTOMATED_SYSTEM,
            platform=platform,
            model_id=model_id,
        )


@pytest.mark.parametrize(("platform", "model_id"), [(" ", "model"), ("OpenAI", " ")])
def test_automated_system_rejects_blank_platform_or_model(
    tmp_path: Path, platform: str, model_id: str
) -> None:
    packet = packet_for(tmp_path / "pack", 1)
    with pytest.raises(ValidationError, match="canonical Unicode"):
        decision_for(
            packet,
            0,
            actor_kind=EditorialInterpretationReviewerActorKind.AUTOMATED_SYSTEM,
            platform=platform,
            model_id=model_id,
        )


def test_automated_system_metadata_is_retained(tmp_path: Path) -> None:
    packet = packet_for(tmp_path / "pack", 1)
    decision = decision_for(
        packet,
        0,
        actor_kind=EditorialInterpretationReviewerActorKind.AUTOMATED_SYSTEM,
        reviewer_id="YEPA_RESEARCH_LLM_REVIEWER",
        platform="OpenAI",
        model_id="synthetic-model-id",
    )
    assert decision.reviewer_platform == "OpenAI"
    assert decision.reviewer_model_id == "synthetic-model-id"


def test_author_cannot_review_own_snapshot(tmp_path: Path) -> None:
    packet = packet_for(tmp_path / "pack", 1)
    with pytest.raises(EditorialInterpretationReviewNotProducibleError):
        decision_for(packet, 0, reviewer_id="SYNTHETIC_AUTHOR")


def test_decision_cannot_predate_packet(tmp_path: Path) -> None:
    packet = packet_for(tmp_path / "pack", 1)
    with pytest.raises(EditorialInterpretationReviewNotProducibleError):
        decision_for(packet, 0, reviewed_at="2026-08-10T09:59:59Z")


@pytest.mark.parametrize("rationale", ["e\u0301", "safe\u202etext", "text\x00"])
def test_ambiguous_unicode_is_rejected(tmp_path: Path, rationale: str) -> None:
    packet = packet_for(tmp_path / "pack", 1)
    with pytest.raises(ValidationError, match="canonical Unicode"):
        decision_for(packet, 0, rationale=rationale)
