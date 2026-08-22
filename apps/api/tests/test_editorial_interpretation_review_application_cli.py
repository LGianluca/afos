from __future__ import annotations

import json
import os
import sys
from io import BytesIO
from pathlib import Path

import pytest
from editorial_interpretation_review_application_builders import application_inputs

import app.api.rule_packs.editorial_interpretation_review_application_cli as cli
from app.models.editorial_interpretation_review import (
    EditorialInterpretationReviewOutcome,
)
from app.models.editorial_interpretation_review_application import (
    EditorialInterpretationReviewApplicationPlanV1,
)


def _files(
    tmp_path: Path,
    outcomes: tuple[EditorialInterpretationReviewOutcome, ...] | None = None,
) -> tuple[Path, Path, Path]:
    root = tmp_path / "pack"
    _draft, _documents, packet, record_set = application_inputs(
        root, 3, outcomes=outcomes
    )
    packet_path = tmp_path / "packet.json"
    record_set_path = tmp_path / "record-set.json"
    packet_path.write_bytes(packet.model_dump_json().encode("utf-8"))
    record_set_path.write_bytes(record_set.model_dump_json().encode("utf-8"))
    return root, packet_path, record_set_path


def _args(root: Path, packet: Path, record_set: Path) -> tuple[str, ...]:
    return (
        "--pack-root",
        str(root.resolve()),
        "--packet-file",
        str(packet.resolve()),
        "--record-set-file",
        str(record_set.resolve()),
        "--plan-id",
        "IT.NAT.TEST.REVIEW.APPLICATION-PLAN.CLI",
        "--target-pack-version",
        "0.1.1",
        "--planned-at",
        "2026-08-10T13:00:00Z",
        "--planned-by",
        "AFOS_APPLICATION_PLANNER",
    )


def test_cli_emits_one_canonical_plan_and_writes_no_files(
    tmp_path: Path, capsys
) -> None:
    root, packet, record_set = _files(tmp_path)
    before = {
        path.relative_to(tmp_path): path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file()
    }
    assert cli.main(_args(root, packet, record_set)) == 0
    captured = capsys.readouterr()
    plan = EditorialInterpretationReviewApplicationPlanV1.model_validate_json(
        captured.out
    )
    assert captured.err == ""
    assert captured.out == json.dumps(
        plan.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ) + "\n"
    assert len(captured.out.encode("utf-8")) <= cli.MAX_STDOUT_BYTES
    after = {
        path.relative_to(tmp_path): path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file()
    }
    assert after == before


def test_cli_returns_two_for_valid_non_approved_record_set(
    tmp_path: Path, capsys
) -> None:
    outcomes = (
        EditorialInterpretationReviewOutcome.APPROVED,
        EditorialInterpretationReviewOutcome.CHANGES_REQUESTED,
        EditorialInterpretationReviewOutcome.REJECTED,
    )
    root, packet, record_set = _files(tmp_path, outcomes)
    assert cli.main(_args(root, packet, record_set)) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_BLOCKED + "\n"


@pytest.mark.parametrize(
    "content",
    [
        b"\xef\xbb\xbf{}",
        b'{"x":1,"x":2}',
        b'{"number":NaN}',
        b'{"number":Infinity}',
        b"{} {}",
        b"[]",
        b"\xff",
    ],
)
def test_cli_restricted_json_failures_are_static(
    tmp_path: Path, capsys, content: bytes
) -> None:
    root, packet, record_set = _files(tmp_path)
    packet.write_bytes(content)
    assert cli.main(_args(root, packet, record_set)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"


def test_cli_rejects_duplicate_flags_relative_paths_and_hard_links(
    tmp_path: Path, capsys
) -> None:
    root, packet, record_set = _files(tmp_path)
    duplicate = list(_args(root, packet, record_set))
    duplicate[12] = "--plan-id"
    assert cli.main(tuple(duplicate)) == 1
    assert capsys.readouterr().out == ""

    relative = list(_args(root, packet, record_set))
    relative[3] = "packet.json"
    assert cli.main(tuple(relative)) == 1
    assert capsys.readouterr().out == ""

    hard_link = tmp_path / "packet-hard-link.json"
    os.link(packet, hard_link)
    assert cli.main(_args(root, packet, record_set)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"


def test_cli_detects_post_read_identity_change(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    root, packet, record_set = _files(tmp_path)
    original = cli.build_editorial_interpretation_review_application_plan

    def mutate(*args, **kwargs):
        result = original(*args, **kwargs)
        packet.write_bytes(packet.read_bytes() + b" ")
        return result

    monkeypatch.setattr(
        cli, "build_editorial_interpretation_review_application_plan", mutate
    )
    assert cli.main(_args(root, packet, record_set)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"


def test_cli_detects_manifest_change_after_plan(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    root, packet, record_set = _files(tmp_path)
    original = cli.build_editorial_interpretation_review_application_plan

    def mutate(*args, **kwargs):
        result = original(*args, **kwargs)
        manifest = root / "manifest.yaml"
        manifest.write_bytes(manifest.read_bytes() + b" ")
        return result

    monkeypatch.setattr(
        cli, "build_editorial_interpretation_review_application_plan", mutate
    )
    assert cli.main(_args(root, packet, record_set)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"


class _BinaryStdout:
    def __init__(self, buffer: BytesIO) -> None:
        self.buffer = buffer


def test_cli_uses_one_binary_stdout_write(tmp_path: Path, monkeypatch) -> None:
    root, packet, record_set = _files(tmp_path)

    class CountingBuffer(BytesIO):
        writes = 0

        def write(self, value: bytes) -> int:
            self.writes += 1
            return super().write(value)

    output = CountingBuffer()
    monkeypatch.setattr(sys, "stdout", _BinaryStdout(output))
    assert cli.main(_args(root, packet, record_set)) == 0
    assert output.writes == 1
    EditorialInterpretationReviewApplicationPlanV1.model_validate_json(
        output.getvalue()
    )


@pytest.mark.parametrize("mode", ["short", "none", "exception"])
def test_stdout_failure_returns_one_without_diagnostic(
    tmp_path: Path, monkeypatch, capsys, mode: str
) -> None:
    root, packet, record_set = _files(tmp_path)

    class HostileBuffer(BytesIO):
        def write(self, value: bytes):
            if mode == "short":
                return len(value) - 1
            if mode == "none":
                return None
            raise OSError("synthetic failure")

    monkeypatch.setattr(sys, "stdout", _BinaryStdout(HostileBuffer()))
    assert cli.main(_args(root, packet, record_set)) == 1
    assert capsys.readouterr().err == ""


def test_cli_bounds_stdout_and_argv(tmp_path: Path, monkeypatch, capsys) -> None:
    root, packet, record_set = _files(tmp_path)
    monkeypatch.setattr(cli, "MAX_STDOUT_BYTES", 1)
    assert cli.main(_args(root, packet, record_set)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"

    oversized = list(_args(root, packet, record_set))
    oversized[-1] = "A" * (cli.MAX_ARG_CHARS + 1)
    assert cli.main(tuple(oversized)) == 1
    assert capsys.readouterr().out == ""
