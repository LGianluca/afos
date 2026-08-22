from __future__ import annotations

import json
import os
import sys
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from editorial_interpretation_review_builders import decision_for, packet_for

import app.api.rule_packs.editorial_interpretation_review_record_set_cli as cli
from app.models.editorial_interpretation_review import (
    EditorialInterpretationReviewOutcome,
    EditorialInterpretationReviewRecordSetV1,
)


def _files(tmp_path: Path, count: int = 3) -> tuple[Path, Path]:
    packet = packet_for(tmp_path / "pack", count)
    outcomes = tuple(EditorialInterpretationReviewOutcome)
    decisions = [
        decision_for(packet, index, outcome=outcomes[index % len(outcomes)])
        for index in range(count)
    ]
    packet_path = tmp_path / "packet.json"
    decision_path = tmp_path / "decisions.json"
    packet_path.write_text(packet.model_dump_json(), encoding="utf-8", newline="")
    decision_path.write_text(
        json.dumps(
            {"decisions": [item.model_dump(mode="json") for item in decisions]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
        newline="",
    )
    return packet_path, decision_path


def _args(packet: Path, decisions: Path) -> tuple[str, ...]:
    return (
        "--packet",
        str(packet.resolve()),
        "--decisions",
        str(decisions.resolve()),
        "--record-set-id",
        "IT.NAT.TEST.REVIEW.RECORD-SET.CLI",
        "--recorded-at",
        "2026-08-10T12:00:00Z",
        "--recorded-by",
        "AFOS_RECORD_SET_RECORDER",
    )


def test_record_set_cli_accepts_mixed_outcomes_and_writes_no_files(
    tmp_path: Path, capsys
) -> None:
    packet, decisions = _files(tmp_path)
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir() if path.is_file()}
    assert cli.main(_args(packet, decisions)) == 0
    captured = capsys.readouterr()
    record_set = EditorialInterpretationReviewRecordSetV1.model_validate_json(captured.out)
    assert captured.err == ""
    counts = (
        record_set.approved_count,
        record_set.changes_requested_count,
        record_set.rejected_count,
    )
    assert counts == (
        1,
        1,
        1,
    )
    assert len(captured.out.encode("utf-8")) <= cli.MAX_STDOUT_BYTES
    after = {path.name: path.read_bytes() for path in tmp_path.iterdir() if path.is_file()}
    assert after == before


def test_incomplete_catalog_returns_two_without_partial_artifact(
    tmp_path: Path, capsys
) -> None:
    packet, decisions = _files(tmp_path, 2)
    payload = json.loads(decisions.read_text(encoding="utf-8"))
    payload["decisions"].pop()
    decisions.write_text(json.dumps(payload), encoding="utf-8", newline="")
    assert cli.main(_args(packet, decisions)) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_BLOCKED + "\n"


def test_duplicate_flags_and_noncanonical_paths_are_rejected(
    tmp_path: Path, capsys
) -> None:
    packet, decisions = _files(tmp_path, 1)
    duplicate = list(_args(packet, decisions))
    duplicate[8] = "--packet"
    assert cli.main(tuple(duplicate)) == 1
    assert capsys.readouterr().out == ""

    noncanonical = list(_args(packet, decisions))
    noncanonical[1] = str(packet.parent / ".." / packet.parent.name / packet.name)
    assert cli.main(tuple(noncanonical)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"


@pytest.mark.parametrize(
    "content",
    [
        b"\xef\xbb\xbf{}",
        b'{"decisions":[],"decisions":[]}',
        b'{"decisions":[],"number":NaN}',
        b'{"decisions":[],"number":Infinity}',
        b'{"decisions":[]} {}',
        b"\xff",
    ],
)
def test_hostile_json_is_rejected_with_static_zero_leakage(
    tmp_path: Path, capsys, content: bytes
) -> None:
    packet, decisions = _files(tmp_path, 1)
    decisions.write_bytes(content)
    assert cli.main(_args(packet, decisions)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"


def test_oversized_input_and_output_are_rejected_before_stdout(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    packet, decisions = _files(tmp_path, 1)
    decisions.write_bytes(b" " * (cli.MAX_JSON_BYTES + 1))
    assert cli.main(_args(packet, decisions)) == 1
    assert capsys.readouterr().out == ""

    packet, decisions = _files(tmp_path / "second", 1)
    monkeypatch.setattr(cli, "MAX_STDOUT_BYTES", 1)
    assert cli.main(_args(packet, decisions)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"


@pytest.mark.parametrize("kind", ["depth", "nodes"])
def test_json_depth_and_node_count_are_bounded(
    tmp_path: Path, capsys, kind: str
) -> None:
    packet, decisions = _files(tmp_path, 1)
    if kind == "depth":
        content = b'{"decisions":' + b"[" * 65 + b"0" + b"]" * 65 + b"}"
    else:
        content = json.dumps(
            {"decisions": [0] * (cli.MAX_JSON_NODES + 1)},
            separators=(",", ":"),
        ).encode("utf-8")
    decisions.write_bytes(content)
    assert cli.main(_args(packet, decisions)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"


def test_cumulative_json_input_is_bounded(tmp_path: Path, capsys) -> None:
    packet, decisions = _files(tmp_path, 1)
    target = 800 * 1024
    packet.write_bytes(packet.read_bytes().ljust(target, b" "))
    decisions.write_bytes(decisions.read_bytes().ljust(target, b" "))
    assert cli.main(_args(packet, decisions)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"


def test_hard_link_and_file_identity_race_are_rejected(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    packet, decisions = _files(tmp_path, 1)
    hard_link = tmp_path / "decisions-hard-link.json"
    os.link(decisions, hard_link)
    assert cli.main(_args(packet, hard_link)) == 1
    assert capsys.readouterr().out == ""

    metadata = os.lstat(packet)
    hostile = SimpleNamespace(
        st_dev=metadata.st_dev + 1,
        st_ino=metadata.st_ino,
        st_size=metadata.st_size,
        st_mtime_ns=metadata.st_mtime_ns,
        st_nlink=1,
        st_file_attributes=getattr(metadata, "st_file_attributes", 0),
    )
    monkeypatch.setattr(cli.os, "lstat", lambda _path: hostile)
    with pytest.raises(cli._CliInputError):
        cli._read_restricted_json(packet)


class _BinaryStdout:
    def __init__(self, buffer: BytesIO) -> None:
        self.buffer = buffer


def test_record_set_cli_uses_one_binary_stdout_write(tmp_path: Path, monkeypatch) -> None:
    packet, decisions = _files(tmp_path, 1)

    class CountingBuffer(BytesIO):
        writes = 0

        def write(self, value: bytes) -> int:
            self.writes += 1
            return super().write(value)

    output = CountingBuffer()
    monkeypatch.setattr(sys, "stdout", _BinaryStdout(output))
    assert cli.main(_args(packet, decisions)) == 0
    assert output.writes == 1
    EditorialInterpretationReviewRecordSetV1.model_validate_json(output.getvalue())


@pytest.mark.parametrize("mode", ["short", "none", "exception"])
def test_record_set_stdout_transport_failures_return_one_without_diagnostic(
    tmp_path: Path, monkeypatch, capsys, mode: str
) -> None:
    packet, decisions = _files(tmp_path, 1)

    class HostileBuffer(BytesIO):
        def write(self, value: bytes):
            if mode == "short":
                return max(0, len(value) - 1)
            if mode == "none":
                return None
            raise OSError("synthetic stdout failure")

    monkeypatch.setattr(sys, "stdout", _BinaryStdout(HostileBuffer()))
    assert cli.main(_args(packet, decisions)) == 1
    assert capsys.readouterr().err == ""
