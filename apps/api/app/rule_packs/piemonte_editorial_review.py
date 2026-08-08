from __future__ import annotations

import hashlib
import hmac
import re
from datetime import UTC, datetime

from afos_api.rule_packs.canonical import (
    editorial_rule_projection,
    manifest_projection,
    pack_projection,
    semantic_sha256,
)
from afos_api.rule_packs.editorial_review_hashes import (
    editorial_interpretation_snapshot_record_sha256,
    editorial_review_packet_record_sha256,
    editorial_review_record_set_record_sha256,
)
from afos_api.rule_packs.editorial_review_models import (
    EDITORIAL_REVIEW_CONTRACT_VERSION,
    EXPECTED_ARTIFACT_COUNT,
    EXPECTED_INTERPRETATION_COUNT,
    EXPECTED_MEASURE_ID,
    EXPECTED_MEASURE_VERSION,
    EXPECTED_PACK_ID,
    EXPECTED_PACK_VERSION,
    FINDING_MESSAGES,
    EditorialInterpretationSnapshotV0,
    EditorialReviewArtifactV0,
    EditorialReviewDecision,
    EditorialReviewDecisionV0,
    EditorialReviewFinding,
    EditorialReviewFindingCode,
    EditorialReviewNormativeSourceV0,
    EditorialReviewOutcomeStatus,
    EditorialReviewPacketOutcome,
    EditorialReviewPacketV0,
    EditorialReviewRecordSetOutcome,
    EditorialReviewRecordSetV0,
    EditorialReviewSourceReferenceV0,
)
from afos_api.rule_packs.loader import LoadedEditorialDocument, parse_editorial_yaml
from afos_api.rule_packs.models import (
    DraftRulePackManifest,
    DraftRulePackValidation,
    EditorialRule,
)
from afos_api.rule_packs.test_models import validate_utc_timestamp
from afos_api.rules.models import LifecycleStatus

IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")


def build_piemonte_editorial_review_packet(
    draft_validation: DraftRulePackValidation,
    documents: tuple[LoadedEditorialDocument, ...],
    *,
    packet_id: str,
    prepared_at: str,
    prepared_by: str,
) -> EditorialReviewPacketOutcome:
    if type(draft_validation) is not DraftRulePackValidation:
        return _blocked_packet(EditorialReviewFindingCode.INPUT_DRAFT_INCOHERENT)
    if type(documents) is not tuple or len(documents) != EXPECTED_ARTIFACT_COUNT:
        return _blocked_packet(EditorialReviewFindingCode.DOCUMENT_CATALOG_INCOHERENT)
    if not _metadata_valid(packet_id, prepared_at, prepared_by):
        return _blocked_packet(EditorialReviewFindingCode.PACKET_METADATA_INVALID)
    try:
        draft = DraftRulePackValidation.model_validate_json(
            draft_validation.model_dump_json(warnings="error")
        )
    except Exception:
        return _blocked_packet(EditorialReviewFindingCode.INPUT_DRAFT_INCOHERENT)
    if not _draft_shape_valid(draft):
        return _blocked_packet(EditorialReviewFindingCode.INPUT_DRAFT_INCOHERENT)
    validated_documents = _validate_documents(draft, documents)
    if validated_documents is None:
        return _blocked_packet(EditorialReviewFindingCode.DOCUMENT_CATALOG_INCOHERENT)
    try:
        packet = _build_packet(
            draft,
            validated_documents,
            packet_id=packet_id,
            prepared_at=prepared_at,
            prepared_by=prepared_by,
        )
        packet = EditorialReviewPacketV0.model_validate_json(
            packet.model_dump_json(warnings="error")
        )
        return EditorialReviewPacketOutcome(
            status=EditorialReviewOutcomeStatus.COMPLETED,
            packet=packet,
            blocking_findings=(),
        )
    except Exception:
        return _blocked_packet(EditorialReviewFindingCode.PACKET_BUILD_FAILED)


def evaluate_piemonte_editorial_review(
    packet: EditorialReviewPacketV0,
    decisions: tuple[EditorialReviewDecisionV0, ...],
    *,
    record_set_id: str,
    recorded_at: str,
    recorded_by: str,
) -> EditorialReviewRecordSetOutcome:
    if type(packet) is not EditorialReviewPacketV0:
        return _blocked_record_set(EditorialReviewFindingCode.INPUT_PACKET_INCOHERENT)
    if type(decisions) is not tuple or len(decisions) != EXPECTED_INTERPRETATION_COUNT:
        return _blocked_record_set(
            EditorialReviewFindingCode.DECISION_CATALOG_INCOHERENT
        )
    if not _metadata_valid(record_set_id, recorded_at, recorded_by):
        return _blocked_record_set(
            EditorialReviewFindingCode.RECORD_SET_METADATA_INVALID
        )
    try:
        trusted_packet = EditorialReviewPacketV0.model_validate_json(
            packet.model_dump_json(warnings="error")
        )
    except Exception:
        return _blocked_record_set(EditorialReviewFindingCode.INPUT_PACKET_INCOHERENT)
    try:
        if any(type(item) is not EditorialReviewDecisionV0 for item in decisions):
            return _blocked_record_set(
                EditorialReviewFindingCode.DECISION_CATALOG_INCOHERENT
            )
        trusted_decisions = tuple(
            EditorialReviewDecisionV0.model_validate_json(
                item.model_dump_json(warnings="error")
            )
            for item in decisions
        )
    except Exception:
        return _blocked_record_set(
            EditorialReviewFindingCode.DECISION_CATALOG_INCOHERENT
        )
    if not _decision_catalog_valid(trusted_packet, trusted_decisions, recorded_at):
        return _blocked_record_set(
            EditorialReviewFindingCode.DECISION_BINDING_MISMATCH
        )
    ordered = tuple(
        sorted(
            trusted_decisions,
            key=lambda item: (item.interpretation_id, item.interpretation_version),
        )
    )
    try:
        approve_count = sum(
            item.decision is EditorialReviewDecision.APPROVE for item in ordered
        )
        values = {
            "schema_version": "afos.editorial-review-record-set/v0",
            "editorial_review_contract_version": EDITORIAL_REVIEW_CONTRACT_VERSION,
            "record_set_id": record_set_id,
            "recorded_at": recorded_at,
            "recorded_by": recorded_by,
            "packet": trusted_packet,
            "decisions": ordered,
            "approve_count": approve_count,
            "reject_count": EXPECTED_INTERPRETATION_COUNT - approve_count,
            "all_approved": approve_count == EXPECTED_INTERPRETATION_COUNT,
        }
        digest = editorial_review_record_set_record_sha256(**values)
        record_set = EditorialReviewRecordSetV0(
            **values, record_set_sha256=digest  # type: ignore[arg-type]
        )
        record_set = EditorialReviewRecordSetV0.model_validate_json(
            record_set.model_dump_json(warnings="error")
        )
        return EditorialReviewRecordSetOutcome(
            status=EditorialReviewOutcomeStatus.COMPLETED,
            record_set=record_set,
            blocking_findings=(),
        )
    except Exception:
        return _blocked_record_set(EditorialReviewFindingCode.RECORD_SET_BUILD_FAILED)


def _draft_shape_valid(draft: DraftRulePackValidation) -> bool:
    try:
        manifest = draft.manifest
        return bool(
            draft.report.is_structurally_valid
            and manifest is not None
            and (
                manifest.pack_id,
                manifest.pack_version,
                manifest.measure_id,
                manifest.measure_version,
            )
            == (
                EXPECTED_PACK_ID,
                EXPECTED_PACK_VERSION,
                EXPECTED_MEASURE_ID,
                EXPECTED_MEASURE_VERSION,
            )
            and len(manifest.interpretations) == EXPECTED_INTERPRETATION_COUNT
            and len(manifest.rule_files) == EXPECTED_INTERPRETATION_COUNT
            and len(manifest.test_vector_files) == EXPECTED_INTERPRETATION_COUNT
            and len(draft.compiled_rules) == EXPECTED_INTERPRETATION_COUNT
            and len(draft.report.artifact_digests) == EXPECTED_ARTIFACT_COUNT
            and draft.report.pack_id == manifest.pack_id
            and draft.report.pack_version == manifest.pack_version
            and draft.report.pack_semantic_sha256 is not None
            and all(
                item.status is LifecycleStatus.DRAFT
                and item.reviewed_by is None
                and item.decision_record_id is None
                for item in manifest.interpretations
            )
        )
    except Exception:
        return False


def _validate_documents(
    draft: DraftRulePackValidation,
    documents: tuple[LoadedEditorialDocument, ...],
) -> tuple[LoadedEditorialDocument, ...] | None:
    if type(documents) is not tuple or len(documents) != EXPECTED_ARTIFACT_COUNT:
        return None
    try:
        if any(type(item) is not LoadedEditorialDocument for item in documents):
            return None
        manifest = draft.manifest
        if manifest is None:
            return None
        rule_declarations = {item.path: item for item in manifest.rule_files}
        test_declarations = {item.path: item for item in manifest.test_vector_files}
        expected_paths = {"manifest.yaml", *rule_declarations, *test_declarations}
        document_map = {item.source_file: item for item in documents}
        artifact_map = {item.source_file: item for item in draft.report.artifact_digests}
        if (
            len(expected_paths) != EXPECTED_ARTIFACT_COUNT
            or len(document_map) != EXPECTED_ARTIFACT_COUNT
            or len(artifact_map) != EXPECTED_ARTIFACT_COUNT
            or set(document_map) != expected_paths
            or set(artifact_map) != expected_paths
        ):
            return None
        for path in sorted(expected_paths):
            document = document_map[path]
            artifact = artifact_map[path]
            actual = hashlib.sha256(document.content).hexdigest()
            if not (
                hmac.compare_digest(actual, document.source_sha256)
                and hmac.compare_digest(actual, artifact.source_sha256)
            ):
                return None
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
                semantic_sha256(manifest_projection(parsed_manifest)),
                manifest_artifact.semantic_sha256,
            )
        ):
            return None
        compiled_by_path = {item.source_file: item for item in draft.compiled_rules}
        if len(compiled_by_path) != EXPECTED_INTERPRETATION_COUNT or set(
            compiled_by_path
        ) != set(rule_declarations):
            return None
        for path, declaration in sorted(rule_declarations.items()):
            document = document_map[path]
            artifact = artifact_map[path]
            compiled = compiled_by_path[path]
            parsed_rule = EditorialRule.model_validate(
                parse_editorial_yaml(document.content, source_file=path)
            )
            parsed_rule = EditorialRule.model_validate_json(parsed_rule.model_dump_json())
            recalculated_semantic = semantic_sha256(
                editorial_rule_projection(
                    rule=compiled.rule,
                    measure_id=compiled.measure_id,
                    interpretation_id=compiled.interpretation_id,
                    interpretation_version=compiled.interpretation_version,
                )
            )
            if not (
                declaration.rule_id == parsed_rule.id == compiled.rule.id
                and declaration.rule_version
                == parsed_rule.rule_version
                == compiled.rule.rule_version
                and parsed_rule.measure_id == compiled.measure_id == manifest.measure_id
                and parsed_rule.interpretation_id == compiled.interpretation_id
                and parsed_rule.interpretation_version == compiled.interpretation_version
                and parsed_rule.to_engine() == compiled.rule
                and hmac.compare_digest(declaration.source_sha256, document.source_sha256)
                and hmac.compare_digest(compiled.source_sha256, document.source_sha256)
                and hmac.compare_digest(recalculated_semantic, compiled.semantic_sha256)
                and artifact.semantic_sha256 is not None
                and hmac.compare_digest(recalculated_semantic, artifact.semantic_sha256)
            ):
                return None
        for path, declaration in sorted(test_declarations.items()):
            if not hmac.compare_digest(
                declaration.source_sha256, document_map[path].source_sha256
            ):
                return None
        pack_semantic = draft.report.pack_semantic_sha256
        return (
            tuple(sorted(documents, key=lambda item: item.source_file))
            if pack_semantic is not None
            and hmac.compare_digest(
                semantic_sha256(pack_projection(manifest, draft.compiled_rules)),
                pack_semantic,
            )
            else None
        )
    except Exception:
        return None


def _build_packet(
    draft: DraftRulePackValidation,
    documents: tuple[LoadedEditorialDocument, ...],
    *,
    packet_id: str,
    prepared_at: str,
    prepared_by: str,
) -> EditorialReviewPacketV0:
    manifest = draft.manifest
    if manifest is None or draft.report.pack_semantic_sha256 is None:
        raise ValueError("draft is incomplete")
    compiled_by_interpretation = {
        (item.interpretation_id, item.interpretation_version): item
        for item in draft.compiled_rules
    }
    if len(compiled_by_interpretation) != EXPECTED_INTERPRETATION_COUNT:
        raise ValueError("compiled interpretation catalog is incomplete")
    snapshots: list[EditorialInterpretationSnapshotV0] = []
    for interpretation in sorted(
        manifest.interpretations,
        key=lambda item: (item.interpretation_id, item.interpretation_version),
    ):
        compiled = compiled_by_interpretation[
            (interpretation.interpretation_id, interpretation.interpretation_version)
        ]
        values = {
            "schema_version": "afos.editorial-interpretation-snapshot/v0",
            "editorial_review_contract_version": EDITORIAL_REVIEW_CONTRACT_VERSION,
            "interpretation_id": interpretation.interpretation_id,
            "interpretation_version": interpretation.interpretation_version,
            "lifecycle_status": interpretation.status,
            "authored_by": interpretation.authored_by,
            "title": interpretation.title,
            "rationale": interpretation.rationale,
            "source_references": tuple(
                EditorialReviewSourceReferenceV0(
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
            "linked_rule_id": compiled.rule.id,
            "linked_rule_version": compiled.rule.rule_version,
            "linked_rule_semantic_sha256": compiled.semantic_sha256,
        }
        digest = editorial_interpretation_snapshot_record_sha256(**values)
        snapshots.append(
            EditorialInterpretationSnapshotV0(
                **values,  # type: ignore[arg-type]
                interpretation_snapshot_sha256=digest,
            )
        )
    artifact_map = {item.source_file: item for item in draft.report.artifact_digests}
    document_map = {item.source_file: item for item in documents}
    values = {
        "schema_version": "afos.editorial-review-packet/v0",
        "editorial_review_contract_version": EDITORIAL_REVIEW_CONTRACT_VERSION,
        "packet_id": packet_id,
        "prepared_at": prepared_at,
        "prepared_by": prepared_by,
        "pack_id": manifest.pack_id,
        "pack_version": manifest.pack_version,
        "measure_id": manifest.measure_id,
        "measure_version": manifest.measure_version,
        "manifest_source_sha256": document_map["manifest.yaml"].source_sha256,
        "draft_pack_semantic_sha256": draft.report.pack_semantic_sha256,
        "artifact_catalog": tuple(
            EditorialReviewArtifactV0(
                source_file=path,
                source_sha256=document_map[path].source_sha256,
                semantic_sha256=artifact_map[path].semantic_sha256,
            )
            for path in sorted(document_map)
        ),
        "normative_sources": tuple(
            EditorialReviewNormativeSourceV0(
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
    digest = editorial_review_packet_record_sha256(**values)
    return EditorialReviewPacketV0(
        **values, packet_sha256=digest  # type: ignore[arg-type]
    )


def _decision_catalog_valid(
    packet: EditorialReviewPacketV0,
    decisions: tuple[EditorialReviewDecisionV0, ...],
    recorded_at: str,
) -> bool:
    try:
        keys = tuple(
            (item.interpretation_id, item.interpretation_version) for item in decisions
        )
        if len(set(keys)) != EXPECTED_INTERPRETATION_COUNT or len(
            {item.decision_record_id for item in decisions}
        ) != EXPECTED_INTERPRETATION_COUNT:
            return False
        snapshots = {
            (item.interpretation_id, item.interpretation_version): item
            for item in packet.interpretations
        }
        if set(keys) != set(snapshots):
            return False
        prepared = _utc(packet.prepared_at)
        recorded = _utc(recorded_at)
        if recorded < prepared:
            return False
        for decision in decisions:
            snapshot = snapshots[(decision.interpretation_id, decision.interpretation_version)]
            reviewed = _utc(decision.reviewed_at)
            if (
                decision.packet_id != packet.packet_id
                or decision.packet_sha256 != packet.packet_sha256
                or decision.interpretation_snapshot_sha256
                != snapshot.interpretation_snapshot_sha256
                or decision.reviewer_id == snapshot.authored_by
                or reviewed < prepared
                or reviewed > recorded
            ):
                return False
        return True
    except Exception:
        return False


def _metadata_valid(identifier: object, timestamp: object, actor: object) -> bool:
    if type(identifier) is not str or type(timestamp) is not str or type(actor) is not str:
        return False
    if IDENTIFIER_RE.fullmatch(identifier) is None or IDENTIFIER_RE.fullmatch(actor) is None:
        return False
    try:
        validate_utc_timestamp(timestamp)
    except Exception:
        return False
    return True


def _utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _finding(code: EditorialReviewFindingCode) -> EditorialReviewFinding:
    return EditorialReviewFinding(reason_code=code, message=FINDING_MESSAGES[code])


def _blocked_packet(code: EditorialReviewFindingCode) -> EditorialReviewPacketOutcome:
    return EditorialReviewPacketOutcome(
        status=EditorialReviewOutcomeStatus.BLOCKED,
        packet=None,
        blocking_findings=(_finding(code),),
    )


def _blocked_record_set(
    code: EditorialReviewFindingCode,
) -> EditorialReviewRecordSetOutcome:
    return EditorialReviewRecordSetOutcome(
        status=EditorialReviewOutcomeStatus.BLOCKED,
        record_set=None,
        blocking_findings=(_finding(code),),
    )
