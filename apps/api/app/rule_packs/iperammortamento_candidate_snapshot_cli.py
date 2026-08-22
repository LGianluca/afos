from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from app.models.rule_packs import DraftRulePackValidation
from app.models.test import validate_utc_timestamp
from app.rule_packs import (
    load_declared_candidate_documents,
    validate_draft_rule_pack,
)
from app.rule_packs.iperammortamento_candidate_snapshot import (
    build_iperammortamento_candidate_snapshot,
)

MAX_ARGV_ITEMS = 10
MAX_TOKEN_CHARS = 1024
MAX_STDOUT_BYTES = 4 * 1024 * 1024
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
STATIC_ERROR = "iperammortamento candidate snapshot input error"


class _CliInputError(ValueError):
    pass


class _StaticArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise _CliInputError("invalid command line")


def _parser() -> argparse.ArgumentParser:
    parser = _StaticArgumentParser(
        prog="python -m app.rule_packs.iperammortamento_candidate_snapshot_cli",
        add_help=False,
    )
    parser.add_argument("--pack-root", required=True)
    parser.add_argument("--candidate-id", required=True)
    parser.add_argument("--created-at", required=True)
    parser.add_argument("--created-by", required=True)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(_bounded_argv(argv))
        pack_root = _validate_arguments(args)
        supplied_draft: object = validate_draft_rule_pack(pack_root)
        first_draft = _round_trip_draft(supplied_draft)
        documents = load_declared_candidate_documents(pack_root, first_draft)
        second_draft = _round_trip_draft(validate_draft_rule_pack(pack_root))
        if second_draft != first_draft:
            raise _CliInputError("rule pack snapshot changed during observation")
        outcome = build_iperammortamento_candidate_snapshot(
            second_draft,
            documents,
            candidate_id=args.candidate_id,
            created_at=args.created_at,
            created_by=args.created_by,
        )
        output = _canonical_json(outcome.model_dump(mode="json", warnings="error"))
    except Exception:
        _write_error()
        return 1
    try:
        _write_stdout(output)
    except Exception:
        _write_error()
        return 1
    return 0


def _bounded_argv(argv: tuple[str, ...] | None) -> tuple[str, ...]:
    supplied: object = sys.argv[1:] if argv is None else argv
    expected_type = list if argv is None else tuple
    if type(supplied) is not expected_type or len(supplied) > MAX_ARGV_ITEMS:
        raise _CliInputError("argument vector is invalid")
    if any(type(item) is not str or len(item) > MAX_TOKEN_CHARS for item in supplied):
        raise _CliInputError("argument token is invalid")
    return tuple(supplied)


def _validate_arguments(args: argparse.Namespace) -> Path:
    root_value = args.pack_root
    if (
        type(root_value) is not str
        or not 1 <= len(root_value) <= MAX_TOKEN_CHARS
        or any(ord(character) < 32 or ord(character) == 127 for character in root_value)
    ):
        raise _CliInputError("rule pack root is invalid")
    if (
        type(args.candidate_id) is not str
        or IDENTIFIER_RE.fullmatch(args.candidate_id) is None
        or type(args.created_by) is not str
        or IDENTIFIER_RE.fullmatch(args.created_by) is None
    ):
        raise _CliInputError("metadata is invalid")
    try:
        validate_utc_timestamp(args.created_at)
    except (TypeError, ValueError):
        raise _CliInputError("timestamp is invalid") from None
    root = Path(root_value)
    if not os.path.lexists(root) or not root.is_dir():
        raise _CliInputError("rule pack root is unavailable")
    return root


def _round_trip_draft(value: object) -> DraftRulePackValidation:
    if type(value) is not DraftRulePackValidation:
        raise _CliInputError("draft type is invalid")
    rebuilt = DraftRulePackValidation.model_validate_json(
        value.model_dump_json(warnings="error")
    )
    if rebuilt != value:
        raise _CliInputError("draft is not normalized")
    return rebuilt


def _canonical_json(value: dict[str, object]) -> bytes:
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
        raise _CliInputError("serialized outcome exceeds the byte limit")
    return encoded


def _write_stdout(payload: bytes) -> None:
    stream = sys.stdout.buffer
    written = stream.write(payload)
    if written != len(payload):
        raise OSError("stdout short write")
    stream.flush()


def _write_error() -> None:
    try:
        sys.stderr.write(STATIC_ERROR + "\n")
    except Exception:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
