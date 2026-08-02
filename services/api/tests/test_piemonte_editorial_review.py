from __future__ import annotations

import hashlib
import io
import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from pydantic import ValidationError
from test_editorial_review_models import _hash_coherent_binding_tampering

import afos_api.rule_packs.piemonte_editorial_review as workflow
import afos_api.rule_packs.piemonte_editorial_review_cli as cli
from afos_api.rule_packs import (
    build_piemonte_editorial_review_packet,
    evaluate_piemonte_editorial_review,
    load_declared_candidate_documents,
    validate_draft_rule_pack,
)
from afos_api.rule_packs.editorial_review_hashes import (
    editorial_interpretation_snapshot_record_sha256,
    editorial_review_decision_record_sha256,
    editorial_review_packet_record_sha256,
    editorial_review_record_set_record_sha256,
)
from afos_api.rule_packs.editorial_review_models import (
    EDITORIAL_REVIEW_CONTRACT_VERSION,
    EditorialInterpretationSnapshotV0,
    EditorialReviewDecision,
    EditorialReviewDecisionV0,
    EditorialReviewFindingCode,
    EditorialReviewOutcomeStatus,
    EditorialReviewPacketV0,
    EditorialReviewRecordSetV0,
)
from afos_api.rule_packs.loader import LoadedEditorialDocument
from afos_api.rule_packs.models import DraftRulePackValidation

PACK_ROOT = (
    Path(__file__).resolve().parents[3]
    / "rule-packs"
    / "it"
    / "piemonte"
    / "voucher-digitalizzazione-pmi-2026"
)
PACKET_METADATA = {
    "packet_id": "SYNTHETIC.PIEMONTE.EDITORIAL.PACKET",
    "prepared_at": "2026-08-02T10:00:00Z",
    "prepared_by": "SYNTHETIC.PACKET.OPERATOR",
}
RECORD_METADATA = {
    "record_set_id": "SYNTHETIC.PIEMONTE.EDITORIAL.RECORD-SET",
    "recorded_at": "2026-08-02T12:00:00Z",
    "recorded_by": "SYNTHETIC.RECORD.OPERATOR",
}


class _ChunkedBuffer:
    def __init__(self, payload: bytes, chunk_size: int) -> None:
        self._payload = payload
        self._chunk_size = chunk_size
        self._position = 0

    def read(self, size: int = -1) -> bytes:
        if self._position >= len(self._payload):
            return b""
        requested = len(self._payload) if size < 0 else size
        length = min(requested, self._chunk_size)
        end = min(self._position + length, len(self._payload))
        result = self._payload[self._position : end]
        self._position = end
        return result


class _BinaryStdin:
    def __init__(self, payload: bytes, chunk_size: int = 64 * 1024) -> None:
        self.buffer = _ChunkedBuffer(payload, chunk_size)


def packet_inputs():
    draft = validate_draft_rule_pack(PACK_ROOT)
    documents = load_declared_candidate_documents(PACK_ROOT, draft)
    return draft, documents


def real_packet() -> EditorialReviewPacketV0:
    draft, documents = packet_inputs()
    outcome = build_piemonte_editorial_review_packet(
        draft, documents, **PACKET_METADATA
    )
    assert outcome.packet is not None
    return outcome.packet


def decisions_for(
    packet: EditorialReviewPacketV0,
    *,
    reject_index: int | None = None,
) -> tuple[EditorialReviewDecisionV0, ...]:
    result = []
    for index, snapshot in enumerate(packet.interpretations):
        values = {
            "schema_version": "afos.editorial-review-decision/v0",
            "editorial_review_contract_version": EDITORIAL_REVIEW_CONTRACT_VERSION,
            "packet_id": packet.packet_id,
            "packet_sha256": packet.packet_sha256,
            "interpretation_id": snapshot.interpretation_id,
            "interpretation_version": snapshot.interpretation_version,
            "interpretation_snapshot_sha256": snapshot.interpretation_snapshot_sha256,
            "reviewer_id": "SYNTHETIC.EDITORIAL.REVIEWER",
            "decision": (
                EditorialReviewDecision.REJECT
                if reject_index == index
                else EditorialReviewDecision.APPROVE
            ),
            "reviewed_at": "2026-08-02T11:00:00Z",
            "decision_record_id": f"SYNTHETIC.EDITORIAL.DECISION.{index + 1:03d}",
            "rationale_reference_id": f"SYNTHETIC.REVIEW.BASIS.{index + 1:03d}",
        }
        result.append(
            EditorialReviewDecisionV0(
                **values,  # type: ignore[arg-type]
                decision_sha256=editorial_review_decision_record_sha256(**values),
            )
        )
    return tuple(result)


def record_set_json_bytes(packet: EditorialReviewPacketV0 | None = None) -> bytes:
    trusted_packet = real_packet() if packet is None else packet
    return json.dumps(
        {
            "packet": trusted_packet.model_dump(mode="json"),
            "decisions": [
                item.model_dump(mode="json") for item in decisions_for(trusted_packet)
            ],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def record_set_cli_args() -> tuple[str, ...]:
    return (
        "record-set",
        "--record-set-id",
        RECORD_METADATA["record_set_id"],
        "--recorded-at",
        RECORD_METADATA["recorded_at"],
        "--recorded-by",
        RECORD_METADATA["recorded_by"],
    )


def rehashed_decision(
    decision: EditorialReviewDecisionV0, **changes: object
) -> EditorialReviewDecisionV0:
    values = decision.model_dump(mode="python", exclude={"decision_sha256"})
    values.update(changes)
    return EditorialReviewDecisionV0(
        **values,  # type: ignore[arg-type]
        decision_sha256=editorial_review_decision_record_sha256(**values),
    )


def test_real_packet_is_completed_deterministic_and_fully_bound() -> None:
    draft, documents = packet_inputs()
    first = build_piemonte_editorial_review_packet(
        draft, documents, **PACKET_METADATA
    )
    second = build_piemonte_editorial_review_packet(
        draft, tuple(reversed(documents)), **PACKET_METADATA
    )
    assert first.status is EditorialReviewOutcomeStatus.COMPLETED
    assert first.blocking_findings == ()
    assert first.packet is not None and second.packet is not None
    assert first.packet == second.packet
    assert len(first.packet.artifact_catalog) == 25
    assert len(first.packet.interpretations) == 12
    assert first.packet.pack_id == "IT.PIE.VDPMI2026"
    assert first.packet.measure_version == "V7_17.07.2026"
    assert first.packet.manifest_source_sha256 == (
        "ab7712fbc0a8f5cfa25834c1dd3f23883f7f0d116792f321256e5e60dff8e103"
    )
    assert first.packet.draft_pack_semantic_sha256 == (
        "95500ee51267fc5393aec7e88068b2c4805682ef18e388ea41d3d1b2c7692e0e"
    )
    for index, snapshot in enumerate(first.packet.interpretations, start=1):
        assert snapshot.interpretation_id.endswith(f".{index:03d}")
        assert snapshot.linked_rule_id.endswith(f".{index:03d}")
        assert snapshot.lifecycle_status == "DRAFT"
        assert snapshot.authored_by == "YEPA_RESEARCH_GIANLUCA_LAMMINO"
        assert snapshot.source_references[0].source_id == "IT.PIE.VDPMI2026.BANDO"
        compiled = next(
            item
            for item in draft.compiled_rules
            if item.interpretation_id == snapshot.interpretation_id
        )
        interpretation = next(
            item
            for item in draft.manifest.interpretations  # type: ignore[union-attr]
            if item.interpretation_id == snapshot.interpretation_id
        )
        assert snapshot.linked_rule_id == compiled.rule.id
        assert snapshot.linked_rule_semantic_sha256 == compiled.semantic_sha256
        assert snapshot.title == interpretation.title
        assert snapshot.rationale == interpretation.rationale


def test_packet_generation_does_not_modify_rule_pack() -> None:
    before = {
        path.relative_to(PACK_ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in PACK_ROOT.rglob("*")
        if path.is_file()
    }
    real_packet()
    after = {
        path.relative_to(PACK_ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in PACK_ROOT.rglob("*")
        if path.is_file()
    }
    assert after == before


@pytest.mark.parametrize("variant", ["foreign", "subclass", "constructed", "hostile"])
def test_untrusted_draft_shapes_are_blocked(variant: str) -> None:
    draft, documents = packet_inputs()

    class DraftSubclass(DraftRulePackValidation):
        pass

    class HostileDraft:
        @property
        def report(self):
            raise AssertionError("SECRET-DRAFT-PROPERTY")

    supplied: object
    if variant == "foreign":
        supplied = object()
    elif variant == "subclass":
        supplied = DraftSubclass.model_validate_json(draft.model_dump_json())
    elif variant == "constructed":
        supplied = DraftRulePackValidation.model_construct()
    else:
        supplied = HostileDraft()
    outcome = build_piemonte_editorial_review_packet(  # type: ignore[arg-type]
        supplied, documents, **PACKET_METADATA
    )
    assert outcome.status is EditorialReviewOutcomeStatus.BLOCKED
    assert outcome.packet is None
    assert outcome.blocking_findings[0].reason_code is (
        EditorialReviewFindingCode.INPUT_DRAFT_INCOHERENT
    )
    assert "SECRET" not in outcome.model_dump_json()


@pytest.mark.parametrize("variant", ["missing", "extra", "duplicate", "oversized"])
def test_document_catalog_shape_is_blocked_before_processing(variant: str) -> None:
    draft, documents = packet_inputs()
    extra = LoadedEditorialDocument(
        source_file="rules/EXTRA.yaml",
        content=b"extra",
        source_sha256=hashlib.sha256(b"extra").hexdigest(),
    )
    if variant == "missing":
        supplied = documents[:-1]
    elif variant == "extra":
        supplied = (*documents, extra)
    elif variant == "duplicate":
        supplied = (*documents[:-1], documents[0])
    else:
        supplied = (*documents, *documents)
    outcome = build_piemonte_editorial_review_packet(
        draft, supplied, **PACKET_METADATA
    )
    assert outcome.status is EditorialReviewOutcomeStatus.BLOCKED
    assert outcome.packet is None
    assert outcome.blocking_findings[0].reason_code is (
        EditorialReviewFindingCode.DOCUMENT_CATALOG_INCOHERENT
    )


def test_modified_document_with_recalculated_hash_is_blocked() -> None:
    draft, documents = packet_inputs()
    target = next(item for item in documents if item.source_file == "rules/SUBJ-001.yaml")
    content = target.content + b"\n# changed\n"
    changed = replace(
        target, content=content, source_sha256=hashlib.sha256(content).hexdigest()
    )
    supplied = tuple(changed if item is target else item for item in documents)
    outcome = build_piemonte_editorial_review_packet(
        draft, supplied, **PACKET_METADATA
    )
    assert outcome.status is EditorialReviewOutcomeStatus.BLOCKED
    assert outcome.packet is None


@pytest.mark.parametrize(
    "metadata",
    [
        {"packet_id": "bad id"},
        {"prepared_at": "2026-08-02T10:00:00+00:00"},
        {"prepared_by": ""},
    ],
)
def test_packet_metadata_is_explicit_and_validated(metadata: dict[str, str]) -> None:
    draft, documents = packet_inputs()
    supplied = {**PACKET_METADATA, **metadata}
    outcome = build_piemonte_editorial_review_packet(draft, documents, **supplied)
    assert outcome.status is EditorialReviewOutcomeStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is (
        EditorialReviewFindingCode.PACKET_METADATA_INVALID
    )


def test_all_approve_produces_completed_all_approved_record_set() -> None:
    packet = real_packet()
    outcome = evaluate_piemonte_editorial_review(
        packet, decisions_for(packet), **RECORD_METADATA
    )
    assert outcome.status is EditorialReviewOutcomeStatus.COMPLETED
    assert outcome.blocking_findings == ()
    assert outcome.record_set is not None
    assert outcome.record_set.approve_count == 12
    assert outcome.record_set.reject_count == 0
    assert outcome.record_set.all_approved is True


def test_reject_is_completed_but_not_all_approved() -> None:
    packet = real_packet()
    outcome = evaluate_piemonte_editorial_review(
        packet, decisions_for(packet, reject_index=4), **RECORD_METADATA
    )
    assert outcome.status is EditorialReviewOutcomeStatus.COMPLETED
    assert outcome.record_set is not None
    assert outcome.record_set.approve_count == 11
    assert outcome.record_set.reject_count == 1
    assert outcome.record_set.all_approved is False


def test_decision_input_order_does_not_affect_record_set_or_hash() -> None:
    packet = real_packet()
    decisions = decisions_for(packet)
    first = evaluate_piemonte_editorial_review(packet, decisions, **RECORD_METADATA)
    second = evaluate_piemonte_editorial_review(
        packet, tuple(reversed(decisions)), **RECORD_METADATA
    )
    assert first == second


@pytest.mark.parametrize("variant", ["missing", "extra", "duplicate", "oversized"])
def test_decision_catalog_cardinality_and_uniqueness_are_fail_closed(
    variant: str,
) -> None:
    packet = real_packet()
    decisions = decisions_for(packet)
    if variant == "missing":
        supplied = decisions[:-1]
    elif variant == "extra":
        supplied = (*decisions, decisions[0])
    elif variant == "duplicate":
        supplied = (*decisions[:-1], decisions[0])
    else:
        supplied = (*decisions, *decisions)
    outcome = evaluate_piemonte_editorial_review(packet, supplied, **RECORD_METADATA)
    assert outcome.status is EditorialReviewOutcomeStatus.BLOCKED
    assert outcome.record_set is None


def test_duplicate_decision_record_id_is_blocked() -> None:
    packet = real_packet()
    decisions = list(decisions_for(packet))
    decisions[1] = rehashed_decision(
        decisions[1], decision_record_id=decisions[0].decision_record_id
    )
    outcome = evaluate_piemonte_editorial_review(
        packet, tuple(decisions), **RECORD_METADATA
    )
    assert outcome.status is EditorialReviewOutcomeStatus.BLOCKED
    assert outcome.record_set is None


@pytest.mark.parametrize(
    "change",
    [
        {"reviewer_id": "YEPA_RESEARCH_GIANLUCA_LAMMINO"},
        {"packet_sha256": "a" * 64},
        {"interpretation_snapshot_sha256": "b" * 64},
        {"reviewed_at": "2026-08-02T09:00:00Z"},
    ],
)
def test_decision_binding_mismatches_are_blocked(change: dict[str, object]) -> None:
    packet = real_packet()
    decisions = list(decisions_for(packet))
    decisions[0] = rehashed_decision(decisions[0], **change)
    outcome = evaluate_piemonte_editorial_review(
        packet, tuple(decisions), **RECORD_METADATA
    )
    assert outcome.status is EditorialReviewOutcomeStatus.BLOCKED
    assert outcome.record_set is None
    assert outcome.blocking_findings[0].reason_code is (
        EditorialReviewFindingCode.DECISION_BINDING_MISMATCH
    )


def test_hash_coherent_packet_snapshot_tampering_invalidates_old_decisions() -> None:
    packet = real_packet()
    decisions = decisions_for(packet)
    packet_values = packet.model_dump(mode="python", exclude={"packet_sha256"})
    snapshot_values = packet.interpretations[0].model_dump(
        mode="python", exclude={"interpretation_snapshot_sha256"}
    )
    snapshot_values["title"] = "Hash coherent but unauthoritative title"
    snapshot = EditorialInterpretationSnapshotV0(
        **snapshot_values,  # type: ignore[arg-type]
        interpretation_snapshot_sha256=(
            editorial_interpretation_snapshot_record_sha256(**snapshot_values)
        ),
    )
    packet_values["interpretations"] = (snapshot, *packet.interpretations[1:])
    tampered = EditorialReviewPacketV0(
        **packet_values,  # type: ignore[arg-type]
        packet_sha256=editorial_review_packet_record_sha256(**packet_values),
    )
    outcome = evaluate_piemonte_editorial_review(
        tampered, decisions, **RECORD_METADATA
    )
    assert outcome.status is EditorialReviewOutcomeStatus.BLOCKED
    assert outcome.record_set is None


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
    ],
)
def test_record_set_boundary_rejects_hash_coherent_packet_tampering(
    variant: str,
) -> None:
    real = real_packet()
    tampered = EditorialReviewPacketV0.model_construct(
        **_hash_coherent_binding_tampering(variant)
    )
    outcome = evaluate_piemonte_editorial_review(
        tampered, decisions_for(real), **RECORD_METADATA
    )
    assert outcome.status is EditorialReviewOutcomeStatus.BLOCKED
    assert outcome.record_set is None
    assert outcome.blocking_findings[0].reason_code is (
        EditorialReviewFindingCode.INPUT_PACKET_INCOHERENT
    )


def test_hash_coherent_record_set_counter_tampering_is_rejected() -> None:
    packet = real_packet()
    outcome = evaluate_piemonte_editorial_review(
        packet, decisions_for(packet), **RECORD_METADATA
    )
    assert outcome.record_set is not None
    payload = outcome.record_set.model_dump(
        mode="python", exclude={"record_set_sha256"}
    )
    payload["approve_count"] = 11
    payload["reject_count"] = 1
    payload["all_approved"] = False
    payload["record_set_sha256"] = editorial_review_record_set_record_sha256(
        **payload
    )
    with pytest.raises(ValidationError):
        EditorialReviewRecordSetV0.model_validate(payload)


@pytest.mark.parametrize("variant", ["subclass", "foreign", "constructed", "hostile"])
def test_untrusted_packet_shapes_are_blocked(variant: str) -> None:
    packet = real_packet()

    class PacketSubclass(EditorialReviewPacketV0):
        pass

    class HostilePacket:
        @property
        def packet_sha256(self):
            raise AssertionError("SECRET-PACKET-PROPERTY")

    if variant == "subclass":
        supplied = PacketSubclass.model_validate_json(packet.model_dump_json())
    elif variant == "foreign":
        supplied = object()
    elif variant == "constructed":
        supplied = EditorialReviewPacketV0.model_construct()
    else:
        supplied = HostilePacket()
    outcome = evaluate_piemonte_editorial_review(  # type: ignore[arg-type]
        supplied, decisions_for(packet), **RECORD_METADATA
    )
    assert outcome.status is EditorialReviewOutcomeStatus.BLOCKED
    assert outcome.record_set is None
    assert "SECRET" not in outcome.model_dump_json()


@pytest.mark.parametrize("variant", ["subclass", "foreign", "constructed", "hostile"])
def test_untrusted_decision_shapes_are_blocked(variant: str) -> None:
    packet = real_packet()
    decisions = list(decisions_for(packet))

    class DecisionSubclass(EditorialReviewDecisionV0):
        pass

    class HostileDecision:
        @property
        def decision_record_id(self):
            raise AssertionError("SECRET-DECISION-PROPERTY")

    if variant == "subclass":
        supplied = DecisionSubclass.model_validate_json(decisions[0].model_dump_json())
    elif variant == "foreign":
        supplied = object()
    elif variant == "constructed":
        supplied = EditorialReviewDecisionV0.model_construct()
    else:
        supplied = HostileDecision()
    decisions[0] = supplied  # type: ignore[assignment]
    outcome = evaluate_piemonte_editorial_review(
        packet, tuple(decisions), **RECORD_METADATA  # type: ignore[arg-type]
    )
    assert outcome.status is EditorialReviewOutcomeStatus.BLOCKED
    assert outcome.record_set is None
    assert "SECRET" not in outcome.model_dump_json()


def test_sensitive_packet_build_exception_is_sanitized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    draft, documents = packet_inputs()

    def explode(*args, **kwargs):
        raise RuntimeError("SECRET-PACKET-BUILD-MARKER")

    monkeypatch.setattr(workflow, "_build_packet", explode)
    outcome = build_piemonte_editorial_review_packet(
        draft, documents, **PACKET_METADATA
    )
    assert outcome.status is EditorialReviewOutcomeStatus.BLOCKED
    assert outcome.packet is None
    assert "SECRET" not in outcome.model_dump_json()


def test_sensitive_decision_round_trip_exception_is_sanitized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    packet = real_packet()
    decisions = decisions_for(packet)

    def explode(*args, **kwargs):
        raise RuntimeError("SECRET-DECISION-ROUNDTRIP-MARKER")

    monkeypatch.setattr(EditorialReviewDecisionV0, "model_dump_json", explode)
    outcome = evaluate_piemonte_editorial_review(
        packet, decisions, **RECORD_METADATA
    )
    assert outcome.status is EditorialReviewOutcomeStatus.BLOCKED
    assert outcome.record_set is None
    assert "SECRET" not in outcome.model_dump_json()


def test_boundary_does_not_call_downstream_publication_components(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*args, **kwargs):
        raise AssertionError("downstream boundary must not be called")

    import afos_api.rule_packs.approval as approval
    import afos_api.rule_packs.candidate as candidate
    import afos_api.rule_packs.piemonte_publication_readiness as readiness
    import afos_api.rule_packs.publication_policy as publication_policy
    import afos_api.rule_packs.release as release
    import afos_api.rule_packs.release_registry as registry
    import afos_api.rule_packs.runner as runner
    import afos_api.rule_packs.runtime_evaluation as runtime

    monkeypatch.setattr(candidate, "prepare_candidate", forbidden)
    monkeypatch.setattr(runner, "run_candidate_tests", forbidden)
    monkeypatch.setattr(approval, "evaluate_approval_record", forbidden)
    monkeypatch.setattr(publication_policy, "evaluate_publication_policy", forbidden)
    monkeypatch.setattr(readiness, "build_piemonte_publication_readiness", forbidden)
    monkeypatch.setattr(release, "build_publication_release", forbidden)
    monkeypatch.setattr(registry, "resolve_executable_rule_pack", forbidden)
    monkeypatch.setattr(runtime, "evaluate_executable_rule_pack", forbidden)
    packet = real_packet()
    outcome = evaluate_piemonte_editorial_review(
        packet, decisions_for(packet), **RECORD_METADATA
    )
    assert outcome.status is EditorialReviewOutcomeStatus.COMPLETED


def test_packet_cli_is_deterministic_stdout_only(
    capsys: pytest.CaptureFixture[str],
) -> None:
    manifest_before = (PACK_ROOT / "manifest.yaml").read_bytes()
    args = (
        "packet",
        "--pack-root",
        str(PACK_ROOT),
        "--packet-id",
        PACKET_METADATA["packet_id"],
        "--prepared-at",
        PACKET_METADATA["prepared_at"],
        "--prepared-by",
        PACKET_METADATA["prepared_by"],
    )
    assert cli.main(args) == 0
    first = capsys.readouterr()
    assert first.err == ""
    assert json.loads(first.out)["status"] == "COMPLETED"
    assert cli.main(args) == 0
    second = capsys.readouterr()
    assert second.err == ""
    assert second.out == first.out
    assert (PACK_ROOT / "manifest.yaml").read_bytes() == manifest_before


def test_record_set_cli_accepts_bounded_utf8_json_stdin(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    packet = real_packet()
    payload = record_set_json_bytes(packet)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(payload), encoding="utf-8"))
    result = cli.main(record_set_cli_args())
    captured = capsys.readouterr()
    assert result == 0
    assert captured.err == ""
    assert json.loads(captured.out)["record_set"]["all_approved"] is True


def test_cli_errors_are_static_with_empty_stdout(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(("packet",)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "piemonte editorial review input error\n"


def test_cli_returns_two_for_valid_blocked_outcome(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = cli.main(
        (
            "packet",
            "--pack-root",
            str(PACK_ROOT),
            "--packet-id",
            "bad id",
            "--prepared-at",
            PACKET_METADATA["prepared_at"],
            "--prepared-by",
            PACKET_METADATA["prepared_by"],
        )
    )
    captured = capsys.readouterr()
    assert result == 2
    assert captured.err == ""
    assert json.loads(captured.out)["status"] == "BLOCKED"


@pytest.mark.parametrize(
    "payload",
    [
        b'{"packet":{},"packet":{},"decisions":[]}',
        b'{"packet":{"nested":1,"nested":2},"decisions":[]}',
        b'{"packet":{"value":NaN},"decisions":[]}',
        b'{"packet":{"value":Infinity},"decisions":[]}',
        b'{"packet":{"value":-Infinity},"decisions":[]}',
        b'{"packet":{"value":1e999},"decisions":[]}',
        b'{"packet":{"value":-1e999},"decisions":[]}',
        b"\xef\xbb\xbf{\"packet\":{},\"decisions\":[]}",
        b'{"packet":{},"decisions":[]} {}',
        b'{"packet":{},"decisions":[]',
        b"\xff",
    ],
    ids=(
        "duplicate-top-level",
        "duplicate-nested",
        "nan",
        "infinity",
        "negative-infinity",
        "positive-overflow",
        "negative-overflow",
        "bom",
        "trailing-json",
        "partial-json",
        "invalid-utf8",
    ),
)
def test_record_set_cli_rejects_unsafe_json_with_static_error(
    payload: bytes,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "stdin", _BinaryStdin(payload))
    assert cli.main(record_set_cli_args()) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "piemonte editorial review input error\n"


def test_record_set_cli_reads_partial_chunks_until_eof(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "stdin", _BinaryStdin(record_set_json_bytes(), chunk_size=7))
    assert cli.main(record_set_cli_args()) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out)["status"] == "COMPLETED"


def test_record_set_cli_accepts_exact_limit_and_rejects_limit_plus_one(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    payload = record_set_json_bytes()
    assert len(payload) < cli.MAX_STDIN_BYTES
    exact = payload + b" " * (cli.MAX_STDIN_BYTES - len(payload))
    monkeypatch.setattr(sys, "stdin", _BinaryStdin(exact, chunk_size=101))
    assert cli.main(record_set_cli_args()) == 0
    accepted = capsys.readouterr()
    assert accepted.err == ""
    assert json.loads(accepted.out)["status"] == "COMPLETED"

    monkeypatch.setattr(sys, "stdin", _BinaryStdin(exact + b" ", chunk_size=101))
    assert cli.main(record_set_cli_args()) == 1
    rejected = capsys.readouterr()
    assert rejected.out == ""
    assert rejected.err == "piemonte editorial review input error\n"
