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
    EditorialInterpretationReviewPacketV1,
    EditorialInterpretationReviewRecordSetV1,
)
from app.rule_packs.candidate import load_declared_candidate_documents
from app.rule_packs.editorial_interpretation_review_application import (
    EditorialInterpretationReviewApplicationPlanNotProducibleError,
    build_editorial_interpretation_review_application_plan,
)
from app.rule_packs.validator import validate_draft_rule_pack

MAX_JSON_BYTES = 1024 * 1024
MAX_TOTAL_JSON_BYTES = 1536 * 1024
MAX_JSON_DEPTH = 64
MAX_JSON_NODES = 50_000
MAX_STDOUT_BYTES = 1024 * 1024
MAX_ARGV_ITEMS = 14
MAX_ARG_CHARS = 1024
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
CLI_FLAGS = {
    "--pack-root",
    "--packet-file",
    "--record-set-file",
    "--plan-id",
    "--target-pack-version",
    "--planned-at",
    "--planned-by",
}
STATIC_ERROR = "editorial interpretation review application plan input error"
STATIC_BLOCKED = "editorial interpretation review application plan not producible"


class _CliInputError(ValueError):
    pass


class _StaticArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise _CliInputError("invalid command line")


def _parser() -> argparse.ArgumentParser:
    parser = _StaticArgumentParser(
        prog=(
            "python -m app.rule_packs."
            "editorial_interpretation_review_application_cli"
        ),
        add_help=False,
    )
    parser.add_argument("--pack-root", required=True)
    parser.add_argument("--packet-file", required=True)
    parser.add_argument("--record-set-file", required=True)
    parser.add_argument("--plan-id", required=True)
    parser.add_argument("--target-pack-version", required=True)
    parser.add_argument("--planned-at", required=True)
    parser.add_argument("--planned-by", required=True)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(_bounded_argv(argv))
        if (
            IDENTIFIER_RE.fullmatch(args.plan_id) is None
            or IDENTIFIER_RE.fullmatch(args.planned_by) is None
        ):
            raise _CliInputError("metadata is invalid")
        root = _absolute_directory(args.pack_root)
        manifest_path = _pack_manifest(root)
        packet_path = _absolute_file(args.packet_file)
        record_set_path = _absolute_file(args.record_set_file)
        root_identity = _path_identity(root)
        manifest_identity = _path_identity(manifest_path)
        packet_raw, packet_bytes, packet_identity = _read_restricted_json(packet_path)
        record_set_raw, record_set_bytes, record_set_identity = _read_restricted_json(
            record_set_path
        )
        if packet_bytes + record_set_bytes > MAX_TOTAL_JSON_BYTES:
            raise _CliInputError("cumulative JSON input is too large")
        if type(packet_raw) is not dict or type(record_set_raw) is not dict:
            raise _CliInputError("artifact root must be an object")
        packet = EditorialInterpretationReviewPacketV1.model_validate_json(
            json.dumps(packet_raw, ensure_ascii=False, allow_nan=False)
        )
        record_set = EditorialInterpretationReviewRecordSetV1.model_validate_json(
            json.dumps(record_set_raw, ensure_ascii=False, allow_nan=False)
        )
        draft = validate_draft_rule_pack(root)
        documents = load_declared_candidate_documents(root, draft)
        plan = build_editorial_interpretation_review_application_plan(
            draft,
            documents,
            packet,
            record_set,
            plan_id=args.plan_id,
            target_pack_version=args.target_pack_version,
            planned_at=args.planned_at,
            planned_by=args.planned_by,
        )
        if (
            _path_identity(root) != root_identity
            or _path_identity(manifest_path) != manifest_identity
            or _path_identity(packet_path) != packet_identity
            or _path_identity(record_set_path) != record_set_identity
        ):
            raise _CliInputError("input identity changed")
        output = _canonical_json(plan.model_dump(mode="json"))
    except EditorialInterpretationReviewApplicationPlanNotProducibleError:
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


def _pack_manifest(root: Path) -> Path:
    path = root / "manifest.yaml"
    try:
        resolved = path.resolve(strict=True)
        metadata = os.lstat(path)
    except OSError as exc:
        raise _CliInputError("pack manifest is invalid") from exc
    if (
        resolved != path
        or path.is_symlink()
        or not stat.S_ISREG(metadata.st_mode)
        or _is_reparse(metadata)
    ):
        raise _CliInputError("pack manifest is invalid")
    return path


def _read_restricted_json(path: Path) -> tuple[object, int, tuple[int, ...]]:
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
        or _identity(before) != _identity(after)
        or _identity(before) != _identity(current)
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
        return parsed, len(content), _identity(current)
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


def _path_identity(path: Path) -> tuple[int, ...]:
    return _identity(os.lstat(path))


def _identity(metadata: os.stat_result) -> tuple[int, ...]:
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_size,
        metadata.st_mtime_ns,
        metadata.st_nlink,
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
