from __future__ import annotations

from pathlib import Path

from editorial_interpretation_review_builders import (
    decision_for,
    packet_for,
    record_set_for,
)

from app.models.editorial_interpretation_review import (
    EditorialInterpretationReviewOutcome,
)
from app.models.editorial_interpretation_review_application import (
    EditorialInterpretationReviewApplicationPlanV1,
)
from app.api.rule_packs.candidate import load_declared_candidate_documents
from app.api.rule_packs.editorial_interpretation_review_application import (
    build_editorial_interpretation_review_application_plan,
)
from app.api.rule_packs.validator import validate_draft_rule_pack


def application_inputs(
    root: Path,
    count: int = 3,
    outcomes: tuple[EditorialInterpretationReviewOutcome, ...] | None = None,
):
    packet = packet_for(root, count)
    supplied_outcomes = outcomes or tuple(
        EditorialInterpretationReviewOutcome.APPROVED for _ in range(count)
    )
    decisions = tuple(
        decision_for(
            packet,
            index,
            outcome=outcome,
            reviewer_id=f"SYNTHETIC_REVIEWER_{index + 1}",
            reviewed_at=f"2026-08-10T11:{index:02d}:00Z",
        )
        for index, outcome in enumerate(supplied_outcomes)
    )
    record_set = record_set_for(packet, decisions)
    draft = validate_draft_rule_pack(root)
    documents = load_declared_candidate_documents(root, draft)
    return draft, documents, packet, record_set


def application_plan_for(
    root: Path,
    count: int = 3,
) -> EditorialInterpretationReviewApplicationPlanV1:
    draft, documents, packet, record_set = application_inputs(root, count)
    return build_editorial_interpretation_review_application_plan(
        draft,
        documents,
        packet,
        record_set,
        plan_id="IT.NAT.TEST.REVIEW.APPLICATION-PLAN.001",
        target_pack_version="0.1.1",
        planned_at="2026-08-10T13:00:00Z",
        planned_by="AFOS_APPLICATION_PLANNER",
    )
