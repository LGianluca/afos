from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest

from afos_api.rule_packs import (
    load_declared_candidate_documents,
    validate_draft_rule_pack,
)
from afos_api.rule_packs.editorial_review_application_models import (
    AUTHORIZED_PACKET_FILE_SHA256,
    AUTHORIZED_PACKET_SHA256,
    AUTHORIZED_RECORD_SET_FILE_SHA256,
    AUTHORIZED_RECORD_SET_INPUT_FILE_SHA256,
    AUTHORIZED_RECORD_SET_SHA256,
    AUTHORIZED_REVIEWER,
    SOURCE_PACK_VERSION,
    TARGET_PACK_VERSION,
    EditorialReviewApplicationFindingCode,
    EditorialReviewApplicationPlanV0,
    EditorialReviewApplicationStatus,
    EditorialReviewRecordSetInputV0,
)
from afos_api.rule_packs.editorial_review_hashes import (
    editorial_review_decision_sha256,
    editorial_review_record_set_sha256,
)
from afos_api.rule_packs.editorial_review_models import (
    EDITORIAL_REVIEW_CONTRACT_VERSION,
    EditorialReviewDecision,
    EditorialReviewDecisionV0,
    EditorialReviewOutcomeStatus,
    EditorialReviewPacketOutcome,
    EditorialReviewRecordSetOutcome,
    EditorialReviewRecordSetV0,
)
from afos_api.rule_packs.piemonte_editorial_review import (
    build_piemonte_editorial_review_packet,
    evaluate_piemonte_editorial_review,
)
from afos_api.rule_packs.piemonte_editorial_review_application import (
    build_piemonte_editorial_review_application_plan,
)
from afos_api.rule_packs.piemonte_editorial_review_application_cli import (
    _CliInputError,
    _read_json_artifact,
)

PACK_ROOT = (
    Path(__file__).resolve().parents[3]
    / "rule-packs"
    / "it"
    / "piemonte"
    / "voucher-digitalizzazione-pmi-2026"
)
OLD_TEST_HASHES = (
    "355adb2f2ed6228a97d5c981c2505ff65737ee6b65c26a02a11af29ff059f400",
    "33fe15bf5e3d2221c1ec62c31f18f34de1dd7382449316ed6c1e0a00b5bab504",
    "c0105afa5cd300d2fb68d70419d01009c8fc5a6afc276c911c46edfe5db3f299",
    "b3e9fa9f9271a8da7df7ae4a893a9c9a2f9370c1ca29989506775dd343ca0245",
    "a12b73d1326a9f680df039c30b2229a10581d59a42bc8d1bf966a79cb4e46c1a",
    "112d7f632a936b16fed783e9193b23010dd6107337bac9ac5484fc05c4b405f9",
    "b4d39a0e75d270fbb71884a39ef6b59548a7a442a8d64d93ca78325115d97ac3",
    "c7260ca8ab12b90d91e789d9b50025d99b97b51756260d17d86c3fa9364f799f",
    "389e0f1c3c5eb45453e787bbed71d6df788cf26edfbed595b8664cb282ea9027",
    "a5590ae538e600f2ba74c3f93fcdb5b97baa4d2d95b60efc9894d5c5daa420a7",
    "74d6ed9ec0a21ac4c12e0bbb8ec64f9d8ff6c43ca6f98c19cdea0a2ba0c962a0",
    "15cc12ac56a19e98ff786dc21b0f3666146d90379b45d8477d224e9862b0e133",
)


def _source_root(tmp_path: Path) -> Path:
    root = tmp_path / "source-pack"
    shutil.copytree(PACK_ROOT, root)
    manifest_path = root / "manifest.yaml"
    manifest = manifest_path.read_text(encoding="utf-8")
    if f"pack_version: {TARGET_PACK_VERSION}" in manifest:
        manifest = manifest.replace(
            f"pack_version: {TARGET_PACK_VERSION}",
            f"pack_version: {SOURCE_PACK_VERSION}",
            1,
        )
        for index in range(1, 13):
            manifest = manifest.replace("    status: APPROVED", "    status: DRAFT", 1)
            manifest = manifest.replace(
                f"    reviewed_by: {AUTHORIZED_REVIEWER}", "    reviewed_by: null", 1
            )
            manifest = manifest.replace(
                "    decision_record_id: "
                f"IT.PIE.VDPMI2026.EDITORIAL-DECISION.002.SUBJ.{index:03d}",
                "    decision_record_id: null",
                1,
            )
            suite_path = root / "tests" / f"SUBJ-{index:03d}.yaml"
            suite = suite_path.read_text(encoding="utf-8").replace(
                f"pack_version: {TARGET_PACK_VERSION}",
                f"pack_version: {SOURCE_PACK_VERSION}",
                1,
            )
            suite_path.write_text(suite, encoding="utf-8", newline="")
        lines = manifest.splitlines(keepends=True)
        test_index = 0
        in_tests = False
        for line_index, line in enumerate(lines):
            if line == "test_vector_files:\n":
                in_tests = True
            elif in_tests and line.startswith("    source_sha256: "):
                ending = "\n" if line.endswith("\n") else ""
                lines[line_index] = (
                    f"    source_sha256: {OLD_TEST_HASHES[test_index]}{ending}"
                )
                test_index += 1
        assert test_index == 12
        manifest_path.write_text("".join(lines), encoding="utf-8", newline="")
    return root


def _authorized_inputs(tmp_path: Path):
    root = _source_root(tmp_path)
    draft = validate_draft_rule_pack(root)
    documents = load_declared_candidate_documents(root, draft)
    packet_outcome = build_piemonte_editorial_review_packet(
        draft,
        documents,
        packet_id="IT.PIE.VDPMI2026.EDITORIAL-REVIEW.PACKET.002",
        prepared_at="2026-08-02T14:52:28Z",
        prepared_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
    )
    packet = packet_outcome.packet
    assert packet is not None
    assert packet.packet_sha256 == AUTHORIZED_PACKET_SHA256
    decisions = tuple(
        _decision(packet, index) for index in range(1, 13)
    )
    record_outcome = evaluate_piemonte_editorial_review(
        packet,
        decisions,
        record_set_id="IT.PIE.VDPMI2026.EDITORIAL-RECORD-SET.002",
        recorded_at="2026-08-02T15:17:40Z",
        recorded_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
    )
    assert record_outcome.record_set is not None
    assert record_outcome.record_set.record_set_sha256 == AUTHORIZED_RECORD_SET_SHA256
    record_input = EditorialReviewRecordSetInputV0(
        packet=packet,
        decisions=decisions,
    )
    return draft, documents, packet_outcome, record_input, record_outcome


def _decision(packet, index: int) -> EditorialReviewDecisionV0:
    snapshot = packet.interpretations[index - 1]
    values = {
        "schema_version": "afos.editorial-review-decision/v0",
        "editorial_review_contract_version": EDITORIAL_REVIEW_CONTRACT_VERSION,
        "packet_id": packet.packet_id,
        "packet_sha256": packet.packet_sha256,
        "interpretation_id": snapshot.interpretation_id,
        "interpretation_version": snapshot.interpretation_version,
        "interpretation_snapshot_sha256": snapshot.interpretation_snapshot_sha256,
        "reviewer_id": AUTHORIZED_REVIEWER,
        "decision": EditorialReviewDecision.APPROVE,
        "reviewed_at": "2026-08-02T15:16:07Z",
        "decision_record_id": (
            f"IT.PIE.VDPMI2026.EDITORIAL-DECISION.002.SUBJ.{index:03d}"
        ),
        "rationale_reference_id": (
            f"IT.PIE.VDPMI2026.EDITORIAL-REVIEW.MEMO.002.SUBJ.{index:03d}"
        ),
    }
    draft = EditorialReviewDecisionV0.model_construct(**values, decision_sha256="0" * 64)
    return EditorialReviewDecisionV0(
        **values,
        decision_sha256=editorial_review_decision_sha256(draft),
    )


def _application(tmp_path: Path):
    inputs = _authorized_inputs(tmp_path)
    outcome = build_piemonte_editorial_review_application_plan(
        *inputs,
        packet_file_sha256=AUTHORIZED_PACKET_FILE_SHA256,
        record_set_input_file_sha256=AUTHORIZED_RECORD_SET_INPUT_FILE_SHA256,
        record_set_file_sha256=AUTHORIZED_RECORD_SET_FILE_SHA256,
    )
    return inputs, outcome


def _replace_record_set(record_set: EditorialReviewRecordSetV0, **changes):
    values = record_set.model_dump(mode="python", exclude={"record_set_sha256"})
    values.update(changes)
    draft = EditorialReviewRecordSetV0.model_construct(
        **values, record_set_sha256="0" * 64
    )
    return EditorialReviewRecordSetV0(
        **values,
        record_set_sha256=editorial_review_record_set_sha256(draft),
    )


def test_real_twelve_approve_decisions_build_exact_deterministic_plan(
    tmp_path: Path,
) -> None:
    inputs, first = _application(tmp_path)
    second = build_piemonte_editorial_review_application_plan(
        *inputs,
        packet_file_sha256=AUTHORIZED_PACKET_FILE_SHA256,
        record_set_input_file_sha256=AUTHORIZED_RECORD_SET_INPUT_FILE_SHA256,
        record_set_file_sha256=AUTHORIZED_RECORD_SET_FILE_SHA256,
    )
    assert first.status is EditorialReviewApplicationStatus.COMPLETED
    assert first == second
    assert first.plan is not None
    assert first.plan.target_pack_version == TARGET_PACK_VERSION
    assert len(first.plan.applied_files) == 13
    manifest = first.plan.applied_files[0].content_utf8
    assert manifest.count("    status: APPROVED") == 12
    assert manifest.count(f"    reviewed_by: {AUTHORIZED_REVIEWER}") == 12
    for index in range(1, 13):
        assert (
            f"decision_record_id: "
            f"IT.PIE.VDPMI2026.EDITORIAL-DECISION.002.SUBJ.{index:03d}"
        ) in manifest


def test_application_changes_only_authorized_fields(tmp_path: Path) -> None:
    (draft, documents, _packet, _record_input, _record), outcome = _application(
        tmp_path
    )
    assert draft.manifest is not None and outcome.plan is not None
    source = {item.source_file: item.content for item in documents}
    applied = {item.source_file: item.content_utf8.encode() for item in outcome.plan.applied_files}
    assert all(
        source[path] == applied.get(path, source[path])
        for path in source
        if path.startswith("rules/")
    )
    for index in range(1, 13):
        before = source[f"tests/SUBJ-{index:03d}.yaml"].decode()
        after = applied[f"tests/SUBJ-{index:03d}.yaml"].decode()
        assert after == before.replace("pack_version: 0.2.0", "pack_version: 0.2.1", 1)
    assert tuple(item.interpretation_version for item in draft.manifest.interpretations) == (
        "0.2.0", "0.2.0", "0.2.0", "0.1.0", "0.1.0", "0.1.0",
        "0.1.0", "0.2.0", "0.1.0", "0.1.0", "0.1.0", "0.1.0",
    )


@pytest.mark.parametrize("artifact", ["packet", "record_set_input", "record_set"])
def test_external_file_hash_mismatch_blocks(tmp_path: Path, artifact: str) -> None:
    inputs = _authorized_inputs(tmp_path)
    kwargs = {
        "packet_file_sha256": AUTHORIZED_PACKET_FILE_SHA256,
        "record_set_input_file_sha256": AUTHORIZED_RECORD_SET_INPUT_FILE_SHA256,
        "record_set_file_sha256": AUTHORIZED_RECORD_SET_FILE_SHA256,
    }
    kwargs[f"{artifact}_file_sha256"] = "0" * 64
    outcome = build_piemonte_editorial_review_application_plan(*inputs, **kwargs)
    assert outcome.plan is None
    assert outcome.blocking_findings[0].reason_code is (
        EditorialReviewApplicationFindingCode.AUTHORIZED_ARTIFACT_INVALID
    )


@pytest.mark.parametrize("artifact", ["packet", "record_set"])
def test_internal_hash_mismatch_or_model_construct_blocks(
    tmp_path: Path, artifact: str
) -> None:
    draft, documents, packet, record_input, record = _authorized_inputs(tmp_path)
    if artifact == "packet":
        assert packet.packet is not None
        packet = EditorialReviewPacketOutcome.model_construct(
            status=EditorialReviewOutcomeStatus.COMPLETED,
            packet=packet.packet.model_construct(
                **packet.packet.model_dump(exclude={"packet_sha256"}),
                packet_sha256="0" * 64,
            ),
            blocking_findings=(),
        )
    else:
        assert record.record_set is not None
        record = EditorialReviewRecordSetOutcome.model_construct(
            status=EditorialReviewOutcomeStatus.COMPLETED,
            record_set=record.record_set.model_construct(
                **record.record_set.model_dump(exclude={"record_set_sha256"}),
                record_set_sha256="0" * 64,
            ),
            blocking_findings=(),
        )
    outcome = build_piemonte_editorial_review_application_plan(
        draft,
        documents,
        packet,
        record_input,
        record,
        packet_file_sha256=AUTHORIZED_PACKET_FILE_SHA256,
        record_set_input_file_sha256=AUTHORIZED_RECORD_SET_INPUT_FILE_SHA256,
        record_set_file_sha256=AUTHORIZED_RECORD_SET_FILE_SHA256,
    )
    assert outcome.status is EditorialReviewApplicationStatus.BLOCKED


@pytest.mark.parametrize("variant", ["missing", "extra", "duplicate", "reject", "reviewer"])
def test_incoherent_decision_catalog_blocks(tmp_path: Path, variant: str) -> None:
    draft, documents, packet, record_input, record = _authorized_inputs(tmp_path)
    assert record.record_set is not None
    decisions = list(record.record_set.decisions)
    if variant == "missing":
        decisions.pop()
    elif variant == "extra":
        decisions.append(decisions[-1])
    elif variant == "duplicate":
        decisions[-1] = decisions[0]
    else:
        target = decisions[0]
        values = target.model_dump(exclude={"decision_sha256"})
        if variant == "reject":
            values["decision"] = EditorialReviewDecision.REJECT
        else:
            values["reviewer_id"] = "YEPA_RESEARCH_GIANLUCA_LAMMINO"
        draft_decision = EditorialReviewDecisionV0.model_construct(
            **values, decision_sha256="0" * 64
        )
        decisions[0] = EditorialReviewDecisionV0.model_construct(
            **values,
            decision_sha256=editorial_review_decision_sha256(draft_decision),
        )
    hostile = record.record_set.model_construct(
        **record.record_set.model_dump(exclude={"decisions", "record_set_sha256"}),
        decisions=tuple(decisions),
        record_set_sha256=record.record_set.record_set_sha256,
    )
    record = EditorialReviewRecordSetOutcome.model_construct(
        status=EditorialReviewOutcomeStatus.COMPLETED,
        record_set=hostile,
        blocking_findings=(),
    )
    outcome = build_piemonte_editorial_review_application_plan(
        draft,
        documents,
        packet,
        record_input,
        record,
        packet_file_sha256=AUTHORIZED_PACKET_FILE_SHA256,
        record_set_input_file_sha256=AUTHORIZED_RECORD_SET_INPUT_FILE_SHA256,
        record_set_file_sha256=AUTHORIZED_RECORD_SET_FILE_SHA256,
    )
    assert outcome.status is EditorialReviewApplicationStatus.BLOCKED
    assert outcome.plan is None


@pytest.mark.parametrize("tamper", ["manifest", "rule", "suite", "partial"])
def test_changed_or_partially_approved_pack_blocks(
    tmp_path: Path, tamper: str
) -> None:
    draft, documents, packet, record_input, record = _authorized_inputs(tmp_path)
    changed = list(documents)
    path = {
        "manifest": "manifest.yaml",
        "rule": "rules/SUBJ-001.yaml",
        "suite": "tests/SUBJ-001.yaml",
        "partial": "manifest.yaml",
    }[tamper]
    for index, item in enumerate(changed):
        if item.source_file == path:
            content = item.content
            if tamper == "partial":
                content = content.replace(b"    status: DRAFT", b"    status: APPROVED", 1)
            else:
                content += b"\n"
            changed[index] = type(item)(
                source_file=item.source_file,
                content=content,
                source_sha256=hashlib.sha256(content).hexdigest(),
            )
            break
    outcome = build_piemonte_editorial_review_application_plan(
        draft,
        tuple(changed),
        packet,
        record_input,
        record,
        packet_file_sha256=AUTHORIZED_PACKET_FILE_SHA256,
        record_set_input_file_sha256=AUTHORIZED_RECORD_SET_INPUT_FILE_SHA256,
        record_set_file_sha256=AUTHORIZED_RECORD_SET_FILE_SHA256,
    )
    assert outcome.blocking_findings[0].reason_code is (
        EditorialReviewApplicationFindingCode.PRE_APPLICATION_SNAPSHOT_MISMATCH
    )
    assert outcome.plan is None


def test_subclass_and_hostile_inputs_do_not_escape_fail_closed_boundary(
    tmp_path: Path,
) -> None:
    draft, documents, packet, record_input, record = _authorized_inputs(tmp_path)

    class PacketSubclass(EditorialReviewPacketOutcome):
        pass

    supplied = PacketSubclass.model_validate(packet.model_dump())
    outcome = build_piemonte_editorial_review_application_plan(
        draft,
        documents,
        supplied,
        record_input,
        record,
        packet_file_sha256=AUTHORIZED_PACKET_FILE_SHA256,
        record_set_input_file_sha256=AUTHORIZED_RECORD_SET_INPUT_FILE_SHA256,
        record_set_file_sha256=AUTHORIZED_RECORD_SET_FILE_SHA256,
    )
    assert outcome.blocking_findings[0].reason_code is (
        EditorialReviewApplicationFindingCode.INPUT_TYPE_INVALID
    )


def test_legacy_packet_shape_and_unsafe_json_are_rejected(tmp_path: Path) -> None:
    variants = (
        b"\xef\xbb\xbf{}",
        b'{"status":"COMPLETED","status":"BLOCKED"}',
        b'{"number":NaN}',
        b'{"number":1e9999}',
        b"{}{}",
        b"\xff",
    )
    for index, content in enumerate(variants):
        path = tmp_path / f"input-{index}.json"
        path.write_bytes(content)
        with pytest.raises(_CliInputError):
            _read_json_artifact(path, EditorialReviewPacketOutcome)


def test_application_plan_hash_rejects_tampering(tmp_path: Path) -> None:
    _inputs, outcome = _application(tmp_path)
    assert outcome.plan is not None
    values = outcome.plan.model_dump(exclude={"application_plan_sha256"})
    values["applied_pack_semantic_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        EditorialReviewApplicationPlanV0(
            **values,
            application_plan_sha256=outcome.plan.application_plan_sha256,
        )
