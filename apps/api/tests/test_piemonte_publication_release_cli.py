from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sys
from pathlib import Path

import pytest
from rule_pack_builders import (
    valid_automated_review_evidence,
    valid_human_approval_attestation,
)

import app.rule_packs.piemonte_publication_artifacts_cli as artifacts_cli
import app.rule_packs.piemonte_publication_release_cli as cli
import app.rule_packs.release_governance as release_governance
from app.models.approval import ApprovalDecision
from app.models.approval_governance import (
    BLOCKING_MESSAGES,
    ActorKind,
    ApprovalGovernanceBlockingFinding,
    ApprovalGovernanceBlockingReasonCode,
    ApprovalGovernanceOutcome,
    ApprovalGovernanceOutcomeStatus,
    ApprovalRecordV1Status,
    AssuranceLevel,
    GovernanceProfile,
    GovernanceRole,
)
from app.models.candidate import PublicationCandidate
from app.models.publication_policy import (
    PublicationPolicyEvaluation,
    PublicationPolicyV0,
)
from app.models.publication_readiness import PublicationReadinessBundleV0
from app.models.release import (
    BLOCKING_MESSAGES as RELEASE_BLOCKING_MESSAGES,
)
from app.models.release import (
    PublicationReleaseBlockingFinding,
    PublicationReleaseBlockingReasonCode,
    PublicationReleaseOutcomeStatus,
)
from app.models.release_governance import PublicationReleaseOutcomeV1
from app.models.runner import TestRunReport
from app.rule_packs.approval_governance import evaluate_approval_governance
from app.rule_packs.approval_governance_hashes import (
    approval_record_v1_record_sha256,
    automated_review_evidence_record_sha256,
    human_approval_attestation_record_sha256,
)
from app.rule_packs.piemonte_publication_approval import (
    build_piemonte_automated_review_evidence,
    build_piemonte_final_review_packet,
    build_piemonte_human_approval_attestation,
    evaluate_piemonte_publication_approval,
    render_piemonte_human_verification_markdown,
)
from app.rule_packs.release_governance import build_publication_release_v1

PACK_ROOT = (
    Path(__file__).resolve().parents[3]
    / "rule-packs"
    / "it"
    / "piemonte"
    / "voucher-digitalizzazione-pmi-2026"
)
UPSTREAM_METADATA = {
    "candidate_id": "IT.PIE.VDPMI2026.0.2.1.PUBLICATION-CANDIDATE.TEST",
    "candidate_created_at": "2026-08-03T13:00:00Z",
    "candidate_created_by": "YEPA_RESEARCH_GIANLUCA_LAMMINO",
    "run_id": "IT.PIE.VDPMI2026.0.2.1.TEST-RUN.TEST",
    "executed_at": "2026-08-03T13:05:00Z",
    "executed_by": "YEPA_RESEARCH_GIANLUCA_LAMMINO",
    "evaluation_id": "IT.PIE.VDPMI2026.0.2.1.POLICY-EVALUATION.TEST",
    "evaluated_at": "2026-08-03T13:10:00Z",
    "evaluated_by": "YEPA_RESEARCH_GIANLUCA_LAMMINO",
}


class _BinaryOutput:
    def __init__(self) -> None:
        self.buffer = io.BytesIO()

    def write(self, value: str) -> int:
        raise AssertionError("text stdout must not be used")


class _RecordingBuffer:
    def __init__(self, mode: str = "complete") -> None:
        self.mode = mode
        self.payload = b""
        self.calls = 0

    def write(self, payload: bytes) -> int:
        self.calls += 1
        if self.mode == "raise":
            raise BrokenPipeError("SENSITIVE output marker")
        accepted = len(payload) if self.mode == "complete" else len(payload) - 1
        self.payload += payload[:accepted]
        return accepted

    def flush(self) -> None:
        return None


class _CapturedStdout:
    def __init__(self, buffer: _RecordingBuffer) -> None:
        self.buffer = buffer

    def write(self, value: str) -> int:
        raise AssertionError("text stdout must not be used")


def _artifact_args() -> tuple[str, ...]:
    values = UPSTREAM_METADATA
    return (
        "--pack-root",
        str(PACK_ROOT),
        "--candidate-id",
        values["candidate_id"],
        "--candidate-created-at",
        values["candidate_created_at"],
        "--candidate-created-by",
        values["candidate_created_by"],
        "--run-id",
        values["run_id"],
        "--executed-at",
        values["executed_at"],
        "--executed-by",
        values["executed_by"],
        "--evaluation-id",
        values["evaluation_id"],
        "--evaluated-at",
        values["evaluated_at"],
        "--evaluated-by",
        values["evaluated_by"],
    )


def _canonical(value: object) -> bytes:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json", warnings="error")
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()


def _upstream_envelope() -> dict[str, object]:
    output = _BinaryOutput()
    original = sys.stdout
    try:
        sys.stdout = output
        assert artifacts_cli.main(_artifact_args()) == 0
    finally:
        sys.stdout = original
    return json.loads(output.buffer.getvalue())


def _write_manifest(root: Path) -> None:
    lines = []
    for name in cli.ARTIFACT_NAMES:
        digest = hashlib.sha256((root / name).read_bytes()).hexdigest()
        lines.append(f"{digest}  {name}\n")
    (root / "SHA256SUMS.txt").write_bytes("".join(lines).encode("ascii"))


def _approval_directory(root: Path) -> dict[str, object]:
    root.mkdir()
    envelope = _upstream_envelope()
    candidate = PublicationCandidate.model_validate_json(json.dumps(envelope["candidate"]))
    report = TestRunReport.model_validate_json(json.dumps(envelope["test_report"]))
    policy = PublicationPolicyV0.model_validate_json(json.dumps(envelope["policy"]))
    evaluation = PublicationPolicyEvaluation.model_validate_json(
        json.dumps(envelope["policy_evaluation"])
    )
    readiness = PublicationReadinessBundleV0.model_validate_json(json.dumps(envelope["readiness"]))
    packet = build_piemonte_final_review_packet(
        readiness,
        candidate,
        report,
        policy,
        evaluation,
        packet_id="IT.PIE.VDPMI2026.0.2.1.FINAL-REVIEW.TEST",
        prepared_at="2026-08-03T13:15:00Z",
        prepared_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
    )
    evidence = build_piemonte_automated_review_evidence(
        packet,
        (),
        evidence_id="IT.PIE.VDPMI2026.0.2.1.AUTOMATED-EVIDENCE.TEST",
        reviewer_id="YEPA_RESEARCH_LLM_REVIEWER",
        actor_kind=ActorKind.AUTOMATED_SYSTEM,
        system_id="TEST.SYSTEM",
        model_id="TEST.MODEL",
        assessment=ApprovalDecision.APPROVE,
        generated_at="2026-08-03T13:20:00Z",
    )
    human = build_piemonte_human_approval_attestation(
        packet,
        evidence,
        attestation_id="IT.PIE.VDPMI2026.0.2.1.HUMAN-ATTESTATION.TEST",
        actor_id="YEPA_RESEARCH_GIANLUCA_LAMMINO",
        actor_kind=ActorKind.HUMAN,
        role=GovernanceRole.ACCOUNTABLE_PUBLISHER,
        decision=ApprovalDecision.APPROVE,
        attested_at="2026-08-03T13:25:00Z",
        decision_record_id="IT.PIE.VDPMI2026.0.2.1.HUMAN-DECISION.TEST",
    )
    approval = evaluate_piemonte_publication_approval(
        candidate,
        report,
        policy,
        evaluation,
        readiness,
        packet,
        evidence,
        human,
        approval_record_id="IT.PIE.VDPMI2026.0.2.1.APPROVAL-RECORD.TEST",
        recorded_at="2026-08-03T13:30:00Z",
        recorded_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
    )
    values = (
        envelope,
        candidate,
        report,
        policy,
        evaluation,
        readiness,
        packet,
        evidence,
        render_piemonte_human_verification_markdown(packet, evidence),
        human,
        approval,
    )
    for name, value in zip(cli.ARTIFACT_NAMES, values, strict=True):
        payload = value.encode() if isinstance(value, str) else _canonical(value)
        (root / name).write_bytes(payload)
    _write_manifest(root)
    return {
        "candidate": candidate,
        "report": report,
        "policy": policy,
        "evaluation": evaluation,
        "readiness": readiness,
        "packet": packet,
        "evidence": evidence,
        "human": human,
        "approval": approval,
    }


def _snapshot_files(root: Path) -> tuple[tuple[str, bytes], ...]:
    return tuple((path.name, path.read_bytes()) for path in sorted(root.iterdir()))


def _restore_files(root: Path, files: tuple[tuple[str, bytes], ...]) -> None:
    root.mkdir()
    for name, payload in files:
        (root / name).write_bytes(payload)


@pytest.fixture(scope="module")
def _approval_files(tmp_path_factory: pytest.TempPathFactory) -> tuple[tuple[str, bytes], ...]:
    # Only the fixed nominal input is reused, as immutable bytes. Direct builder
    # calls in tests still recompute changed metadata, hostile chains and oracles.
    root = tmp_path_factory.mktemp("approval-seed") / "approval-001"
    _approval_directory(root)
    return _snapshot_files(root)


@pytest.fixture
def approval_dir(tmp_path: Path, _approval_files: tuple[tuple[str, bytes], ...]) -> Path:
    root = tmp_path / "approval-001"
    _restore_files(root, _approval_files)
    return root


def _args(approval: Path, pack: Path = PACK_ROOT, **changes: str) -> tuple[str, ...]:
    values = {
        "release_id": cli.EXPECTED_RELEASE_ID,
        "released_at": "2026-08-03T13:30:00Z",
        "released_by": cli.EXPECTED_RELEASED_BY,
        "decision_record_id": cli.EXPECTED_DECISION_RECORD_ID,
        **changes,
    }
    return (
        "--approval-dir",
        str(approval),
        "--pack-root",
        str(pack),
        "--release-id",
        values["release_id"],
        "--released-at",
        values["released_at"],
        "--released-by",
        values["released_by"],
        "--decision-record-id",
        values["decision_record_id"],
    )


def _run(monkeypatch, capsys, args: tuple[str, ...]):
    buffer = _RecordingBuffer()
    monkeypatch.setattr(sys, "stdout", _CapturedStdout(buffer))
    result = cli.main(args)
    error = capsys.readouterr().err
    return result, buffer, error


def _replace_json(root: Path, name: str, transform) -> None:
    value = json.loads((root / name).read_bytes())
    transform(value)
    (root / name).write_bytes(_canonical(value))
    _write_manifest(root)


def _release(chain: dict[str, object], record) -> PublicationReleaseOutcomeV1:
    return build_publication_release_v1(
        chain["candidate"],
        chain["report"],
        chain["policy"],
        chain["evaluation"],
        record,
        release_id=cli.EXPECTED_RELEASE_ID,
        released_at="2026-08-03T13:30:00Z",
        released_by=cli.EXPECTED_RELEASED_BY,
        decision_record_id=cli.EXPECTED_DECISION_RECORD_ID,
    )


def _rehash_record(record, **changes):
    values = record.model_dump(mode="python", exclude={"approval_record_sha256"}, warnings="error")
    values.update(changes)
    return record.model_copy(
        update={
            **changes,
            "approval_record_sha256": approval_record_v1_record_sha256(**values),
        }
    )


def _assert_blocked_without_artifacts(outcome: PublicationReleaseOutcomeV1) -> None:
    assert outcome.status is PublicationReleaseOutcomeStatus.BLOCKED
    assert outcome.rule_pack_release is None
    assert outcome.executable_rule_pack is None
    assert outcome.blocking_findings


def test_real_equivalent_chain_releases_exact_governed_artifacts(
    approval_dir, monkeypatch, capsys
) -> None:
    result, output, error = _run(monkeypatch, capsys, _args(approval_dir))
    assert result == 0
    assert error == ""
    assert output.calls == 1
    assert len(output.payload) <= cli.MAX_STDOUT_BYTES
    assert not output.payload.startswith(b"\xef\xbb\xbf")
    parsed = json.loads(output.payload)
    assert output.payload == _canonical(parsed)
    outcome = PublicationReleaseOutcomeV1.model_validate_json(output.payload, strict=True)
    assert outcome.status is PublicationReleaseOutcomeStatus.RELEASED
    assert outcome.release_violations == outcome.blocking_findings == ()
    assert outcome.rule_pack_release is not None
    assert outcome.executable_rule_pack is not None
    assert outcome.rule_pack_release.release_id == cli.EXPECTED_RELEASE_ID
    assert (
        outcome.rule_pack_release.governance_profile
        is GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER
    )
    assert outcome.rule_pack_release.assurance_level is AssuranceLevel.HUMAN_CONFIRMED
    assert outcome.executable_rule_pack.release_sha256 == outcome.rule_pack_release.release_sha256
    assert len(outcome.rule_pack_release.transitions) == 12
    assert len(outcome.executable_rule_pack.entries) == 12


def test_release_boundary_is_called_once_and_only_after_preflight(
    approval_dir, monkeypatch, capsys
) -> None:
    calls = 0
    original = cli.build_publication_release_v1

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(cli, "build_publication_release_v1", counted)
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 0
    assert calls == 1

    (approval_dir / "08-human-verification.md").write_bytes(b"divergent\n")
    _write_manifest(approval_dir)
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1
    assert calls == 1


def test_application_blocked_outcome_is_complete_exit_two(
    approval_dir, monkeypatch, capsys
) -> None:
    code = PublicationReleaseBlockingReasonCode.RELEASE_BUILD_FAILED
    blocked = PublicationReleaseOutcomeV1(
        status=PublicationReleaseOutcomeStatus.BLOCKED,
        rule_pack_release=None,
        executable_rule_pack=None,
        release_violations=(),
        blocking_findings=(
            PublicationReleaseBlockingFinding(
                reason_code=code,
                message=RELEASE_BLOCKING_MESSAGES[code],
            ),
        ),
    )
    calls = 0

    def return_blocked(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1
        return blocked

    monkeypatch.setattr(cli, "build_publication_release_v1", return_blocked)
    result, output, error = _run(monkeypatch, capsys, _args(approval_dir))
    assert result == 2
    assert calls == 1
    assert output.calls == 1
    assert PublicationReleaseOutcomeV1.model_validate_json(output.payload) == blocked
    assert error == cli.STATIC_NOT_RELEASED + "\n"


def test_generic_governance_record_preserves_previous_release_behavior(tmp_path) -> None:
    chain = _approval_directory(tmp_path / "generic")
    evidence = valid_automated_review_evidence(
        chain["candidate"],
        chain["report"],
        chain["policy"],
        chain["evaluation"],
        generated_at="2026-08-03T13:20:00Z",
    )
    human = valid_human_approval_attestation(
        chain["candidate"],
        chain["report"],
        chain["policy"],
        chain["evaluation"],
        attested_at="2026-08-03T13:25:00Z",
        automated_evidence_id=evidence.evidence_id,
        automated_evidence_sha256=evidence.evidence_sha256,
    )
    approval = evaluate_approval_governance(
        chain["candidate"],
        chain["report"],
        chain["policy"],
        chain["evaluation"],
        (human,),
        (evidence,),
        governance_profile=GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
        assurance_level=AssuranceLevel.HUMAN_CONFIRMED,
        approval_record_id="IT.PIE.VDPMI2026.0.2.1.GENERIC-APPROVAL.TEST",
        recorded_at="2026-08-03T13:30:00Z",
        recorded_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
    )
    assert approval.approval_record is not None
    outcome = _release(chain, approval.approval_record)
    assert outcome.status is PublicationReleaseOutcomeStatus.RELEASED


@pytest.mark.parametrize(
    "changes",
    (
        {"final_review_packet_id": "IT.PIE.VDPMI2026.0.2.1.OTHER-PACKET.TEST"},
        {"final_review_packet_sha256": "0" * 64},
        {"final_review_packet_id": None, "final_review_packet_sha256": None},
        {"final_review_packet_id": None},
        {"final_review_packet_sha256": None},
    ),
)
def test_packet_binding_tampering_with_recalculated_record_hash_is_blocked(
    tmp_path, changes
) -> None:
    chain = _approval_directory(tmp_path / "packet-tamper")
    record = chain["approval"].approval_record
    assert record is not None
    tampered = _rehash_record(record, **changes)
    _assert_blocked_without_artifacts(_release(chain, tampered))


def test_divergent_evidence_packet_binding_and_substitution_are_blocked(tmp_path) -> None:
    chain = _approval_directory(tmp_path / "evidence-tamper")
    record = chain["approval"].approval_record
    assert record is not None
    evidence = record.automated_review_evidence[0]
    values = evidence.model_dump(mode="python", exclude={"evidence_sha256"})
    values["final_review_packet_id"] = "IT.PIE.VDPMI2026.OTHER-PACKET.TEST"
    divergent = evidence.model_copy(
        update={
            "final_review_packet_id": values["final_review_packet_id"],
            "evidence_sha256": automated_review_evidence_record_sha256(**values),
        }
    )
    _assert_blocked_without_artifacts(
        _release(
            chain,
            _rehash_record(record, automated_review_evidence=(divergent,)),
        )
    )

    values = evidence.model_dump(mode="python", exclude={"evidence_sha256"})
    values["evidence_id"] = "IT.PIE.VDPMI2026.REPLACEMENT-EVIDENCE.TEST"
    replacement = evidence.model_copy(
        update={
            "evidence_id": values["evidence_id"],
            "evidence_sha256": automated_review_evidence_record_sha256(**values),
        }
    )
    _assert_blocked_without_artifacts(
        _release(
            chain,
            _rehash_record(record, automated_review_evidence=(replacement,)),
        )
    )


def test_divergent_approval_record_hash_is_blocked(tmp_path) -> None:
    chain = _approval_directory(tmp_path / "hash-tamper")
    record = chain["approval"].approval_record
    assert record is not None
    tampered = record.model_copy(update={"approval_record_sha256": "0" * 64})
    _assert_blocked_without_artifacts(_release(chain, tampered))


def test_packet_replay_recalculates_extended_digest_before_exact_comparison(
    tmp_path, monkeypatch
) -> None:
    chain = _approval_directory(tmp_path / "digest-replay")
    record = chain["approval"].approval_record
    assert record is not None
    calls = 0
    original = release_governance.approval_record_v1_record_sha256

    def counted(**values):
        nonlocal calls
        calls += 1
        return original(**values)

    monkeypatch.setattr(release_governance, "approval_record_v1_record_sha256", counted)
    assert _release(chain, record).status is PublicationReleaseOutcomeStatus.RELEASED
    assert calls == 1


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("actor_id", "OTHER.HUMAN"),
        ("role", GovernanceRole.INDEPENDENT_REVIEWER),
        ("decision", ApprovalDecision.REJECT),
    ),
)
def test_rehashed_human_actor_role_and_decision_tampering_is_blocked(
    tmp_path, field, value
) -> None:
    chain = _approval_directory(tmp_path / f"human-{field}")
    record = chain["approval"].approval_record
    assert record is not None
    human = record.human_attestations[0]
    values = human.model_dump(mode="python", exclude={"attestation_sha256"})
    values[field] = value
    changed = human.model_copy(
        update={
            field: value,
            "attestation_sha256": human_approval_attestation_record_sha256(**values),
        }
    )
    tampered = _rehash_record(record, human_attestations=(changed,))
    _assert_blocked_without_artifacts(_release(chain, tampered))


@pytest.mark.parametrize(
    "changes",
    (
        {"governance_profile": GovernanceProfile.DUAL_HUMAN_REVIEW},
        {"assurance_level": AssuranceLevel.PROVISIONAL},
        {"status": ApprovalRecordV1Status.PROVISIONAL},
    ),
)
def test_rehashed_profile_assurance_and_status_tampering_is_blocked(tmp_path, changes) -> None:
    chain = _approval_directory(tmp_path / "classification-tamper")
    record = chain["approval"].approval_record
    assert record is not None
    _assert_blocked_without_artifacts(_release(chain, _rehash_record(record, **changes)))


@pytest.mark.parametrize(
    ("change", "value"),
    (
        ("release_id", "wrong.release"),
        ("released_by", "wrong.actor"),
        ("decision_record_id", "wrong.decision"),
        ("released_at", "2026-08-03T13:29:59Z"),
        ("release_id", ""),
        ("released_by", "x" * 101),
        ("decision_record_id", "bad\nvalue"),
    ),
)
def test_invalid_or_undeliberated_metadata_is_rejected(
    approval_dir, monkeypatch, capsys, change, value
) -> None:
    result, output, error = _run(monkeypatch, capsys, _args(approval_dir, **{change: value}))
    assert result == 1
    assert output.payload == b""
    assert error == cli.STATIC_ERROR + "\n"


def test_missing_extra_and_non_regular_files_are_rejected(
    approval_dir, monkeypatch, capsys
) -> None:
    (approval_dir / "extra.json").write_bytes(b"{}")
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1
    (approval_dir / "extra.json").unlink()
    target = approval_dir / cli.ARTIFACT_NAMES[1]
    target.unlink()
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1

    shutil.rmtree(approval_dir)
    _approval_directory(approval_dir)
    target = approval_dir / cli.ARTIFACT_NAMES[1]
    target.unlink()
    target.mkdir()
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1


def test_checksum_mismatch_is_rejected(approval_dir, monkeypatch, capsys) -> None:
    path = approval_dir / cli.ARTIFACT_NAMES[2]
    path.write_bytes(path.read_bytes() + b" ")
    result, output, _error = _run(monkeypatch, capsys, _args(approval_dir))
    assert result == 1
    assert output.payload == b""


def test_approval_files_are_opened_once_and_total_size_is_bounded(
    approval_dir, monkeypatch, capsys
) -> None:
    opens = {name: 0 for name in cli.DIRECTORY_NAMES}
    original_open = cli.os.open

    def counted(path, flags):
        candidate = Path(path)
        if candidate.parent == approval_dir and candidate.name in opens:
            opens[candidate.name] += 1
        return original_open(path, flags)

    monkeypatch.setattr(cli.os, "open", counted)
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 0
    assert opens == {name: 1 for name in cli.DIRECTORY_NAMES}

    downstream = {"parse": 0, "pack": 0, "release": 0}

    def mark(name):
        def called(*args, **kwargs):
            del args, kwargs
            downstream[name] += 1
            raise AssertionError("downstream boundary must not run")

        return called

    monkeypatch.setattr(cli, "MAX_APPROVAL_DIRECTORY_BYTES", 1)
    monkeypatch.setattr(cli, "_parse_chain", mark("parse"))
    monkeypatch.setattr(cli, "_replay_rule_pack", mark("pack"))
    monkeypatch.setattr(cli, "build_publication_release_v1", mark("release"))
    result, output, _error = _run(monkeypatch, capsys, _args(approval_dir))
    assert result == 1
    assert output.payload == b""
    assert downstream == {"parse": 0, "pack": 0, "release": 0}


def test_descriptor_is_closed_when_read_fails(approval_dir, monkeypatch) -> None:
    path = approval_dir / cli.ARTIFACT_NAMES[0]
    metadata = cli._validate_ancestors(path, directory=False)
    original_close = cli.os.close
    closed: list[int] = []

    def close(descriptor):
        closed.append(descriptor)
        return original_close(descriptor)

    def fail_read(descriptor, amount):
        del descriptor, amount
        raise OSError("SENSITIVE read marker")

    monkeypatch.setattr(cli.os, "close", close)
    monkeypatch.setattr(cli.os, "read", fail_read)
    with pytest.raises(cli._InputError):
        cli._read_file_once(path, metadata, cli.MAX_JSON_BYTES)
    assert len(closed) == 1


def test_hard_links_and_unicode_ambiguous_names_are_rejected(
    approval_dir, tmp_path, monkeypatch, capsys
) -> None:
    candidate = approval_dir / cli.ARTIFACT_NAMES[1]
    external = tmp_path / "candidate-hardlink-source"
    candidate.replace(external)
    try:
        os.link(external, candidate)
    except OSError:
        pass
    else:
        assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1

    shutil.rmtree(approval_dir)
    _approval_directory(approval_dir)
    source = approval_dir / cli.ARTIFACT_NAMES[1]
    source.rename(approval_dir / "０1-publication-candidate.json")
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1


def test_checksum_manifest_accepts_only_explicit_lf_or_crlf_records(
    approval_dir, monkeypatch, capsys
) -> None:
    manifest = approval_dir / "SHA256SUMS.txt"
    manifest.write_bytes(manifest.read_bytes().replace(b"\n", b"\r\n"))
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 0


@pytest.mark.parametrize(
    "transform",
    (
        lambda value: value.upper(),
        lambda value: value.replace(b"  ", b" *", 1),
        lambda value: b" " + value,
        lambda value: value.replace(b"\n", b" \n", 1),
        lambda value: value.replace(cli.ARTIFACT_NAMES[0].encode(), b"C:\\absolute.json", 1),
        lambda value: value.replace(cli.ARTIFACT_NAMES[0].encode(), b"../traversal.json", 1),
        lambda value: value.replace(cli.ARTIFACT_NAMES[0].encode(), b"dir\\file.json", 1),
        lambda value: value + b"\n",
        lambda value: value.rstrip(b"\n"),
        lambda value: value.replace(b"\n", b"\r", 1),
        lambda value: value + value.splitlines(keepends=True)[0],
    ),
)
def test_checksum_manifest_rejects_non_contract_forms(
    approval_dir, monkeypatch, capsys, transform
) -> None:
    manifest = approval_dir / "SHA256SUMS.txt"
    manifest.write_bytes(transform(manifest.read_bytes()))
    result, output, _error = _run(monkeypatch, capsys, _args(approval_dir))
    assert result == 1
    assert output.payload == b""


@pytest.mark.parametrize(
    "payload",
    (
        b"\xef\xbb\xbf{}",
        b'{"x":NaN}',
        b'{"x":Infinity}',
        b'{"x":-Infinity}',
        b'{"x":1e999}',
        b"{}{}",
    ),
)
def test_bom_non_finite_and_trailing_json_are_rejected(
    approval_dir, monkeypatch, capsys, payload
) -> None:
    (approval_dir / cli.ARTIFACT_NAMES[1]).write_bytes(payload)
    _write_manifest(approval_dir)
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1


def test_duplicate_key_and_cross_version_are_rejected(approval_dir, monkeypatch, capsys) -> None:
    path = approval_dir / cli.ARTIFACT_NAMES[1]
    payload = path.read_bytes().rstrip()
    payload = payload[:-1] + b',"schema_version":"afos.publication-candidate/v0"}'
    path.write_bytes(payload)
    _write_manifest(approval_dir)
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1

    shutil.rmtree(approval_dir)
    _approval_directory(approval_dir)
    _replace_json(
        approval_dir,
        cli.ARTIFACT_NAMES[10],
        lambda value: value.update(schema_version="afos.approval-governance-outcome/v0"),
    )
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1


def test_blocked_missing_and_multiple_approval_records_are_rejected(
    approval_dir, monkeypatch, capsys
) -> None:
    _replace_json(
        approval_dir,
        cli.ARTIFACT_NAMES[10],
        lambda value: value.update(approval_record=None),
    )
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1


def test_valid_blocked_approval_outcome_stops_before_release(
    approval_dir, monkeypatch, capsys
) -> None:
    code = ApprovalGovernanceBlockingReasonCode.ARTIFACT_BINDING_MISMATCH
    blocked = ApprovalGovernanceOutcome(
        status=ApprovalGovernanceOutcomeStatus.BLOCKED,
        approval_record=None,
        blocking_findings=(
            ApprovalGovernanceBlockingFinding(
                reason_code=code,
                message=BLOCKING_MESSAGES[code],
            ),
        ),
    )
    (approval_dir / cli.ARTIFACT_NAMES[10]).write_bytes(_canonical(blocked))
    _write_manifest(approval_dir)
    result, output, error = _run(monkeypatch, capsys, _args(approval_dir))
    assert result == 2
    assert output.payload == b""
    assert error == cli.STATIC_NOT_RELEASED + "\n"

    shutil.rmtree(approval_dir)
    _approval_directory(approval_dir)
    _replace_json(
        approval_dir,
        cli.ARTIFACT_NAMES[10],
        lambda value: value.update(approval_records=[value["approval_record"]]),
    )
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1


def test_provisional_approval_is_not_released(approval_dir, monkeypatch, capsys) -> None:
    chain = _approval_directory(approval_dir.parent / "second")
    generic_evidence = valid_automated_review_evidence(
        chain["candidate"],
        chain["report"],
        chain["policy"],
        chain["evaluation"],
        generated_at="2026-08-03T13:20:00Z",
    )
    provisional = evaluate_approval_governance(
        chain["candidate"],
        chain["report"],
        chain["policy"],
        chain["evaluation"],
        (),
        (generic_evidence,),
        governance_profile=GovernanceProfile.AUTOMATED_PROVISIONAL,
        assurance_level=AssuranceLevel.PROVISIONAL,
        approval_record_id="IT.PIE.VDPMI2026.0.2.1.PROVISIONAL.TEST",
        recorded_at="2026-08-03T13:30:00Z",
        recorded_by="TEST.SYSTEM",
    )
    (approval_dir / cli.ARTIFACT_NAMES[10]).write_bytes(_canonical(provisional))
    _write_manifest(approval_dir)
    result, output, error = _run(monkeypatch, capsys, _args(approval_dir))
    assert result == 2
    assert output.payload == b""
    assert error == cli.STATIC_NOT_RELEASED + "\n"


def test_substituted_attestation_and_evidence_are_rejected_by_full_replay(
    approval_dir, monkeypatch, capsys
) -> None:
    chain = _approval_directory(approval_dir.parent / "replacement-source")
    packet = chain["packet"]
    evidence = build_piemonte_automated_review_evidence(
        packet,
        (),
        evidence_id="IT.PIE.VDPMI2026.0.2.1.REPLACEMENT-EVIDENCE.TEST",
        reviewer_id="YEPA_RESEARCH_LLM_REVIEWER",
        actor_kind=ActorKind.AUTOMATED_SYSTEM,
        system_id="TEST.REPLACEMENT",
        model_id="TEST.REPLACEMENT",
        assessment=ApprovalDecision.APPROVE,
        generated_at="2026-08-03T13:21:00Z",
    )
    human = build_piemonte_human_approval_attestation(
        packet,
        evidence,
        attestation_id="IT.PIE.VDPMI2026.0.2.1.REPLACEMENT-ATTESTATION.TEST",
        actor_id="YEPA_RESEARCH_GIANLUCA_LAMMINO",
        actor_kind=ActorKind.HUMAN,
        role=GovernanceRole.ACCOUNTABLE_PUBLISHER,
        decision=ApprovalDecision.APPROVE,
        attested_at="2026-08-03T13:26:00Z",
        decision_record_id="IT.PIE.VDPMI2026.0.2.1.REPLACEMENT-DECISION.TEST",
    )
    replacement = evaluate_piemonte_publication_approval(
        chain["candidate"],
        chain["report"],
        chain["policy"],
        chain["evaluation"],
        chain["readiness"],
        packet,
        evidence,
        human,
        approval_record_id="IT.PIE.VDPMI2026.0.2.1.APPROVAL-RECORD.TEST",
        recorded_at="2026-08-03T13:30:00Z",
        recorded_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
    )
    (approval_dir / cli.ARTIFACT_NAMES[10]).write_bytes(_canonical(replacement))
    _write_manifest(approval_dir)
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1


def test_cross_chain_and_rendering_divergence_are_rejected(
    approval_dir, monkeypatch, capsys
) -> None:
    second = approval_dir.parent / "other"
    original = UPSTREAM_METADATA["candidate_id"]
    try:
        UPSTREAM_METADATA["candidate_id"] = "IT.PIE.VDPMI2026.0.2.1.OTHER-CANDIDATE.TEST"
        _approval_directory(second)
    finally:
        UPSTREAM_METADATA["candidate_id"] = original
    source = second / cli.ARTIFACT_NAMES[7]
    (approval_dir / cli.ARTIFACT_NAMES[7]).write_bytes(source.read_bytes())
    _write_manifest(approval_dir)
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1

    shutil.rmtree(approval_dir)
    _approval_directory(approval_dir)
    (approval_dir / cli.ARTIFACT_NAMES[8]).write_bytes(b"not the rendering\n")
    _write_manifest(approval_dir)
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1


def test_crlf_rendering_is_the_only_allowed_normalization(
    approval_dir, monkeypatch, capsys
) -> None:
    path = approval_dir / cli.ARTIFACT_NAMES[8]
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    _write_manifest(approval_dir)
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 0


def test_symlink_and_identity_changes_are_rejected(approval_dir, monkeypatch, capsys) -> None:
    link = approval_dir / cli.ARTIFACT_NAMES[1]
    target = approval_dir / "candidate-target"
    link.replace(target)
    try:
        os.symlink(target, link)
    except OSError:
        pytest.skip("symlinks are unavailable on this Windows host")
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1


def test_directory_race_and_file_identity_mismatch_are_rejected(
    approval_dir, monkeypatch, capsys
) -> None:
    original = cli._identity
    calls = 0

    def unstable(metadata):
        nonlocal calls
        calls += 1
        value = original(metadata)
        return value if calls < 3 else (value[0], value[1] + 1)

    monkeypatch.setattr(cli, "_identity", unstable)
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 1


def test_rule_pack_divergence_is_rejected(approval_dir, tmp_path, monkeypatch, capsys) -> None:
    changed = tmp_path / "pack"
    shutil.copytree(PACK_ROOT, changed)
    readme = changed / "README.md"
    readme.write_bytes(readme.read_bytes() + b"changed\n")
    assert _run(monkeypatch, capsys, _args(approval_dir, changed))[0] == 1


def test_failures_do_not_leak_and_do_not_write(approval_dir, monkeypatch, capsys) -> None:
    before = {p.name: p.read_bytes() for p in approval_dir.iterdir() if p.is_file()}

    def fail(_root):
        raise RuntimeError("SENSITIVE customer marker")

    monkeypatch.setattr(cli, "_read_approval_directory", fail)
    result, output, error = _run(monkeypatch, capsys, _args(approval_dir))
    after = {p.name: p.read_bytes() for p in approval_dir.iterdir() if p.is_file()}
    assert result == 1
    assert output.payload == b""
    assert error == cli.STATIC_ERROR + "\n"
    assert "SENSITIVE" not in error
    assert after == before


def test_subclass_and_hostile_arguments_are_rejected(monkeypatch, capsys) -> None:
    class StringSubclass(str):
        pass

    class HostileTuple(tuple):
        def __iter__(self):
            raise RuntimeError("SENSITIVE iterator")

    for args in ((StringSubclass("x"),), HostileTuple()):
        result, output, error = _run(monkeypatch, capsys, args)
        assert result == 1
        assert output.payload == b""
        assert "SENSITIVE" not in error


def test_stdout_limit_exact_plus_one_and_transport_failures(
    approval_dir, monkeypatch, capsys
) -> None:
    class FakeOutcome:
        def model_dump(self, **kwargs):
            del kwargs
            return {}

    outcome = FakeOutcome()
    original_dumps = json.dumps
    monkeypatch.setattr(cli, "MAX_STDOUT_BYTES", 4)
    monkeypatch.setattr(json, "dumps", lambda *args, **kwargs: "abc")
    assert cli._canonical_json(outcome) == b"abc\n"  # type: ignore[arg-type]
    monkeypatch.setattr(json, "dumps", lambda *args, **kwargs: "abcd")
    with pytest.raises(cli._InputError):
        cli._canonical_json(outcome)  # type: ignore[arg-type]

    monkeypatch.setattr(json, "dumps", original_dumps)
    monkeypatch.setattr(cli, "MAX_STDOUT_BYTES", 1024 * 1024)
    for mode in ("partial", "raise"):
        buffer = _RecordingBuffer(mode)
        monkeypatch.setattr(sys, "stdout", _CapturedStdout(buffer))
        assert cli.main(_args(approval_dir)) == 1
        assert capsys.readouterr().err == cli.STATIC_ERROR + "\n"


def test_rule_pack_and_approval_inputs_remain_byte_for_byte_unchanged(
    approval_dir, monkeypatch, capsys
) -> None:
    approval_before = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in approval_dir.iterdir()
        if p.is_file()
    }
    pack_before = {
        p.relative_to(PACK_ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in PACK_ROOT.rglob("*")
        if p.is_file()
    }
    assert _run(monkeypatch, capsys, _args(approval_dir))[0] == 0
    approval_after = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in approval_dir.iterdir()
        if p.is_file()
    }
    pack_after = {
        p.relative_to(PACK_ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in PACK_ROOT.rglob("*")
        if p.is_file()
    }
    assert approval_after == approval_before
    assert pack_after == pack_before
    assert tuple(sorted(pack_before)) == tuple(sorted(pack_before, key=lambda value: value))


def test_approval_fixture_bytes_match_fresh_builder_and_isolate_mutations(
    tmp_path, _approval_files
) -> None:
    fresh = tmp_path / "fresh"
    _approval_directory(fresh)
    assert _snapshot_files(fresh) == _approval_files

    first_parent, second_parent = tmp_path / "first", tmp_path / "second"
    first_parent.mkdir()
    second_parent.mkdir()
    first = approval_dir.__wrapped__(first_parent, _approval_files)
    name, payload = _approval_files[0]
    (first / name).write_bytes(b"hostile")
    (first / "SHA256SUMS.txt").unlink()
    second = approval_dir.__wrapped__(second_parent, _approval_files)

    assert first != second
    assert not (first / name).samefile(second / name)
    assert (first / name).read_bytes() == b"hostile"
    assert (second / name).read_bytes() == payload
    assert _snapshot_files(second) == _approval_files == _snapshot_files(fresh)
