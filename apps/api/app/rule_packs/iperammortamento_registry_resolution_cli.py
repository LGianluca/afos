from __future__ import annotations

import argparse
import codecs
import json
import sys

from app.rule_packs.iperammortamento_governed_registry_runtime import (
    IperammortamentoRegistryResolutionInputV1,
    IperammortamentoRegistryRuntimeError,
    IperammortamentoRegistryRuntimeReasonCode,
    resolve_iperammortamento_governed_registry,
)
from app.rule_packs.release_registry_activation_v2 import RulePackReleaseActivationOutcomeV1

MAX_TOKEN_CHARS = 1024
MAX_ARGV_ITEMS = 16
MAX_STDIN_BYTES = 4 * 1024 * 1024
MAX_STDOUT_BYTES = 1024 * 1024
MAX_JSON_DEPTH = 32
MAX_JSON_NODES = 100_000
MAX_INTEGER_DIGITS = 100
STATIC_ERROR = "iperammortamento registry resolution input error"
STATIC_BLOCKED = "iperammortamento registry resolution blocked"
FLAGS = (
    "--expected-activated-registry-sha256",
    "--expected-activation-record-sha256",
    "--expected-release-sha256",
    "--expected-executable-catalog-sha256",
    "--expected-executable-rule-pack-sha256",
    "--measure-id",
    "--measure-version",
    "--as-of",
)
ALLOWED_FLAGS = frozenset(FLAGS)
INPUT_CODES = frozenset(
    {
        IperammortamentoRegistryRuntimeReasonCode.INPUT_WRAPPER_INCOHERENT,
        IperammortamentoRegistryRuntimeReasonCode.RESOLUTION_REQUEST_METADATA_INVALID,
        IperammortamentoRegistryRuntimeReasonCode.PRESENTED_ANCHOR_INVALID,
        IperammortamentoRegistryRuntimeReasonCode.RELEASE_FINGERPRINT_MISMATCH,
        IperammortamentoRegistryRuntimeReasonCode.EXECUTABLE_CATALOG_FINGERPRINT_MISMATCH,
        IperammortamentoRegistryRuntimeReasonCode.EXECUTABLE_PACK_FINGERPRINT_MISMATCH,
        IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_RECORD_FINGERPRINT_MISMATCH,
        IperammortamentoRegistryRuntimeReasonCode.ACTIVATED_REGISTRY_FINGERPRINT_MISMATCH,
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
        prog="python -m app.rule_packs.iperammortamento_registry_resolution_cli",
        add_help=False,
        allow_abbrev=False,
    )
    for flag in FLAGS:
        parser.add_argument(flag, required=True)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(_bounded_argv(argv))
        activation = _read_activation_outcome()
        wrapper = IperammortamentoRegistryResolutionInputV1(activation_outcome=activation)
        outcome = resolve_iperammortamento_governed_registry(
            wrapper,
            expected_activated_registry_sha256=args.expected_activated_registry_sha256,
            expected_activation_record_sha256=args.expected_activation_record_sha256,
            expected_release_sha256=args.expected_release_sha256,
            expected_executable_catalog_sha256=args.expected_executable_catalog_sha256,
            expected_executable_rule_pack_sha256=args.expected_executable_rule_pack_sha256,
            measure_id=args.measure_id,
            measure_version=args.measure_version,
            as_of=args.as_of,
        )
        output = _canonical_json(outcome.model_dump(mode="json", warnings="error"))
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except IperammortamentoRegistryRuntimeError as error:
        _write_error(STATIC_ERROR if error.code in INPUT_CODES else STATIC_BLOCKED)
        return 1 if error.code in INPUT_CODES else 2
    except Exception:
        _write_error(STATIC_ERROR)
        return 1
    try:
        _write_stdout(output)
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _write_error(STATIC_ERROR)
        return 1
    return 0


def _bounded_argv(argv: tuple[str, ...] | None) -> tuple[str, ...]:
    supplied: object = sys.argv[1:] if argv is None else argv
    expected = list if argv is None else tuple
    if type(supplied) is not expected or len(supplied) > MAX_ARGV_ITEMS:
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


def _read_activation_outcome() -> RulePackReleaseActivationOutcomeV1:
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
    if type(raw) is not dict:
        raise _CliInputError("invalid stdin shape")
    canonical = json.dumps(raw, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    outcome = RulePackReleaseActivationOutcomeV1.model_validate_json(canonical, strict=True)
    if type(outcome) is not RulePackReleaseActivationOutcomeV1:
        raise _CliInputError("invalid activation outcome")
    rebuilt = RulePackReleaseActivationOutcomeV1.model_validate_json(
        outcome.model_dump_json(warnings="error"), strict=True
    )
    if rebuilt != outcome:
        raise _CliInputError("activation outcome round-trip mismatch")
    return rebuilt


def _read_bounded_stdin() -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = sys.stdin.buffer.read(min(64 * 1024, MAX_STDIN_BYTES + 1 - total))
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
        if type(key) is not str or key in result:
            raise _CliInputError("duplicate JSON key")
        result[key] = value
    return result


def _reject_number(_value: str) -> object:
    raise _CliInputError("forbidden JSON number")


def _bounded_integer(value: str) -> int:
    if len(value.removeprefix("-")) > MAX_INTEGER_DIGITS:
        raise _CliInputError("JSON integer limit exceeded")
    return int(value)


def _complexity(value: object) -> None:
    nodes = 0
    stack = [(value, 1)]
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
    encoded = (
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")
    if len(encoded) > MAX_STDOUT_BYTES:
        raise _CliInputError("stdout limit exceeded")
    return encoded


def _write_stdout(payload: bytes) -> None:
    written = sys.stdout.buffer.write(payload)
    if written != len(payload):
        raise OSError("stdout short write")
    sys.stdout.buffer.flush()


def _write_error(message: str) -> None:
    try:
        sys.stderr.write(message + "\n")
    except Exception:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
