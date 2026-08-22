from __future__ import annotations

import json
import sys
from io import BytesIO
from pathlib import Path

import pytest
from editorial_interpretation_review_builders import write_manifest_only_pack

import app.rule_packs.editorial_interpretation_review_packet_cli as cli
from app.models.editorial_interpretation_review import (
    EditorialInterpretationReviewPacketV1,
)


def _args(root: Path) -> tuple[str, ...]:
    return (
        "--pack-root",
        str(root.resolve()),
        "--packet-id",
        "IT.NAT.TEST.REVIEW.PACKET.CLI",
        "--prepared-at",
        "2026-08-10T10:00:00Z",
        "--prepared-by",
        "AFOS_PACKET_PREPARER",
    )


def test_packet_cli_emits_one_canonical_bounded_packet_without_writes(
    tmp_path: Path, capsys
) -> None:
    root = write_manifest_only_pack(tmp_path / "pack", 2)
    before = {
        path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()
    }
    assert cli.main(_args(root)) == 0
    captured = capsys.readouterr()
    packet = EditorialInterpretationReviewPacketV1.model_validate_json(captured.out)
    assert captured.err == ""
    assert len(captured.out.encode("utf-8")) <= cli.MAX_STDOUT_BYTES
    assert (
        captured.out
        == json.dumps(
            packet.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n"
    )
    after = {
        path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()
    }
    assert after == before


def test_packet_cli_rejects_relative_path_with_static_zero_leakage(capsys) -> None:
    args = list(_args(Path("relative")))
    args[1] = "relative"
    assert cli.main(tuple(args)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"


def test_packet_cli_rejects_duplicate_flags_and_noncanonical_path(tmp_path: Path, capsys) -> None:
    root = write_manifest_only_pack(tmp_path / "pack", 1)
    duplicate = list(_args(root))
    duplicate[6] = "--packet-id"
    assert cli.main(tuple(duplicate)) == 1
    assert capsys.readouterr().out == ""

    noncanonical = list(_args(root))
    noncanonical[1] = str(root / ".." / "pack")
    assert cli.main(tuple(noncanonical)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"


def test_packet_cli_enforces_stdout_bound_before_write(tmp_path: Path, monkeypatch, capsys) -> None:
    root = write_manifest_only_pack(tmp_path / "pack", 1)
    monkeypatch.setattr(cli, "MAX_STDOUT_BYTES", 1)
    assert cli.main(_args(root)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"


class _BinaryStdout:
    def __init__(self, buffer: BytesIO) -> None:
        self.buffer = buffer


def test_packet_cli_uses_one_binary_stdout_write(tmp_path: Path, monkeypatch) -> None:
    root = write_manifest_only_pack(tmp_path / "pack", 1)

    class CountingBuffer(BytesIO):
        writes = 0

        def write(self, value: bytes) -> int:
            self.writes += 1
            return super().write(value)

    output = CountingBuffer()
    monkeypatch.setattr(sys, "stdout", _BinaryStdout(output))
    assert cli.main(_args(root)) == 0
    assert output.writes == 1
    EditorialInterpretationReviewPacketV1.model_validate_json(output.getvalue())


@pytest.mark.parametrize("mode", ["short", "none", "exception"])
def test_packet_cli_stdout_transport_failures_return_one_without_diagnostic(
    tmp_path: Path, monkeypatch, capsys, mode: str
) -> None:
    root = write_manifest_only_pack(tmp_path / "pack", 1)

    class HostileBuffer(BytesIO):
        def write(self, value: bytes):
            if mode == "short":
                return max(0, len(value) - 1)
            if mode == "none":
                return None
            raise OSError("synthetic stdout failure")

    monkeypatch.setattr(sys, "stdout", _BinaryStdout(HostileBuffer()))
    assert cli.main(_args(root)) == 1
    assert capsys.readouterr().err == ""


def test_packet_builder_is_called_once_and_hostile_serializer_leaks_nothing(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    root = write_manifest_only_pack(tmp_path / "pack", 1)
    original = cli.build_editorial_interpretation_review_packet
    calls = 0

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(cli, "build_editorial_interpretation_review_packet", counted)
    assert cli.main(_args(root)) == 0
    assert calls == 1
    capsys.readouterr()

    class HostileArtifact:
        def model_dump(self, *args, **kwargs):
            raise RuntimeError("secret-path-and-payload")

    monkeypatch.setattr(
        cli,
        "build_editorial_interpretation_review_packet",
        lambda *args, **kwargs: HostileArtifact(),
    )
    assert cli.main(_args(root)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"


def test_packet_root_identity_race_and_hostile_hash_leak_nothing(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    root = write_manifest_only_pack(tmp_path / "pack", 1)
    original_identity = cli._path_identity(root.resolve())
    calls = 0

    def changed_identity(_path: Path):
        nonlocal calls
        calls += 1
        return original_identity if calls == 1 else (*original_identity[:2], -1, 0)

    monkeypatch.setattr(cli, "_path_identity", changed_identity)
    assert cli.main(_args(root)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"

    import app.rule_packs.editorial_interpretation_review as workflow

    monkeypatch.setattr(cli, "_path_identity", lambda _path: original_identity)
    monkeypatch.setattr(
        workflow,
        "editorial_interpretation_review_packet_record_sha256",
        lambda **_values: (_ for _ in ()).throw(RuntimeError("sensitive hash failure")),
    )
    assert cli.main(_args(root)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.STATIC_ERROR + "\n"
