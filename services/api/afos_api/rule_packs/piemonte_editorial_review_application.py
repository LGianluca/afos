from __future__ import annotations

import hashlib
import hmac

from afos_api.rule_packs.canonical import pack_projection, semantic_sha256
from afos_api.rule_packs.editorial_review_application_hashes import (
    editorial_review_application_plan_record_sha256,
)
from afos_api.rule_packs.editorial_review_application_models import (
    AUTHORIZED_PACKET_FILE_SHA256,
    AUTHORIZED_PACKET_ID,
    AUTHORIZED_PACKET_SHA256,
    AUTHORIZED_RECORD_SET_FILE_SHA256,
    AUTHORIZED_RECORD_SET_ID,
    AUTHORIZED_RECORD_SET_INPUT_FILE_SHA256,
    AUTHORIZED_RECORD_SET_SHA256,
    AUTHORIZED_RECORDED_BY,
    AUTHORIZED_REVIEWER,
    EDITORIAL_REVIEW_APPLICATION_CONTRACT_VERSION,
    FINDING_MESSAGES,
    SOURCE_PACK_VERSION,
    TARGET_PACK_VERSION,
    EditorialReviewApplicationFinding,
    EditorialReviewApplicationFindingCode,
    EditorialReviewApplicationOutcome,
    EditorialReviewApplicationPlanV0,
    EditorialReviewApplicationStatus,
    EditorialReviewAppliedFileV0,
    EditorialReviewRecordSetInputV0,
)
from afos_api.rule_packs.editorial_review_models import (
    EXPECTED_INTERPRETATION_COUNT,
    EditorialReviewDecision,
    EditorialReviewOutcomeStatus,
    EditorialReviewPacketOutcome,
    EditorialReviewRecordSetOutcome,
)
from afos_api.rule_packs.loader import LoadedEditorialDocument, parse_editorial_yaml
from afos_api.rule_packs.models import DraftRulePackManifest, DraftRulePackValidation
from afos_api.rule_packs.piemonte_editorial_review import (
    build_piemonte_editorial_review_packet,
)
from afos_api.rule_packs.test_models import EditorialRuleTestSuiteV0
from afos_api.rules.models import LifecycleStatus


def build_piemonte_editorial_review_application_plan(
    draft_validation: DraftRulePackValidation,
    documents: tuple[LoadedEditorialDocument, ...],
    packet_outcome: EditorialReviewPacketOutcome,
    record_set_input: EditorialReviewRecordSetInputV0,
    record_set_outcome: EditorialReviewRecordSetOutcome,
    *,
    packet_file_sha256: str,
    record_set_input_file_sha256: str,
    record_set_file_sha256: str,
) -> EditorialReviewApplicationOutcome:
    if (
        type(draft_validation) is not DraftRulePackValidation
        or type(documents) is not tuple
        or type(packet_outcome) is not EditorialReviewPacketOutcome
        or type(record_set_input) is not EditorialReviewRecordSetInputV0
        or type(record_set_outcome) is not EditorialReviewRecordSetOutcome
        or type(packet_file_sha256) is not str
        or type(record_set_input_file_sha256) is not str
        or type(record_set_file_sha256) is not str
    ):
        return _blocked(EditorialReviewApplicationFindingCode.INPUT_TYPE_INVALID)
    try:
        draft = DraftRulePackValidation.model_validate_json(
            draft_validation.model_dump_json(warnings="error")
        )
        packet_result = EditorialReviewPacketOutcome.model_validate_json(
            packet_outcome.model_dump_json(warnings="error")
        )
        record_input = EditorialReviewRecordSetInputV0.model_validate_json(
            record_set_input.model_dump_json(warnings="error")
        )
        record_result = EditorialReviewRecordSetOutcome.model_validate_json(
            record_set_outcome.model_dump_json(warnings="error")
        )
    except Exception:
        return _blocked(EditorialReviewApplicationFindingCode.INPUT_TYPE_INVALID)

    if not _authorized_artifacts_valid(
        packet_result,
        record_input,
        record_result,
        packet_file_sha256=packet_file_sha256,
        record_set_input_file_sha256=record_set_input_file_sha256,
        record_set_file_sha256=record_set_file_sha256,
    ):
        return _blocked(
            EditorialReviewApplicationFindingCode.AUTHORIZED_ARTIFACT_INVALID
        )
    if not _record_set_fully_approved(record_result):
        return _blocked(EditorialReviewApplicationFindingCode.RECORD_SET_NOT_APPROVED)
    if not _current_snapshot_matches(draft, documents, packet_result):
        return _blocked(
            EditorialReviewApplicationFindingCode.PRE_APPLICATION_SNAPSHOT_MISMATCH
        )
    try:
        plan = _build_plan(draft, documents, record_result)
        trusted = EditorialReviewApplicationPlanV0.model_validate_json(
            plan.model_dump_json(warnings="error")
        )
        return EditorialReviewApplicationOutcome(
            status=EditorialReviewApplicationStatus.COMPLETED,
            plan=trusted,
            blocking_findings=(),
        )
    except Exception:
        return _blocked(EditorialReviewApplicationFindingCode.APPLICATION_BUILD_FAILED)


def _authorized_artifacts_valid(
    packet_outcome: EditorialReviewPacketOutcome,
    record_set_input: EditorialReviewRecordSetInputV0,
    record_set_outcome: EditorialReviewRecordSetOutcome,
    *,
    packet_file_sha256: str,
    record_set_input_file_sha256: str,
    record_set_file_sha256: str,
) -> bool:
    try:
        packet = packet_outcome.packet
        record_set = record_set_outcome.record_set
        return bool(
            packet_outcome.status is EditorialReviewOutcomeStatus.COMPLETED
            and not packet_outcome.blocking_findings
            and packet is not None
            and record_set_outcome.status is EditorialReviewOutcomeStatus.COMPLETED
            and not record_set_outcome.blocking_findings
            and record_set is not None
            and hmac.compare_digest(
                packet_file_sha256, AUTHORIZED_PACKET_FILE_SHA256
            )
            and hmac.compare_digest(
                record_set_input_file_sha256,
                AUTHORIZED_RECORD_SET_INPUT_FILE_SHA256,
            )
            and hmac.compare_digest(
                record_set_file_sha256, AUTHORIZED_RECORD_SET_FILE_SHA256
            )
            and packet.packet_id == AUTHORIZED_PACKET_ID
            and hmac.compare_digest(packet.packet_sha256, AUTHORIZED_PACKET_SHA256)
            and record_set.record_set_id == AUTHORIZED_RECORD_SET_ID
            and hmac.compare_digest(
                record_set.record_set_sha256, AUTHORIZED_RECORD_SET_SHA256
            )
            and record_set.recorded_by == AUTHORIZED_RECORDED_BY
            and record_set.packet == packet
            and record_set_input.packet == packet
            and record_set_input.decisions == record_set.decisions
        )
    except Exception:
        return False


def _record_set_fully_approved(outcome: EditorialReviewRecordSetOutcome) -> bool:
    try:
        record_set = outcome.record_set
        if record_set is None:
            return False
        decisions = record_set.decisions
        return bool(
            len(decisions) == EXPECTED_INTERPRETATION_COUNT
            and record_set.approve_count == EXPECTED_INTERPRETATION_COUNT
            and record_set.reject_count == 0
            and record_set.all_approved is True
            and len({item.decision_record_id for item in decisions})
            == EXPECTED_INTERPRETATION_COUNT
            and all(
                item.decision is EditorialReviewDecision.APPROVE
                and item.reviewer_id == AUTHORIZED_REVIEWER
                and item.rationale_reference_id
                == (
                    "IT.PIE.VDPMI2026.EDITORIAL-REVIEW.MEMO.002.SUBJ."
                    f"{item.interpretation_id.rsplit('.', 1)[-1]}"
                )
                for item in decisions
            )
        )
    except Exception:
        return False


def _current_snapshot_matches(
    draft: DraftRulePackValidation,
    documents: tuple[LoadedEditorialDocument, ...],
    packet_outcome: EditorialReviewPacketOutcome,
) -> bool:
    try:
        packet = packet_outcome.packet
        manifest = draft.manifest
        if (
            packet is None
            or manifest is None
            or manifest.pack_version != SOURCE_PACK_VERSION
            or len(manifest.interpretations) != EXPECTED_INTERPRETATION_COUNT
            or any(type(item) is not LoadedEditorialDocument for item in documents)
            or any(
                item.status is not LifecycleStatus.DRAFT
                or item.reviewed_by is not None
                or item.decision_record_id is not None
                for item in manifest.interpretations
            )
        ):
            return False
        rebuilt = build_piemonte_editorial_review_packet(
            draft,
            documents,
            packet_id=packet.packet_id,
            prepared_at=packet.prepared_at,
            prepared_by=packet.prepared_by,
        )
        return bool(
            rebuilt.status is EditorialReviewOutcomeStatus.COMPLETED
            and rebuilt.packet == packet
        )
    except Exception:
        return False


def _build_plan(
    draft: DraftRulePackValidation,
    documents: tuple[LoadedEditorialDocument, ...],
    record_set_outcome: EditorialReviewRecordSetOutcome,
) -> EditorialReviewApplicationPlanV0:
    manifest = draft.manifest
    record_set = record_set_outcome.record_set
    previous_semantic = draft.report.pack_semantic_sha256
    if manifest is None or record_set is None or previous_semantic is None:
        raise ValueError("application input is incomplete")
    document_map = {item.source_file: item for item in documents}
    if len(document_map) != len(documents):
        raise ValueError("document catalog contains duplicates")

    applied_test_contents: dict[str, bytes] = {}
    for declaration in manifest.test_vector_files:
        original = document_map[declaration.path].content
        updated = _replace_once(
            _strict_utf8(original),
            f"pack_version: {SOURCE_PACK_VERSION}",
            f"pack_version: {TARGET_PACK_VERSION}",
        ).encode("utf-8")
        parsed = EditorialRuleTestSuiteV0.model_validate(
            parse_editorial_yaml(updated, source_file=declaration.path)
        )
        if parsed.pack_version != TARGET_PACK_VERSION:
            raise ValueError("test suite version was not applied")
        applied_test_contents[declaration.path] = updated

    manifest_text = _strict_utf8(document_map["manifest.yaml"].content)
    manifest_text = _replace_once(
        manifest_text,
        f"pack_version: {SOURCE_PACK_VERSION}",
        f"pack_version: {TARGET_PACK_VERSION}",
    )
    for decision in record_set.decisions:
        manifest_text = _apply_decision(
            manifest_text,
            decision.interpretation_id,
            decision.decision_record_id,
        )
    for path, content in sorted(applied_test_contents.items()):
        manifest_text = _replace_declared_test_hash(
            manifest_text,
            path,
            hashlib.sha256(content).hexdigest(),
        )
    applied_manifest = manifest_text.encode("utf-8")
    target_manifest = DraftRulePackManifest.model_validate(
        parse_editorial_yaml(applied_manifest, source_file="manifest.yaml")
    )
    _validate_manifest_transition(manifest, target_manifest, record_set)
    applied_semantic = semantic_sha256(pack_projection(target_manifest, draft.compiled_rules))

    contents = {"manifest.yaml": applied_manifest, **applied_test_contents}
    applied_files = tuple(
        EditorialReviewAppliedFileV0(
            source_file=path,
            previous_source_sha256=document_map[path].source_sha256,
            applied_source_sha256=hashlib.sha256(contents[path]).hexdigest(),
            content_utf8=contents[path].decode("utf-8", errors="strict"),
        )
        for path in ("manifest.yaml", *(f"tests/SUBJ-{i:03d}.yaml" for i in range(1, 13)))
    )
    values = {
        "schema_version": "afos.editorial-review-application-plan/v0",
        "application_contract_version": EDITORIAL_REVIEW_APPLICATION_CONTRACT_VERSION,
        "source_pack_version": SOURCE_PACK_VERSION,
        "target_pack_version": TARGET_PACK_VERSION,
        "packet_id": record_set.packet.packet_id,
        "packet_sha256": record_set.packet.packet_sha256,
        "record_set_id": record_set.record_set_id,
        "record_set_sha256": record_set.record_set_sha256,
        "record_set_input_file_sha256": AUTHORIZED_RECORD_SET_INPUT_FILE_SHA256,
        "reviewer_id": AUTHORIZED_REVIEWER,
        "previous_manifest_source_sha256": document_map["manifest.yaml"].source_sha256,
        "applied_manifest_source_sha256": hashlib.sha256(applied_manifest).hexdigest(),
        "previous_pack_semantic_sha256": previous_semantic,
        "applied_pack_semantic_sha256": applied_semantic,
        "applied_files": applied_files,
    }
    return EditorialReviewApplicationPlanV0(
        **values,
        application_plan_sha256=editorial_review_application_plan_record_sha256(**values),
    )


def _strict_utf8(content: bytes) -> str:
    if content.startswith(b"\xef\xbb\xbf"):
        raise ValueError("UTF-8 BOM is forbidden")
    return content.decode("utf-8", errors="strict")


def _replace_once(value: str, old: str, new: str) -> str:
    if value.count(old) != 1:
        raise ValueError("replacement anchor is not unique")
    return value.replace(old, new, 1)


def _apply_decision(
    manifest: str, interpretation_id: str, decision_record_id: str
) -> str:
    anchor = f"  - interpretation_id: {interpretation_id}\n"
    start = manifest.find(anchor)
    if start < 0 or manifest.find(anchor, start + 1) >= 0:
        raise ValueError("interpretation anchor is invalid")
    next_item = manifest.find("  - interpretation_id: ", start + len(anchor))
    end = next_item if next_item >= 0 else manifest.find("rule_files:\n", start)
    if end < 0:
        raise ValueError("interpretation block is unterminated")
    block = manifest[start:end]
    block = _replace_once(block, "    status: DRAFT", "    status: APPROVED")
    block = _replace_once(
        block,
        "    reviewed_by: null",
        f"    reviewed_by: {AUTHORIZED_REVIEWER}",
    )
    block = _replace_once(
        block,
        "    decision_record_id: null",
        f"    decision_record_id: {decision_record_id}",
    )
    return manifest[:start] + block + manifest[end:]


def _replace_declared_test_hash(manifest: str, path: str, digest: str) -> str:
    anchor = f"  - path: {path}\n"
    start = manifest.find(anchor)
    if start < 0 or manifest.find(anchor, start + 1) >= 0:
        raise ValueError("test declaration anchor is invalid")
    end = manifest.find("\n  - path:", start + len(anchor))
    if end < 0:
        end = len(manifest)
    block = manifest[start:end]
    lines = block.splitlines(keepends=True)
    hash_lines = [
        index
        for index, line in enumerate(lines)
        if line.startswith("    source_sha256: ")
    ]
    if len(hash_lines) != 1:
        raise ValueError("test declaration hash anchor is invalid")
    index = hash_lines[0]
    ending = "\n" if lines[index].endswith("\n") else ""
    lines[index] = f"    source_sha256: {digest}{ending}"
    return manifest[:start] + "".join(lines) + manifest[end:]


def _validate_manifest_transition(source, target, record_set) -> None:
    source_payload = source.model_dump(mode="python")
    target_payload = target.model_dump(mode="python")
    source_interpretations = source_payload.pop("interpretations")
    target_interpretations = target_payload.pop("interpretations")
    source_tests = source_payload.pop("test_vector_files")
    target_tests = target_payload.pop("test_vector_files")
    source_payload["pack_version"] = TARGET_PACK_VERSION
    if source_payload != target_payload:
        raise ValueError("manifest changed outside the authorized scope")
    decisions = {item.interpretation_id: item for item in record_set.decisions}
    for before, after in zip(source_interpretations, target_interpretations, strict=True):
        decision = decisions[before["interpretation_id"]]
        expected = dict(before)
        expected.update(
            status=LifecycleStatus.APPROVED,
            reviewed_by=AUTHORIZED_REVIEWER,
            decision_record_id=decision.decision_record_id,
        )
        if after != expected:
            raise ValueError("interpretation changed outside the authorized scope")
    for before, after in zip(source_tests, target_tests, strict=True):
        expected = dict(before)
        expected["source_sha256"] = after["source_sha256"]
        if after != expected:
            raise ValueError("test declaration changed outside its source hash")


def _blocked(
    code: EditorialReviewApplicationFindingCode,
) -> EditorialReviewApplicationOutcome:
    return EditorialReviewApplicationOutcome(
        status=EditorialReviewApplicationStatus.BLOCKED,
        plan=None,
        blocking_findings=(
            EditorialReviewApplicationFinding(
                reason_code=code,
                message=FINDING_MESSAGES[code],
            ),
        ),
    )
