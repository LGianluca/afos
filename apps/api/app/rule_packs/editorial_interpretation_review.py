from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime

from app.models.editorial_interpretation_review import (
    DECISION_SCHEMA_VERSION,
    PACKET_SCHEMA_VERSION,
    RECORD_SET_SCHEMA_VERSION,
    EditorialInterpretationReviewDecisionV1,
    EditorialInterpretationReviewerActorKind,
    EditorialInterpretationReviewNormativeSourceV1,
    EditorialInterpretationReviewOutcome,
    EditorialInterpretationReviewPacketV1,
    EditorialInterpretationReviewRecordSetStatus,
    EditorialInterpretationReviewRecordSetV1,
    EditorialInterpretationReviewSnapshotV1,
    EditorialInterpretationReviewSourceRefV1,
)
from app.models.rule_packs import DraftRulePackManifest, DraftRulePackValidation
from app.models.rules import LifecycleStatus
from app.rule_packs.canonical import (
    manifest_projection,
    pack_projection,
    semantic_sha256,
)
from app.rule_packs.editorial_interpretation_review_hashes import (
    editorial_interpretation_review_packet_record_sha256,
    editorial_interpretation_review_record_set_record_sha256,
    editorial_interpretation_snapshot_record_sha256,
)
from app.rule_packs.loader import LoadedEditorialDocument, parse_editorial_yaml


class EditorialInterpretationReviewNotProducibleError(ValueError):
    """A structurally valid decision catalog cannot produce a complete record set."""


def build_editorial_interpretation_review_packet(
    draft_validation: DraftRulePackValidation,
    documents: tuple[LoadedEditorialDocument, ...],
    *,
    packet_id: str,
    prepared_at: str,
    prepared_by: str,
) -> EditorialInterpretationReviewPacketV1:
    _exact_strings(packet_id, prepared_at, prepared_by)
    draft = _revalidate_exact(DraftRulePackValidation, draft_validation)
    coherent_documents = _coherent_documents(draft, documents)
    manifest = draft.manifest
    if manifest is None or draft.report.pack_semantic_sha256 is None:
        raise ValueError("draft validation is incomplete")
    if (
        not draft.report.is_structurally_valid
        or manifest.lifecycle_status is not LifecycleStatus.DRAFT
        or not manifest.interpretations
        or any(
            item.status is not LifecycleStatus.DRAFT
            or item.reviewed_by is not None
            or item.decision_record_id is not None
            for item in manifest.interpretations
        )
    ):
        raise ValueError("draft is not eligible for interpretation review")

    snapshots: list[EditorialInterpretationReviewSnapshotV1] = []
    for interpretation in sorted(
        manifest.interpretations,
        key=lambda item: (item.interpretation_id, item.interpretation_version),
    ):
        values = {
            "interpretation_id": interpretation.interpretation_id,
            "interpretation_version": interpretation.interpretation_version,
            "lifecycle_status": interpretation.status,
            "authored_by": interpretation.authored_by,
            "title": interpretation.title,
            "rationale": interpretation.rationale,
            "source_references": tuple(
                EditorialInterpretationReviewSourceRefV1(
                    source_id=item.source_id,
                    source_version=item.source_version,
                    locator=item.locator,
                )
                for item in sorted(
                    interpretation.source_refs,
                    key=lambda item: (
                        item.source_id,
                        item.source_version,
                        item.locator,
                    ),
                )
            ),
        }
        snapshots.append(
            EditorialInterpretationReviewSnapshotV1(
                **values,  # type: ignore[arg-type]
                interpretation_snapshot_sha256=(
                    editorial_interpretation_snapshot_record_sha256(**values)
                ),
            )
        )

    manifest_document = coherent_documents["manifest.yaml"]
    values = {
        "schema_version": PACKET_SCHEMA_VERSION,
        "packet_id": packet_id,
        "prepared_at": prepared_at,
        "prepared_by": prepared_by,
        "pack_id": manifest.pack_id,
        "pack_version": manifest.pack_version,
        "measure_id": manifest.measure_id,
        "measure_version": manifest.measure_version,
        "manifest_source_sha256": manifest_document.source_sha256,
        "pack_semantic_sha256": draft.report.pack_semantic_sha256,
        "normative_sources": tuple(
            EditorialInterpretationReviewNormativeSourceV1(
                source_id=item.source_id,
                source_version=item.source_version,
                content_sha256=item.content_sha256,
            )
            for item in sorted(
                manifest.normative_sources,
                key=lambda item: (item.source_id, item.source_version),
            )
        ),
        "interpretations": tuple(snapshots),
    }
    return EditorialInterpretationReviewPacketV1(
        **values,  # type: ignore[arg-type]
        packet_sha256=editorial_interpretation_review_packet_record_sha256(**values),
    )


def build_editorial_interpretation_review_record_set(
    packet: EditorialInterpretationReviewPacketV1,
    decisions: tuple[EditorialInterpretationReviewDecisionV1, ...],
    *,
    record_set_id: str,
    recorded_at: str,
    recorded_by: str,
) -> EditorialInterpretationReviewRecordSetV1:
    _exact_strings(record_set_id, recorded_at, recorded_by)
    trusted_packet = _revalidate_exact(EditorialInterpretationReviewPacketV1, packet)
    if type(decisions) is not tuple:
        raise TypeError("decisions must be a built-in tuple")
    trusted_decisions = tuple(
        _revalidate_exact(EditorialInterpretationReviewDecisionV1, item)
        for item in decisions
    )
    snapshot_keys = tuple(
        (item.interpretation_id, item.interpretation_version)
        for item in trusted_packet.interpretations
    )
    decision_keys = tuple(
        (item.interpretation_id, item.interpretation_version)
        for item in trusted_decisions
    )
    if len(decision_keys) != len(set(decision_keys)) or set(decision_keys) != set(
        snapshot_keys
    ):
        raise EditorialInterpretationReviewNotProducibleError(
            "decision catalog does not cover the packet exactly"
        )
    ordered = tuple(
        sorted(
            trusted_decisions,
            key=lambda item: (item.interpretation_id, item.interpretation_version),
        )
    )
    snapshots = {
        (item.interpretation_id, item.interpretation_version): item
        for item in trusted_packet.interpretations
    }
    try:
        prepared = _utc(trusted_packet.prepared_at)
        recorded = _utc(recorded_at)
    except Exception as exc:
        raise ValueError("record set timestamp is invalid") from exc
    if recorded < prepared:
        raise EditorialInterpretationReviewNotProducibleError(
            "record set timestamp precedes packet timestamp"
        )
    for decision in ordered:
        snapshot = snapshots[(decision.interpretation_id, decision.interpretation_version)]
        if (
            decision.packet_id != trusted_packet.packet_id
            or not hmac.compare_digest(decision.packet_sha256, trusted_packet.packet_sha256)
            or not hmac.compare_digest(
                decision.interpretation_snapshot_sha256,
                snapshot.interpretation_snapshot_sha256,
            )
            or decision.reviewer_id == snapshot.authored_by
            or _utc(decision.reviewed_at) < prepared
            or _utc(decision.reviewed_at) > recorded
        ):
            raise EditorialInterpretationReviewNotProducibleError(
                "decision binding does not match the packet"
            )

    counts = {
        outcome: sum(item.outcome is outcome for item in ordered)
        for outcome in EditorialInterpretationReviewOutcome
    }
    values = {
        "schema_version": RECORD_SET_SCHEMA_VERSION,
        "record_set_id": record_set_id,
        "recorded_at": recorded_at,
        "recorded_by": recorded_by,
        "status": EditorialInterpretationReviewRecordSetStatus.COMPLETED,
        "packet": trusted_packet,
        "decisions": ordered,
        "approved_count": counts[EditorialInterpretationReviewOutcome.APPROVED],
        "changes_requested_count": counts[
            EditorialInterpretationReviewOutcome.CHANGES_REQUESTED
        ],
        "rejected_count": counts[EditorialInterpretationReviewOutcome.REJECTED],
    }
    return EditorialInterpretationReviewRecordSetV1(
        **values,  # type: ignore[arg-type]
        record_set_sha256=(
            editorial_interpretation_review_record_set_record_sha256(**values)
        ),
    )


def build_editorial_interpretation_review_decision(
    *,
    packet: EditorialInterpretationReviewPacketV1,
    interpretation_id: str,
    interpretation_version: str,
    reviewer_actor_kind: EditorialInterpretationReviewerActorKind,
    reviewer_id: str,
    reviewer_platform: str | None,
    reviewer_model_id: str | None,
    reviewed_at: str,
    outcome: EditorialInterpretationReviewOutcome,
    rationale: str,
) -> EditorialInterpretationReviewDecisionV1:
    """Build one hash-coherent decision; useful to external decision producers."""
    from app.rule_packs.editorial_interpretation_review_hashes import (
        editorial_interpretation_review_decision_record_sha256,
    )

    _exact_strings(
        interpretation_id,
        interpretation_version,
        reviewer_id,
        reviewed_at,
        rationale,
    )
    if reviewer_platform is not None and type(reviewer_platform) is not str:
        raise TypeError("reviewer platform type is invalid")
    if reviewer_model_id is not None and type(reviewer_model_id) is not str:
        raise TypeError("reviewer model type is invalid")
    if type(reviewer_actor_kind) is not EditorialInterpretationReviewerActorKind:
        raise TypeError("reviewer actor kind type is invalid")
    if type(outcome) is not EditorialInterpretationReviewOutcome:
        raise TypeError("review outcome type is invalid")
    trusted_packet = _revalidate_exact(EditorialInterpretationReviewPacketV1, packet)
    snapshots = {
        (item.interpretation_id, item.interpretation_version): item
        for item in trusted_packet.interpretations
    }
    try:
        snapshot = snapshots[(interpretation_id, interpretation_version)]
    except KeyError as exc:
        raise EditorialInterpretationReviewNotProducibleError(
            "decision references an unexpected interpretation"
        ) from exc
    if reviewer_id == snapshot.authored_by:
        raise EditorialInterpretationReviewNotProducibleError(
            "reviewer must differ from interpretation author"
        )
    if _utc(reviewed_at) < _utc(trusted_packet.prepared_at):
        raise EditorialInterpretationReviewNotProducibleError(
            "decision timestamp precedes packet timestamp"
        )
    values = {
        "schema_version": DECISION_SCHEMA_VERSION,
        "packet_id": trusted_packet.packet_id,
        "packet_sha256": trusted_packet.packet_sha256,
        "interpretation_id": interpretation_id,
        "interpretation_version": interpretation_version,
        "interpretation_snapshot_sha256": snapshot.interpretation_snapshot_sha256,
        "reviewer_actor_kind": reviewer_actor_kind,
        "reviewer_id": reviewer_id,
        "reviewer_platform": reviewer_platform,
        "reviewer_model_id": reviewer_model_id,
        "reviewed_at": reviewed_at,
        "outcome": outcome,
        "rationale": rationale,
    }
    return EditorialInterpretationReviewDecisionV1(
        **values,  # type: ignore[arg-type]
        decision_sha256=(
            editorial_interpretation_review_decision_record_sha256(**values)
        ),
    )


def _coherent_documents(
    draft: DraftRulePackValidation,
    documents: tuple[LoadedEditorialDocument, ...],
) -> dict[str, LoadedEditorialDocument]:
    if type(documents) is not tuple or any(
        type(item) is not LoadedEditorialDocument for item in documents
    ):
        raise TypeError("documents must be a built-in tuple of exact document values")
    manifest = draft.manifest
    if manifest is None:
        raise ValueError("draft validation has no manifest")
    expected_paths = {
        "manifest.yaml",
        *(item.path for item in manifest.rule_files),
        *(item.path for item in manifest.test_vector_files),
    }
    document_map = {item.source_file: item for item in documents}
    artifact_map = {item.source_file: item for item in draft.report.artifact_digests}
    if (
        len(document_map) != len(documents)
        or set(document_map) != expected_paths
        or set(artifact_map) != expected_paths
    ):
        raise ValueError("declared document catalog is incoherent")
    for path in sorted(expected_paths):
        document = document_map[path]
        artifact = artifact_map[path]
        actual = hashlib.sha256(document.content).hexdigest()
        if not (
            hmac.compare_digest(actual, document.source_sha256)
            and hmac.compare_digest(actual, artifact.source_sha256)
        ):
            raise ValueError("declared document digest is incoherent")
    parsed_manifest = DraftRulePackManifest.model_validate(
        parse_editorial_yaml(
            document_map["manifest.yaml"].content, source_file="manifest.yaml"
        )
    )
    parsed_manifest = DraftRulePackManifest.model_validate_json(
        parsed_manifest.model_dump_json()
    )
    manifest_artifact = artifact_map["manifest.yaml"]
    if (
        parsed_manifest != manifest
        or manifest_artifact.semantic_sha256 is None
        or not hmac.compare_digest(
            semantic_sha256(manifest_projection(manifest)),
            manifest_artifact.semantic_sha256,
        )
        or draft.report.pack_semantic_sha256 is None
        or not hmac.compare_digest(
            semantic_sha256(pack_projection(manifest, draft.compiled_rules)),
            draft.report.pack_semantic_sha256,
        )
    ):
        raise ValueError("draft semantic binding is incoherent")
    return document_map


def _revalidate_exact(model_type, value):
    if type(value) is not model_type:
        raise TypeError("input type is invalid")
    return model_type.model_validate_json(value.model_dump_json(warnings="error"))


def _exact_strings(*values: object) -> None:
    if any(type(value) is not str for value in values):
        raise TypeError("metadata must use exact built-in strings")


def _utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
