from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import sys
from collections.abc import Iterable
from pathlib import Path

import pytest

import afos_api.rule_packs.piemonte_publication_artifacts_cli as artifacts_cli
import afos_api.rule_packs.piemonte_publication_readiness as readiness_workflow
from afos_api.rule_packs.candidate_models import (
    CandidatePreparationOutcome,
    PublicationCandidate,
)
from afos_api.rule_packs.piemonte_publication_approval_cli import main as approval_main
from afos_api.rule_packs.piemonte_publication_approval_hashes import (
    final_review_packet_sha256,
)
from afos_api.rule_packs.piemonte_publication_approval_models import FinalReviewPacketV0
from afos_api.rule_packs.publication_policy_models import (
    PublicationPolicyEvaluation,
    PublicationPolicyV0,
)
from afos_api.rule_packs.publication_readiness_models import (
    PublicationReadinessBundleV0,
)
from afos_api.rule_packs.runner_models import TestRunReport
from afos_api.rule_packs.validator import validate_draft_rule_pack

PACK_ROOT = (
    Path(__file__).resolve().parents[3]
    / "rule-packs"
    / "it"
    / "piemonte"
    / "voucher-digitalizzazione-pmi-2026"
)
TEST_METADATA = {
    "candidate_id": "TEST.PIEMONTE.EXPORT.CANDIDATE.001",
    "candidate_created_at": "2026-08-03T08:00:00Z",
    "candidate_created_by": "TEST.OPERATOR",
    "run_id": "TEST.PIEMONTE.EXPORT.RUN.001",
    "executed_at": "2026-08-03T08:05:00Z",
    "executed_by": "TEST.OPERATOR",
    "evaluation_id": "TEST.PIEMONTE.EXPORT.EVALUATION.001",
    "evaluated_at": "2026-08-03T08:10:00Z",
    "evaluated_by": "TEST.OPERATOR",
}
POLICY_SHA256 = "f63147e23df41367e18068d7ef5a948521b0be2f82e849ce510f404300680602"
ENVELOPE_SHA256 = "2be3ccdccea084991ec185dbd94a631419ad216ee7434b3b264d60147be53f25"


class _BinaryStdin:
    def __init__(self, payload: bytes) -> None:
        self.buffer = io.BytesIO(payload)


class _HostileOutcome:
    @property
    def status(self):
        raise RuntimeError("SENSITIVE hostile property")


class _StringSubclass(str):
    pass


class _HostileIterable:
    def __iter__(self):
        raise RuntimeError("SENSITIVE iterator")


class _RecordingBuffer:
    def __init__(self, *, mode: str = "complete") -> None:
        self.mode = mode
        self.calls = 0
        self.payload = b""
        self.flushed = False

    def write(self, payload: bytes) -> int:
        self.calls += 1
        if self.mode == "broken":
            raise BrokenPipeError("SENSITIVE broken pipe")
        if self.mode == "partial":
            accepted = len(payload) // 2
            self.payload += payload[:accepted]
            return accepted
        self.payload += payload
        return len(payload)

    def flush(self) -> None:
        self.flushed = True


class _BinaryStdout:
    def __init__(self, buffer: _RecordingBuffer) -> None:
        self.buffer = buffer

    def write(self, value: str) -> int:
        raise AssertionError("text stdout and its code page must not be used")


def cli_args(root: Path = PACK_ROOT, **changes: str) -> tuple[str, ...]:
    metadata = {**TEST_METADATA, **changes}
    return (
        "--pack-root",
        str(root),
        "--candidate-id",
        metadata["candidate_id"],
        "--candidate-created-at",
        metadata["candidate_created_at"],
        "--candidate-created-by",
        metadata["candidate_created_by"],
        "--run-id",
        metadata["run_id"],
        "--executed-at",
        metadata["executed_at"],
        "--executed-by",
        metadata["executed_by"],
        "--evaluation-id",
        metadata["evaluation_id"],
        "--evaluated-at",
        metadata["evaluated_at"],
        "--evaluated-by",
        metadata["evaluated_by"],
    )


def _tree_digest(root: Path, files: Iterable[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(files, key=lambda item: item.relative_to(root).as_posix()):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _run_success(capsys: pytest.CaptureFixture[str]) -> tuple[bytes, dict[str, object]]:
    assert artifacts_cli.main(cli_args()) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    payload = captured.out.encode("utf-8")
    return payload, json.loads(payload)


def test_real_piemonte_export_is_canonical_bounded_and_golden(capsys) -> None:
    payload, envelope = _run_success(capsys)
    assert set(envelope) == {
        "readiness",
        "candidate",
        "test_report",
        "policy",
        "policy_evaluation",
    }
    assert len(payload) <= artifacts_cli.MAX_STDOUT_BYTES
    assert not payload.startswith(b"\xef\xbb\xbf")
    assert hashlib.sha256(payload).hexdigest() == ENVELOPE_SHA256
    assert (
        payload
        == (
            json.dumps(
                envelope,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
            + "\n"
        ).encode()
    )

    readiness = PublicationReadinessBundleV0.model_validate_json(json.dumps(envelope["readiness"]))
    candidate = artifacts_cli.PublicationCandidate.model_validate_json(
        json.dumps(envelope["candidate"])
    )
    report = TestRunReport.model_validate_json(json.dumps(envelope["test_report"]))
    policy = PublicationPolicyV0.model_validate_json(json.dumps(envelope["policy"]))
    evaluation = PublicationPolicyEvaluation.model_validate_json(
        json.dumps(envelope["policy_evaluation"])
    )
    assert policy.policy_sha256 == POLICY_SHA256
    assert readiness.policy_sha256 == POLICY_SHA256
    assert readiness.candidate_sha256 == candidate.candidate_sha256
    assert readiness.test_report_sha256 == report.test_report_sha256
    assert readiness.policy_evaluation_sha256 == evaluation.policy_evaluation_sha256
    assert candidate.candidate_id == report.candidate_id == evaluation.candidate_id
    assert report.run_id == evaluation.test_run_id
    assert evaluation.policy == policy
    assert len(candidate.rules) == len(report.candidate_rules) == 12
    assert len(candidate.test_suites) == len(report.candidate_suites) == 12
    assert (report.total_case_count, report.passed_case_count, report.failed_case_count) == (
        49,
        49,
        0,
    )
    assert readiness.official_blocked_case_count == 0
    assert readiness.findings == ()
    assert (
        readiness.manifest_source_sha256,
        readiness.draft_pack_semantic_sha256,
        readiness.readiness_bundle_sha256,
    ) == (
        "dcc0cef3f41df2dc953fb26f0583d760a366883f2abcb48fb3f5342e4b542ece",
        "f117e0680e3dfef43e2440141970cdec43eee9c785c78ba7cf45b912ee43e050",
        "8ea43080c06ae2683de3939dec6d3968f69e4e3884efbec1bb382c4401e7dbfa",
    )


def test_same_inputs_produce_identical_bytes(capsys) -> None:
    first, _ = _run_success(capsys)
    second, _ = _run_success(capsys)
    assert second == first


def test_envelope_is_accepted_directly_by_packet_command(monkeypatch, capsys) -> None:
    payload, _ = _run_success(capsys)
    monkeypatch.setattr("sys.stdin", _BinaryStdin(payload))
    result = approval_main(
        (
            "packet",
            "--packet-id",
            "TEST.PIEMONTE.EXPORT.PACKET.001",
            "--prepared-at",
            "2026-08-03T08:15:00Z",
            "--prepared-by",
            "TEST.OPERATOR",
        )
    )
    captured = capsys.readouterr()
    assert result == 0
    assert captured.err == ""
    packet = FinalReviewPacketV0.model_validate_json(captured.out)
    assert packet.packet_id == "TEST.PIEMONTE.EXPORT.PACKET.001"
    assert packet.findings == ()
    assert packet.completed_case_count == packet.passed_case_count == 49
    assert packet.failed_case_count == packet.blocked_case_count == 0
    assert packet.direct_coverage_basis_points == 10_000
    assert packet.execution_coverage_basis_points == 10_000
    assert final_review_packet_sha256(packet) == packet.packet_sha256
    assert len(payload) <= artifacts_cli.MAX_STDOUT_BYTES


@pytest.mark.parametrize(
    "changes",
    (
        {"candidate_created_at": "2026-08-03T08:05:01Z"},
        {"executed_at": "2026-08-03T08:10:01Z"},
        {"evaluated_at": "2026-08-03T08:10:00+00:00"},
    ),
)
def test_invalid_or_non_causal_timestamps_fail_before_boundaries(
    monkeypatch, capsys, changes
) -> None:
    called = 0

    def forbidden(*args, **kwargs):
        nonlocal called
        called += 1
        raise AssertionError("boundary must not run")

    monkeypatch.setattr(artifacts_cli, "validate_draft_rule_pack", forbidden)
    assert artifacts_cli.main(cli_args(**changes)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_ERROR + "\n"
    assert called == 0


def test_equal_timestamps_are_deliberately_supported(capsys) -> None:
    equal = "2026-08-03T08:00:00Z"
    assert (
        artifacts_cli.main(
            cli_args(
                candidate_created_at=equal,
                executed_at=equal,
                evaluated_at=equal,
            )
        )
        == 0
    )
    captured = capsys.readouterr()
    envelope = json.loads(captured.out)
    assert envelope["candidate"]["created_at"] == equal
    assert envelope["test_report"]["executed_at"] == equal
    assert envelope["policy_evaluation"]["evaluated_at"] == equal


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("candidate_id", ""),
        ("candidate_id", "X" * 101),
        ("candidate_id", "TEST.ID\nINJECTED"),
        ("candidate_created_by", "TEST.OPERATOR\rINJECTED"),
        ("run_id", " TEST.RUN"),
        ("executed_by", "TEST.OPERATOR\x00INJECTED"),
        ("evaluation_id", "TEST/EVALUATION"),
        ("evaluated_by", "TEST.OPERATOR\tINJECTED"),
        ("candidate_created_at", ""),
        ("executed_at", "2026-08-03T08:05:00"),
        ("evaluated_at", "2" * 101),
    ),
)
def test_hostile_metadata_is_rejected_before_path_access(monkeypatch, capsys, field, value) -> None:
    called = 0

    def forbidden(*args, **kwargs):
        nonlocal called
        called += 1
        raise AssertionError("path boundary must not run")

    monkeypatch.setattr(artifacts_cli.os.path, "lexists", forbidden)
    assert artifacts_cli.main(cli_args(**{field: value})) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_ERROR + "\n"
    assert called == 0


def test_argument_vector_rejects_lists_string_subclasses_and_hostile_iterators(
    monkeypatch, capsys
) -> None:
    called = 0

    def forbidden(*args, **kwargs):
        nonlocal called
        called += 1
        raise AssertionError("parser must not run")

    monkeypatch.setattr(artifacts_cli, "_parser", forbidden)
    invalid_vectors = (
        list(cli_args()),
        (_StringSubclass("--pack-root"), *cli_args()[1:]),
        _HostileIterable(),
    )
    for value in invalid_vectors:
        assert artifacts_cli.main(value) == 1  # type: ignore[arg-type]
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err == artifacts_cli.STATIC_ERROR + "\n"
    assert called == 0


def test_path_subclass_is_rejected_without_stringification() -> None:
    concrete_path = type(Path())

    class HostilePath(concrete_path):
        def __str__(self):
            raise RuntimeError("SENSITIVE path stringification")

    args = argparse.Namespace(
        pack_root=HostilePath(PACK_ROOT),
        **TEST_METADATA,
    )
    with pytest.raises(artifacts_cli._CliInputError):
        artifacts_cli._validate_arguments(args)


def test_missing_path_is_sanitized(monkeypatch, tmp_path, capsys) -> None:
    missing = tmp_path / "missing-pack"
    monkeypatch.setattr("sys.stdin", _BinaryStdin(b"\xef\xbb\xbf{SENSITIVE}"))
    assert artifacts_cli.main(cli_args(missing)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_ERROR + "\n"


def test_file_path_is_not_accepted_as_rule_pack_root(tmp_path, capsys) -> None:
    root_file = tmp_path / "pack.yaml"
    root_file.write_text("not a directory", encoding="utf-8")
    assert artifacts_cli.main(cli_args(root_file)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_ERROR + "\n"


def test_link_or_reparse_root_is_rejected_when_supported(tmp_path, capsys) -> None:
    link = tmp_path / "pack-link"
    try:
        os.symlink(PACK_ROOT, link, target_is_directory=True)
    except (NotImplementedError, OSError):
        pytest.skip("directory links are not available to this test process")
    assert artifacts_cli.main(cli_args(link)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_ERROR + "\n"


def test_missing_explicit_metadata_is_rejected_before_loading(monkeypatch, capsys) -> None:
    called = 0

    def forbidden(*args, **kwargs):
        nonlocal called
        called += 1
        raise AssertionError("loader must not run")

    monkeypatch.setattr(artifacts_cli, "validate_draft_rule_pack", forbidden)
    assert artifacts_cli.main(("--pack-root", str(PACK_ROOT))) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_ERROR + "\n"
    assert called == 0


def test_help_cannot_bypass_the_single_json_or_zero_stdout_contract(capsys) -> None:
    assert artifacts_cli.main(("--help",)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_ERROR + "\n"


def test_incoherent_rule_pack_is_rejected_without_partial_output(tmp_path, capsys) -> None:
    root = tmp_path / "incoherent-pack"
    shutil.copytree(PACK_ROOT, root)
    manifest = root / "manifest.yaml"
    manifest.write_bytes(manifest.read_bytes() + b"\nunexpected: true\n")
    assert artifacts_cli.main(cli_args(root)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_ERROR + "\n"


@pytest.mark.parametrize("invalid", [[], _HostileIterable()])
def test_document_catalog_type_is_checked_before_iteration(monkeypatch, capsys, invalid) -> None:
    monkeypatch.setattr(
        artifacts_cli,
        "load_declared_candidate_documents",
        lambda *args, **kwargs: invalid,
    )
    assert artifacts_cli.main(cli_args()) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_ERROR + "\n"
    assert "SENSITIVE" not in captured.err


def test_model_construct_with_list_is_not_normalized_silently(monkeypatch, capsys) -> None:
    real_candidate = readiness_workflow.prepare_candidate

    def constructed_candidate(*args, **kwargs):
        outcome = real_candidate(*args, **kwargs)
        assert outcome.candidate is not None
        values = outcome.candidate.__dict__.copy()
        values["rules"] = list(outcome.candidate.rules)
        candidate = PublicationCandidate.model_construct(**values)
        return CandidatePreparationOutcome.model_construct(
            report=outcome.report,
            candidate=candidate,
        )

    monkeypatch.setattr(
        readiness_workflow,
        "prepare_candidate",
        constructed_candidate,
    )
    assert artifacts_cli.main(cli_args()) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_BLOCKED + "\n"


def test_model_construct_draft_with_list_fails_before_document_loading(monkeypatch, capsys) -> None:
    valid = validate_draft_rule_pack(PACK_ROOT)
    constructed = type(valid).model_construct(
        report=valid.report,
        manifest=valid.manifest,
        compiled_rules=list(valid.compiled_rules),
    )
    called = 0

    def forbidden(*args, **kwargs):
        nonlocal called
        called += 1
        raise AssertionError("document loader must not run")

    monkeypatch.setattr(
        artifacts_cli,
        "validate_draft_rule_pack",
        lambda *args, **kwargs: constructed,
    )
    monkeypatch.setattr(artifacts_cli, "load_declared_candidate_documents", forbidden)
    assert artifacts_cli.main(cli_args()) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_ERROR + "\n"
    assert called == 0


@pytest.mark.parametrize("invalid", [object(), _HostileOutcome()])
def test_wrong_or_hostile_candidate_outcome_blocks_downstream(monkeypatch, capsys, invalid) -> None:
    calls = {"candidate": 0, "runner": 0, "evaluation": 0}

    def invalid_candidate(*args, **kwargs):
        calls["candidate"] += 1
        return invalid

    def forbidden_runner(*args, **kwargs):
        calls["runner"] += 1
        raise AssertionError("runner must not run")

    def forbidden_evaluation(*args, **kwargs):
        calls["evaluation"] += 1
        raise AssertionError("evaluation must not run")

    monkeypatch.setattr(readiness_workflow, "prepare_candidate", invalid_candidate)
    monkeypatch.setattr(readiness_workflow, "run_candidate_tests", forbidden_runner)
    monkeypatch.setattr(
        readiness_workflow,
        "evaluate_publication_policy",
        forbidden_evaluation,
    )
    assert artifacts_cli.main(cli_args()) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_BLOCKED + "\n"
    assert "SENSITIVE" not in captured.err
    assert calls == {"candidate": 1, "runner": 0, "evaluation": 0}


def test_subclass_outcome_is_rejected(monkeypatch, capsys) -> None:
    real_candidate = readiness_workflow.prepare_candidate

    class CandidateOutcomeSubclass(CandidatePreparationOutcome):
        pass

    def subclass_candidate(*args, **kwargs):
        outcome = real_candidate(*args, **kwargs)
        return CandidateOutcomeSubclass.model_validate(outcome.model_dump())

    monkeypatch.setattr(readiness_workflow, "prepare_candidate", subclass_candidate)
    assert artifacts_cli.main(cli_args()) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_BLOCKED + "\n"


def test_wrappers_are_restored_after_intermediate_failure(monkeypatch, capsys) -> None:
    real_candidate = readiness_workflow.prepare_candidate

    def failing_candidate(*args, **kwargs):
        raise RuntimeError("SENSITIVE intermediate failure")

    monkeypatch.setattr(readiness_workflow, "prepare_candidate", failing_candidate)
    assert artifacts_cli.main(cli_args()) == 2
    first = capsys.readouterr()
    assert first.out == ""
    assert first.err == artifacts_cli.STATIC_BLOCKED + "\n"
    assert readiness_workflow.prepare_candidate is failing_candidate

    monkeypatch.setattr(readiness_workflow, "prepare_candidate", real_candidate)
    _run_success(capsys)
    assert readiness_workflow.prepare_candidate is real_candidate


def test_run_metadata_substitution_is_rejected_even_when_downstream_is_coherent(
    monkeypatch, capsys
) -> None:
    real_runner = readiness_workflow.run_candidate_tests

    def substituted_run(candidate, **kwargs):
        return real_runner(
            candidate,
            run_id="TEST.PIEMONTE.OTHER.RUN.001",
            executed_at=kwargs["executed_at"],
            executed_by=kwargs["executed_by"],
        )

    monkeypatch.setattr(readiness_workflow, "run_candidate_tests", substituted_run)
    assert artifacts_cli.main(cli_args()) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_BLOCKED + "\n"


def test_sensitive_exception_is_never_leaked(monkeypatch, capsys) -> None:
    def sensitive_failure(*args, **kwargs):
        raise RuntimeError("SENSITIVE_TOKEN customer path")

    monkeypatch.setattr(artifacts_cli, "validate_draft_rule_pack", sensitive_failure)
    assert artifacts_cli.main(cli_args()) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_ERROR + "\n"
    assert "SENSITIVE" not in captured.err


def test_oversized_serialization_has_no_partial_stdout(monkeypatch, capsys) -> None:
    monkeypatch.setattr(artifacts_cli, "MAX_STDOUT_BYTES", 1)
    assert artifacts_cli.main(cli_args()) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == artifacts_cli.STATIC_ERROR + "\n"


def test_stdout_uses_one_explicit_utf8_byte_write(monkeypatch, capsys) -> None:
    buffer = _RecordingBuffer()
    monkeypatch.setattr(sys, "stdout", _BinaryStdout(buffer))
    assert artifacts_cli.main(cli_args()) == 0
    assert buffer.calls == 1
    assert buffer.flushed is True
    assert not buffer.payload.startswith(b"\xef\xbb\xbf")
    assert buffer.payload.endswith(b"\n")
    assert hashlib.sha256(buffer.payload).hexdigest() == ENVELOPE_SHA256
    json.loads(buffer.payload.decode("utf-8", errors="strict"))
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("mode", ["partial", "broken"])
def test_stdout_transport_failure_never_appends_a_diagnostic(monkeypatch, capsys, mode) -> None:
    buffer = _RecordingBuffer(mode=mode)
    monkeypatch.setattr(sys, "stdout", _BinaryStdout(buffer))
    assert artifacts_cli.main(cli_args()) == 1
    assert buffer.calls == 1
    assert capsys.readouterr().err == ""


def test_each_upstream_boundary_is_called_once(monkeypatch, capsys) -> None:
    names = (
        "prepare_candidate",
        "run_candidate_tests",
        "build_piemonte_publication_policy",
        "evaluate_publication_policy",
        "build_piemonte_publication_readiness",
    )
    originals = {name: getattr(readiness_workflow, name) for name in names}
    counts = dict.fromkeys(names, 0)

    for name in names:
        original = originals[name]

        def counted(*args, _name=name, _original=original, **kwargs):
            counts[_name] += 1
            return _original(*args, **kwargs)

        monkeypatch.setattr(readiness_workflow, name, counted)

    _run_success(capsys)
    assert counts == dict.fromkeys(names, 1)


def test_metadata_is_hash_relevant_without_cross_run_reuse(capsys) -> None:
    first_payload, first = _run_success(capsys)
    assert artifacts_cli.main(cli_args(evaluated_at="2026-08-03T08:10:01Z")) == 0
    second_payload = capsys.readouterr().out.encode()
    second = json.loads(second_payload)
    assert second_payload != first_payload
    assert second["candidate"]["candidate_sha256"] == first["candidate"]["candidate_sha256"]
    assert (
        second["test_report"]["test_report_sha256"] == (first["test_report"]["test_report_sha256"])
    )
    assert (
        second["policy_evaluation"]["policy_evaluation_sha256"]
        != (first["policy_evaluation"]["policy_evaluation_sha256"])
    )
    assert (
        second["readiness"]["readiness_bundle_sha256"]
        != (first["readiness"]["readiness_bundle_sha256"])
    )


def test_path_ordering_never_uses_native_path_comparison(monkeypatch, capsys) -> None:
    def forbidden_path_order(_left, _right):
        raise AssertionError("paths must be ordered by normalized POSIX strings")

    monkeypatch.setattr(type(PACK_ROOT), "__lt__", forbidden_path_order)
    _run_success(capsys)


def test_cli_does_not_write_or_change_the_rule_pack(monkeypatch, capsys) -> None:
    files = tuple(path for path in PACK_ROOT.rglob("*") if path.is_file())
    before = _tree_digest(PACK_ROOT, files)

    def forbidden_write(*args, **kwargs):
        raise AssertionError("CLI must not write files")

    monkeypatch.setattr(Path, "write_bytes", forbidden_write)
    monkeypatch.setattr(Path, "write_text", forbidden_write)
    _run_success(capsys)
    after_files = tuple(path for path in PACK_ROOT.rglob("*") if path.is_file())
    assert after_files == files
    assert (
        _tree_digest(PACK_ROOT, after_files)
        == before
        == ("405be35574101e6dcb3fe821efc461c2305f57c953148d047841e564896c3b93")
    )


def test_cli_has_no_implicit_clock_random_environment_or_stdin_parser() -> None:
    source = Path(artifacts_cli.__file__).read_text(encoding="utf-8")
    forbidden = (
        "datetime.now",
        "datetime.utcnow",
        "time.time",
        "uuid",
        "random",
        "secrets",
        "os.environ",
        "sys.stdin",
    )
    assert all(value not in source for value in forbidden)
