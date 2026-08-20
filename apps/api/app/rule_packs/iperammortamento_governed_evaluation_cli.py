from __future__ import annotations

import argparse
import codecs
import json
import sys

from app.rule_packs.iperammortamento_governed_evaluation import (
    IperammortamentoGovernedEvaluationInputV1,
    IperammortamentoGovernedEvaluationReasonCode,
    IperammortamentoGovernedEvaluationStatus,
    evaluate_iperammortamento_governed_snapshot,
)

MAX_TOKEN_CHARS = 1_024
MAX_ARGV_ITEMS = 14
MAX_STDIN_BYTES = 4 * 1_024 * 1_024
MAX_STDOUT_BYTES = 4 * 1_024 * 1_024
MAX_JSON_DEPTH = 32
MAX_JSON_NODES = 100_000
MAX_INTEGER_DIGITS = 100
STATIC_INPUT_ERROR = "iperammortamento governed evaluation input error"
STATIC_BLOCKED_ERROR = "iperammortamento governed evaluation blocked"
FLAGS = (
    "--expected-activation-record-sha256",
    "--expected-activated-registry-sha256",
    "--expected-activated-registry-entry-sha256",
    "--expected-resolution-record-sha256",
    "--expected-release-sha256",
    "--expected-executable-catalog-sha256",
    "--expected-executable-rule-pack-sha256",
)
ALLOWED_FLAGS = frozenset(FLAGS)
INPUT_REASON_CODES = frozenset(
    {
        IperammortamentoGovernedEvaluationReasonCode.INPUT_WRAPPER_INCOHERENT,
        IperammortamentoGovernedEvaluationReasonCode.PRESENTED_ANCHOR_INVALID,
    }
)


class _CliInputError(ValueError):
    pass


class _StaticArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise _CliInputError("invalid command line")


def _parser() -> argparse.ArgumentParser:
    parser = _StaticArgumentParser(
        prog="python -m app.rule_packs.iperammortamento_governed_evaluation_cli",
        add_help=False,
        allow_abbrev=False,
    )
    for flag in FLAGS:
        parser.add_argument(flag, required=True)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(_bounded_argv(argv))
        wrapper = _read_wrapper()
        outcome = evaluate_iperammortamento_governed_snapshot(
            wrapper,
            expected_activation_record_sha256=args.expected_activation_record_sha256,
            expected_activated_registry_sha256=args.expected_activated_registry_sha256,
            expected_activated_registry_entry_sha256=(
                args.expected_activated_registry_entry_sha256
            ),
            expected_resolution_record_sha256=args.expected_resolution_record_sha256,
            expected_release_sha256=args.expected_release_sha256,
            expected_executable_catalog_sha256=args.expected_executable_catalog_sha256,
            expected_executable_rule_pack_sha256=(args.expected_executable_rule_pack_sha256),
        )
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _write_error(STATIC_INPUT_ERROR)
        return 1
    if outcome.status is IperammortamentoGovernedEvaluationStatus.BLOCKED:
        reason = outcome.blocking_reason
        _write_error(STATIC_INPUT_ERROR if reason in INPUT_REASON_CODES else STATIC_BLOCKED_ERROR)
        return 1 if reason in INPUT_REASON_CODES else 2
    try:
        payload = _canonical_json(outcome.model_dump(mode="json", warnings="error"))
        _write_stdout(payload)
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _write_error(STATIC_BLOCKED_ERROR)
        return 2
    return 0


def _bounded_argv(argv: tuple[str, ...] | None) -> tuple[str, ...]:
    supplied: object = sys.argv[1:] if argv is None else argv
    expected_type = list if argv is None else tuple
    if type(supplied) is not expected_type or len(supplied) > MAX_ARGV_ITEMS:
        raise _CliInputError("invalid argument vector")
    if any(type(item) is not str or not item or len(item) > MAX_TOKEN_CHARS for item in supplied):
        raise _CliInputError("invalid argument token")
    bounded = tuple(supplied)
    seen: set[str] = set()
    index = 0
    while index < len(bounded):
        token = bounded[index]
        if "=" in token:
            flag, _, parameter = token.partition("=")
            if not parameter:
                raise _CliInputError("invalid argument shape")
            index += 1
        else:
            flag = token
            if index + 1 >= len(bounded) or bounded[index + 1].startswith("--"):
                raise _CliInputError("invalid argument shape")
            index += 2
        if flag not in ALLOWED_FLAGS or flag in seen:
            raise _CliInputError("invalid argument flag")
        seen.add(flag)
    if seen != ALLOWED_FLAGS:
        raise _CliInputError("incomplete command line")
    return bounded


def _read_wrapper() -> IperammortamentoGovernedEvaluationInputV1:
    payload = _read_bounded_stdin()
    if not payload or payload.startswith(codecs.BOM_UTF8):
        raise _CliInputError("invalid stdin encoding")
    raw = json.loads(
        payload.decode("utf-8", errors="strict"),
        object_pairs_hook=_unique_object,
        parse_constant=_reject_number,
        parse_float=_reject_number,
        parse_int=_bounded_integer,
    )
    _complexity(raw)
    if type(raw) is not dict or set(raw) != {
        "authorized_resolution_outcome",
        "evidence_snapshot",
    }:
        raise _CliInputError("invalid stdin shape")
    canonical = json.dumps(
        raw,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    wrapper = IperammortamentoGovernedEvaluationInputV1.model_validate_json(canonical, strict=True)
    rebuilt = IperammortamentoGovernedEvaluationInputV1.model_validate_json(
        wrapper.model_dump_json(warnings="error"), strict=True
    )
    if type(wrapper) is not IperammortamentoGovernedEvaluationInputV1 or rebuilt != wrapper:
        raise _CliInputError("input wrapper round-trip mismatch")
    return rebuilt


def _read_bounded_stdin() -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        remaining = MAX_STDIN_BYTES + 1 - total
        chunk = sys.stdin.buffer.read(min(64 * 1_024, remaining))
        if type(chunk) is not bytes:
            raise _CliInputError("stdin must be bytes")
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
        if total > MAX_STDIN_BYTES:
            raise _CliInputError("stdin is too large")
    return b"".join(chunks)


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise _CliInputError("duplicate JSON key")
        result[key] = value
    return result


def _reject_number(value: str) -> object:
    del value
    raise _CliInputError("unsupported JSON number")


def _bounded_integer(value: str) -> int:
    digits = value[1:] if value.startswith("-") else value
    if len(digits) > MAX_INTEGER_DIGITS:
        raise _CliInputError("JSON integer is too large")
    return int(value)


def _complexity(value: object) -> None:
    stack: list[tuple[object, int]] = [(value, 1)]
    nodes = 0
    while stack:
        current, depth = stack.pop()
        nodes += 1
        if nodes > MAX_JSON_NODES or depth > MAX_JSON_DEPTH:
            raise _CliInputError("JSON complexity limit exceeded")
        if type(current) is dict:
            stack.extend((item, depth + 1) for item in current.values())
        elif type(current) is list:
            stack.extend((item, depth + 1) for item in current)


def _canonical_json(value: object) -> bytes:
    rendered = (
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        + b"\n"
    )
    if len(rendered) > MAX_STDOUT_BYTES:
        raise _CliInputError("stdout is too large")
    return rendered


def _write_stdout(payload: bytes) -> None:
    written = sys.stdout.buffer.write(payload)
    if written != len(payload):
        raise OSError("short stdout write")
    sys.stdout.buffer.flush()


def _write_error(message: str) -> None:
    try:
        sys.stderr.write(message + "\n")
    except Exception:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
