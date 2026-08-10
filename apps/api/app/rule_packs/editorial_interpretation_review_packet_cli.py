from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from pathlib import Path

from app.rule_packs.candidate import load_declared_candidate_documents
from app.rule_packs.editorial_interpretation_review import (
    build_editorial_interpretation_review_packet,
)
from app.rule_packs.validator import validate_draft_rule_pack

MAX_STDOUT_BYTES = 1024 * 1024
MAX_ARGV_ITEMS = 8
MAX_ARG_CHARS = 1024
CLI_FLAGS = {"--pack-root", "--packet-id", "--prepared-at", "--prepared-by"}
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
STATIC_ERROR = "editorial interpretation review packet input error"


class _CliInputError(ValueError):
    pass


class _StaticArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise _CliInputError("invalid command line")


def _parser() -> argparse.ArgumentParser:
    parser = _StaticArgumentParser(
        prog="python -m app.rule_packs.editorial_interpretation_review_packet_cli",
        add_help=False,
    )
    parser.add_argument("--pack-root", required=True)
    parser.add_argument("--packet-id", required=True)
    parser.add_argument("--prepared-at", required=True)
    parser.add_argument("--prepared-by", required=True)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(_bounded_argv(argv))
        root = _absolute_directory(args.pack_root)
        root_identity = _path_identity(root)
        if (
            IDENTIFIER_RE.fullmatch(args.packet_id) is None
            or IDENTIFIER_RE.fullmatch(args.prepared_by) is None
        ):
            raise _CliInputError("metadata is invalid")
        draft = validate_draft_rule_pack(root)
        documents = load_declared_candidate_documents(root, draft)
        packet = build_editorial_interpretation_review_packet(
            draft,
            documents,
            packet_id=args.packet_id,
            prepared_at=args.prepared_at,
            prepared_by=args.prepared_by,
        )
        if _path_identity(root) != root_identity:
            raise _CliInputError("pack root changed during packet construction")
        output = _canonical_json(packet.model_dump(mode="json"))
    except Exception:
        _write_error(STATIC_ERROR)
        return 1
    try:
        _write_stdout(output)
    except Exception:
        return 1
    return 0


def _bounded_argv(argv: tuple[str, ...] | None) -> tuple[str, ...]:
    supplied: object = sys.argv[1:] if argv is None else argv
    expected_type = list if argv is None else tuple
    if type(supplied) is not expected_type or len(supplied) != MAX_ARGV_ITEMS:
        raise _CliInputError("argument vector is invalid")
    if any(
        type(item) is not str
        or not item
        or len(item) > MAX_ARG_CHARS
        or any(ord(character) < 32 or ord(character) == 127 for character in item)
        for item in supplied
    ):
        raise _CliInputError("argument token is invalid")
    flags = tuple(supplied[index] for index in range(0, len(supplied), 2))
    if len(set(flags)) != len(CLI_FLAGS) or set(flags) != CLI_FLAGS:
        raise _CliInputError("argument flags are invalid")
    return tuple(supplied)


def _absolute_directory(value: object) -> Path:
    if type(value) is not str or not os.path.isabs(value):
        raise _CliInputError("pack root must be absolute")
    path = Path(value)
    try:
        resolved = path.resolve(strict=True)
        metadata = os.lstat(resolved)
    except OSError as exc:
        raise _CliInputError("pack root is invalid") from exc
    if (
        value != str(resolved)
        or path.is_symlink()
        or not stat.S_ISDIR(metadata.st_mode)
        or _is_reparse(metadata)
    ):
        raise _CliInputError("pack root is invalid")
    return resolved


def _path_identity(path: Path) -> tuple[int, int, int, int]:
    metadata = os.lstat(path)
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_mtime_ns,
        getattr(metadata, "st_file_attributes", 0),
    )


def _is_reparse(metadata: os.stat_result) -> bool:
    flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(getattr(metadata, "st_file_attributes", 0) & flag)


def _canonical_json(value: object) -> bytes:
    encoded = (
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8", errors="strict")
    if len(encoded) > MAX_STDOUT_BYTES:
        raise _CliInputError("stdout limit exceeded")
    return encoded


def _write_stdout(payload: bytes) -> None:
    stream = getattr(sys.stdout, "buffer", None)
    if stream is None or stream.write(payload) != len(payload):
        raise _CliInputError("stdout write failed")
    stream.flush()


def _write_error(message: str) -> None:
    try:
        sys.stderr.write(message + "\n")
    except Exception:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
