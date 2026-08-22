from __future__ import annotations

import json
from pathlib import Path

from app.models.editorial_interpretation_review import (
    EditorialInterpretationReviewDecisionV1,
    EditorialInterpretationReviewerActorKind,
    EditorialInterpretationReviewOutcome,
    EditorialInterpretationReviewPacketV1,
    EditorialInterpretationReviewRecordSetV1,
)
from app.api.rule_packs.candidate import load_declared_candidate_documents
from app.api.rule_packs.editorial_interpretation_review import (
    build_editorial_interpretation_review_decision,
    build_editorial_interpretation_review_packet,
    build_editorial_interpretation_review_record_set,
)
from app.api.rule_packs.validator import validate_draft_rule_pack


def write_manifest_only_pack(root: Path, count: int = 3) -> Path:
    root.mkdir(parents=True)
    sources = [
        {
            "source_id": "IT.NAT.TEST.LAW",
            "source_version": "LAW-1",
            "title": "Synthetic official law",
            "source_type": "OFFICIAL_DOCUMENT",
            "official_uri": "https://example.invalid/law",
            "publication_date": "2026-01-01",
            "retrieved_at": "2026-08-10T12:00:00+02:00",
            "verification_status": "VERIFIED",
            "content_sha256": "a" * 64,
        },
        {
            "source_id": "IT.NAT.TEST.AMENDMENT",
            "source_version": "AMENDMENT-1",
            "title": "Synthetic official amendment",
            "source_type": "OFFICIAL_DOCUMENT",
            "official_uri": "https://example.invalid/amendment",
            "publication_date": "2026-02-01",
            "retrieved_at": "2026-08-10T12:00:00+02:00",
            "verification_status": "VERIFIED",
            "content_sha256": "b" * 64,
        },
    ]
    interpretations = []
    for index in range(1, count + 1):
        source_refs = [
            {
                "source_id": "IT.NAT.TEST.LAW",
                "source_version": "LAW-1",
                "locator": f"Article {index}",
            }
        ]
        if index == count:
            source_refs.append(
                {
                    "source_id": "IT.NAT.TEST.AMENDMENT",
                    "source_version": "AMENDMENT-1",
                    "locator": "Article 2, subsequent amendment",
                }
            )
        interpretations.append(
            {
                "interpretation_id": f"IT.NAT.TEST.INT.SUBJ.{index:03d}",
                "interpretation_version": "0.1.0",
                "title": f"Synthetic interpretation {index}",
                "status": "DRAFT",
                "source_refs": source_refs,
                "rationale": f"Bounded synthetic rationale {index}.",
                "authored_by": "SYNTHETIC_AUTHOR",
                "reviewed_by": None,
                "decision_record_id": None,
            }
        )
    manifest = {
        "schema_version": "afos.rule-pack/v0",
        "pack_id": "IT.NAT.TEST",
        "pack_version": "0.1.0",
        "measure_id": "IT.NAT.TEST",
        "measure_version": "LEGAL_BASELINE_1",
        "country": "IT",
        "jurisdiction": "IT",
        "locale": "it-IT",
        "title": "Synthetic national manifest-only pack",
        "lifecycle_status": "DRAFT",
        "binding_level": "UNVALIDATED",
        "effective_from": "2026-01-01",
        "effective_to": None,
        "measure_owner": "SYNTHETIC_AUTHOR",
        "reviewer": None,
        "normative_sources": sources,
        "interpretations": interpretations,
        "rule_files": [],
        "test_vector_files": [],
    }
    (root / "manifest.yaml").write_bytes(
        json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    )
    return root


def packet_for(root: Path, count: int = 3) -> EditorialInterpretationReviewPacketV1:
    pack_root = write_manifest_only_pack(root, count)
    draft = validate_draft_rule_pack(pack_root)
    documents = load_declared_candidate_documents(pack_root, draft)
    return build_editorial_interpretation_review_packet(
        draft,
        documents,
        packet_id="IT.NAT.TEST.REVIEW.PACKET.001",
        prepared_at="2026-08-10T10:00:00Z",
        prepared_by="AFOS_PACKET_PREPARER",
    )


def decision_for(
    packet: EditorialInterpretationReviewPacketV1,
    index: int,
    *,
    outcome: EditorialInterpretationReviewOutcome = (
        EditorialInterpretationReviewOutcome.APPROVED
    ),
    actor_kind: EditorialInterpretationReviewerActorKind = (
        EditorialInterpretationReviewerActorKind.HUMAN
    ),
    reviewer_id: str = "SYNTHETIC_REVIEWER",
    platform: str | None = None,
    model_id: str | None = None,
    reviewed_at: str = "2026-08-10T11:00:00Z",
    rationale: str = "Synthetic independent editorial rationale.",
) -> EditorialInterpretationReviewDecisionV1:
    snapshot = packet.interpretations[index]
    return build_editorial_interpretation_review_decision(
        packet=packet,
        interpretation_id=snapshot.interpretation_id,
        interpretation_version=snapshot.interpretation_version,
        reviewer_actor_kind=actor_kind,
        reviewer_id=reviewer_id,
        reviewer_platform=platform,
        reviewer_model_id=model_id,
        reviewed_at=reviewed_at,
        outcome=outcome,
        rationale=rationale,
    )


def record_set_for(
    packet: EditorialInterpretationReviewPacketV1,
    decisions: tuple[EditorialInterpretationReviewDecisionV1, ...] | None = None,
) -> EditorialInterpretationReviewRecordSetV1:
    supplied = decisions or tuple(
        decision_for(packet, index) for index in range(len(packet.interpretations))
    )
    return build_editorial_interpretation_review_record_set(
        packet,
        supplied,
        record_set_id="IT.NAT.TEST.REVIEW.RECORD-SET.001",
        recorded_at="2026-08-10T12:00:00Z",
        recorded_by="AFOS_RECORD_SET_RECORDER",
    )
