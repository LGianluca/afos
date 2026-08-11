from __future__ import annotations

from datetime import UTC, datetime

from app.models.editorial_interpretation_review import (
    EditorialInterpretationReviewOutcome,
    EditorialInterpretationReviewPacketV1,
    EditorialInterpretationReviewRecordSetStatus,
    EditorialInterpretationReviewRecordSetV1,
)
from app.models.editorial_interpretation_review_application import (
    APPLICATION_PLAN_SCHEMA_VERSION,
    EditorialInterpretationReviewApplicationChangeV1,
    EditorialInterpretationReviewApplicationPlanStatus,
    EditorialInterpretationReviewApplicationPlanV1,
)
from app.models.rule_packs import DraftRulePackValidation
from app.models.rules import LifecycleStatus
from app.rule_packs.editorial_interpretation_review import (
    build_editorial_interpretation_review_packet,
)
from app.rule_packs.editorial_interpretation_review_application_hashes import (
    editorial_interpretation_review_application_plan_record_sha256,
)
from app.rule_packs.loader import LoadedEditorialDocument


class EditorialInterpretationReviewApplicationPlanNotProducibleError(ValueError):
    """Valid review inputs cannot authorize an application plan."""


def build_editorial_interpretation_review_application_plan(
    draft_validation: DraftRulePackValidation,
    documents: tuple[LoadedEditorialDocument, ...],
    packet: EditorialInterpretationReviewPacketV1,
    record_set: EditorialInterpretationReviewRecordSetV1,
    *,
    plan_id: str,
    target_pack_version: str,
    planned_at: str,
    planned_by: str,
) -> EditorialInterpretationReviewApplicationPlanV1:
    _exact_strings(plan_id, target_pack_version, planned_at, planned_by)
    draft = _revalidate_exact(DraftRulePackValidation, draft_validation)
    trusted_packet = _revalidate_exact(EditorialInterpretationReviewPacketV1, packet)
    trusted_record_set = _revalidate_exact(
        EditorialInterpretationReviewRecordSetV1, record_set
    )
    manifest = draft.manifest
    if manifest is None or draft.report.pack_semantic_sha256 is None:
        raise ValueError("draft validation is incomplete")
    if (
        type(documents) is not tuple
        or any(type(item) is not LoadedEditorialDocument for item in documents)
    ):
        raise TypeError("documents must be a built-in tuple of exact document values")
    if (
        manifest.rule_files
        or manifest.test_vector_files
        or draft.compiled_rules
        or len(documents) != 1
        or documents[0].source_file != "manifest.yaml"
    ):
        raise EditorialInterpretationReviewApplicationPlanNotProducibleError(
            "application plan requires a manifest-only Rule Pack"
        )
    if (
        trusted_record_set.status
        is not EditorialInterpretationReviewRecordSetStatus.COMPLETED
        or trusted_record_set.packet != trusted_packet
        or trusted_record_set.record_set_sha256 is None
    ):
        raise EditorialInterpretationReviewApplicationPlanNotProducibleError(
            "record set does not belong to the packet"
        )
    if any(
        decision.outcome is not EditorialInterpretationReviewOutcome.APPROVED
        for decision in trusted_record_set.decisions
    ):
        raise EditorialInterpretationReviewApplicationPlanNotProducibleError(
            "record set is not fully approved"
        )
    if any(
        item.status is not LifecycleStatus.DRAFT
        or item.reviewed_by is not None
        or item.decision_record_id is not None
        for item in manifest.interpretations
    ):
        raise EditorialInterpretationReviewApplicationPlanNotProducibleError(
            "current interpretations are not an unmodified draft"
        )

    try:
        rebuilt = build_editorial_interpretation_review_packet(
            draft,
            documents,
            packet_id=trusted_packet.packet_id,
            prepared_at=trusted_packet.prepared_at,
            prepared_by=trusted_packet.prepared_by,
        )
    except Exception as exc:
        raise EditorialInterpretationReviewApplicationPlanNotProducibleError(
            "current Rule Pack cannot reproduce the packet"
        ) from exc
    if rebuilt != trusted_packet:
        raise EditorialInterpretationReviewApplicationPlanNotProducibleError(
            "current Rule Pack does not match the packet snapshot"
        )

    current_version = _semver(manifest.pack_version)
    target_version = _semver(target_pack_version)
    if target_version != (current_version[0], current_version[1], current_version[2] + 1):
        raise EditorialInterpretationReviewApplicationPlanNotProducibleError(
            "target pack version is not the next patch version"
        )
    try:
        if _utc(planned_at) < _utc(trusted_record_set.recorded_at):
            raise EditorialInterpretationReviewApplicationPlanNotProducibleError(
                "application plan timestamp precedes record set timestamp"
            )
    except EditorialInterpretationReviewApplicationPlanNotProducibleError:
        raise
    except Exception as exc:
        raise ValueError("application plan timestamp is invalid") from exc

    snapshots = {
        (item.interpretation_id, item.interpretation_version): item
        for item in trusted_packet.interpretations
    }
    changes: list[EditorialInterpretationReviewApplicationChangeV1] = []
    for decision in trusted_record_set.decisions:
        snapshot = snapshots[(decision.interpretation_id, decision.interpretation_version)]
        if not decision.reviewer_id or decision.reviewer_id == snapshot.authored_by:
            raise EditorialInterpretationReviewApplicationPlanNotProducibleError(
                "reviewer is not independent from the author"
            )
        changes.append(
            EditorialInterpretationReviewApplicationChangeV1(
                interpretation_id=decision.interpretation_id,
                interpretation_version=decision.interpretation_version,
                interpretation_snapshot_sha256=(
                    decision.interpretation_snapshot_sha256
                ),
                decision_sha256=decision.decision_sha256,
                current_status=LifecycleStatus.DRAFT,
                target_status=LifecycleStatus.APPROVED,
                reviewed_by=decision.reviewer_id,
                decision_record_id=decision.decision_sha256,
            )
        )
    ordered_changes = tuple(
        sorted(
            changes,
            key=lambda item: (item.interpretation_id, item.interpretation_version),
        )
    )
    values = {
        "schema_version": APPLICATION_PLAN_SCHEMA_VERSION,
        "plan_id": plan_id,
        "planned_at": planned_at,
        "planned_by": planned_by,
        "packet_id": trusted_packet.packet_id,
        "packet_sha256": trusted_packet.packet_sha256,
        "record_set_id": trusted_record_set.record_set_id,
        "record_set_sha256": trusted_record_set.record_set_sha256,
        "pack_id": manifest.pack_id,
        "current_pack_version": manifest.pack_version,
        "target_pack_version": target_pack_version,
        "measure_id": manifest.measure_id,
        "measure_version": manifest.measure_version,
        "current_manifest_source_sha256": documents[0].source_sha256,
        "current_pack_semantic_sha256": draft.report.pack_semantic_sha256,
        "interpretation_count": len(ordered_changes),
        "changes": ordered_changes,
        "status": (
            EditorialInterpretationReviewApplicationPlanStatus.READY_FOR_DELIBERATE_APPLICATION
        ),
    }
    return EditorialInterpretationReviewApplicationPlanV1(
        **values,  # type: ignore[arg-type]
        application_plan_sha256=(
            editorial_interpretation_review_application_plan_record_sha256(**values)
        ),
    )


def _revalidate_exact(model_type, value):
    if type(value) is not model_type:
        raise TypeError("input type is invalid")
    return model_type.model_validate_json(value.model_dump_json(warnings="error"))


def _exact_strings(*values: object) -> None:
    if any(type(value) is not str for value in values):
        raise TypeError("metadata must use exact built-in strings")


def _semver(value: str) -> tuple[int, int, int]:
    parts = value.split(".")
    if (
        len(parts) != 3
        or any(not part.isascii() or not part.isdecimal() for part in parts)
        or any(len(part) > 1 and part.startswith("0") for part in parts)
    ):
        raise EditorialInterpretationReviewApplicationPlanNotProducibleError(
            "pack version is not canonical SemVer"
        )
    return tuple(int(part) for part in parts)  # type: ignore[return-value]


def _utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
