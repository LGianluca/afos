from __future__ import annotations

import argparse
import codecs
import json
import math
import os
import re
import stat
import sys
from pathlib import Path

from app.models.editorial_interpretation_review import (
    MAX_INTERPRETATIONS,
    EditorialInterpretationReviewDecisionV1,
    EditorialInterpretationReviewPacketV1,
)
from app.rule_packs.editorial_interpretation_review import (
    EditorialInterpretationReviewNotProducibleError,
    build_editorial_interpretation_review_record_set,
)

MAX_JSON_BYTES = 1024 * 1024
MAX_TOTAL_JSON_BYTES = 1536 * 1024
MAX_JSON_DEPTH = 64
MAX_JSON_NODES = 50_000
MAX_STDOUT_BYTES = 1024 * 1024
MAX_ARGV_ITEMS = 10
MAX_ARG_CHARS = 1024
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
CLI_FLAGS = {
    "--packet",
    "--decisions",
    "--record-set-id",
    "--recorded-at",
    "--recorded-by",
}
STATIC_ERROR = "editorial interpretation review record set input error"
STATIC_BLOCKED = "editorial interpretation review record set not producible"


class _CliInputError(ValueError):
    pass


class _StaticArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise _CliInputError("invalid command line")


def _parser() -> argparse.ArgumentParser:
    parser = _StaticArgumentParser(
        prog="python -m app.rule_packs.editorial_interpretation_review_record_set_cli",
        add_help=False,
    )
    parser.add_argument("--packet", required=True)
    parser.add_argument("--decisions", required=True)
    parser.add_argument("--record-set-id", required=True)
    parser.add_argument("--recorded-at", required=True)
    parser.add_argument("--recorded-by", required=True)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(_bounded_argv(argv))
        if (
            IDENTIFIER_RE.fullmatch(args.record_set_id) is None
            or IDENTIFIER_RE.fullmatch(args.recorded_by) is None
        ):
            raise _CliInputError("metadata is invalid")
        packet_raw, packet_bytes = _read_restricted_json(_absolute_file(args.packet))
        decisions_raw, decision_bytes = _read_restricted_json(
            _absolute_file(args.decisions)
        )
        if packet_bytes + decision_bytes > MAX_TOTAL_JSON_BYTES:
            raise _CliInputError("cumulative JSON input is too large")
        packet = EditorialInterpretationReviewPacketV1.model_validate_json(
            json.dumps(packet_raw, ensure_ascii=False, allow_nan=False)
        )
        if type(decisions_raw) is not dict or set(decisions_raw) != {"decisions"}:
            raise _CliInputError("decision input shape is invalid")
        raw_items = decisions_raw["decisions"]
        if (
            type(raw_items) is not list
            or len(raw_items) > MAX_INTERPRETATIONS
            or any(type(item) is not dict for item in raw_items)
        ):
            raise _CliInputError("decision catalog shape is invalid")
        decisions = tuple(
            EditorialInterpretationReviewDecisionV1.model_validate_json(
                json.dumps(item, ensure_ascii=False, allow_nan=False)
            )
            for item in raw_items
        )
        record_set = build_editorial_interpretation_review_record_set(
            packet,
            decisions,
            record_set_id=args.record_set_id,
            recorded_at=args.recorded_at,
            recorded_by=args.recorded_by,
        )
        output = _canonical_json(record_set.model_dump(mode="json"))
    except EditorialInterpretationReviewNotProducibleError:
        _write_error(STATIC_BLOCKED)
        return 2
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


def _absolute_file(value: object) -> Path:
    if type(value) is not str or not os.path.isabs(value):
        raise _CliInputError("artifact path must be absolute")
    path = Path(value)
    try:
        resolved = path.resolve(strict=True)
        metadata = os.lstat(resolved)
    except OSError as exc:
        raise _CliInputError("artifact path is invalid") from exc
    if (
        value != str(resolved)
        or path.is_symlink()
        or not stat.S_ISREG(metadata.st_mode)
        or metadata.st_nlink != 1
        or _is_reparse(metadata)
    ):
        raise _CliInputError("artifact path is invalid")
    return resolved


def _read_restricted_json(path: Path) -> tuple[object, int]:
    try:
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= MAX_JSON_BYTES:
                raise _CliInputError("artifact size is invalid")
            content = stream.read(MAX_JSON_BYTES + 1)
            after = os.fstat(stream.fileno())
        current = os.lstat(path)
    except (OSError, ValueError) as exc:
        raise _CliInputError("artifact cannot be read") from exc
    if (
        len(content) != before.st_size
        or len(content) > MAX_JSON_BYTES
        or before.st_size != after.st_size
        or before.st_mtime_ns != after.st_mtime_ns
        or (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino)
        or (before.st_dev, before.st_ino) != (current.st_dev, current.st_ino)
        or current.st_size != before.st_size
        or current.st_mtime_ns != before.st_mtime_ns
        or current.st_nlink != 1
        or _is_reparse(current)
        or content.startswith(codecs.BOM_UTF8)
    ):
        raise _CliInputError("artifact changed or encoding is invalid")
    try:
        parsed = json.loads(
            content.decode("utf-8", errors="strict"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_non_finite,
            parse_float=_finite_float,
        )
        _validate_json_tree(parsed)
        return parsed, len(content)
    except Exception as exc:
        raise _CliInputError("artifact JSON is invalid") from exc


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if type(key) is not str or key in result:
            raise _CliInputError("duplicate JSON key")
        result[key] = value
    return result


def _reject_non_finite(value: str) -> object:
    del value
    raise _CliInputError("non-finite number")


def _finite_float(value: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise _CliInputError("non-finite number")
    return result


def _validate_json_tree(value: object) -> None:
    stack: list[tuple[object, int]] = [(value, 1)]
    nodes = 0
    while stack:
        item, depth = stack.pop()
        nodes += 1
        if nodes > MAX_JSON_NODES or depth > MAX_JSON_DEPTH:
            raise _CliInputError("JSON structure exceeds limits")
        if type(item) is dict:
            stack.extend((child, depth + 1) for child in item.values())
        elif type(item) is list:
            stack.extend((child, depth + 1) for child in item)
        elif type(item) not in {str, int, float, bool, type(None)}:
            raise _CliInputError("JSON node type is invalid")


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
