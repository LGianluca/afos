from __future__ import annotations

import argparse
import json
import sys

from app.rule_packs.iperammortamento_governed_registry_runtime import (
    IperammortamentoRegistryActivationInputV1,
    IperammortamentoRegistryRuntimeError,
    IperammortamentoRegistryRuntimeReasonCode,
    activate_iperammortamento_governed_registry,
)
from app.rule_packs.release_registry_governance import parse_registry_v2_utc_timestamp
from app.rule_packs.release_registry_loader_v2 import (
    MAX_SERIALIZED_REGISTRY_BYTES_V2,
    GovernedRegistryV2LoaderError,
    load_governed_registry_v2_json,
)

MAX_TOKEN_CHARS = 1024
MAX_ARGV_ITEMS = 24
MAX_STDIN_BYTES = MAX_SERIALIZED_REGISTRY_BYTES_V2
MAX_STDOUT_BYTES = 1024 * 1024
STATIC_ERROR = "iperammortamento registry activation input error"
STATIC_BLOCKED = "iperammortamento registry activation blocked"
FLAGS = (
    "--expected-source-registry-sha256",
    "--expected-release-sha256",
    "--expected-executable-catalog-sha256",
    "--expected-executable-rule-pack-sha256",
    "--registry-entry-id",
    "--result-registry-id",
    "--activation-record-id",
    "--activation-decision-record-id",
    "--activated-by",
    "--activated-at",
    "--active-from",
    "--active-to",
)
ALLOWED_FLAGS = frozenset(FLAGS)
INPUT_CODES = frozenset(
    {
        IperammortamentoRegistryRuntimeReasonCode.INPUT_WRAPPER_INCOHERENT,
        IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_REQUEST_METADATA_INVALID,
        IperammortamentoRegistryRuntimeReasonCode.PRESENTED_ANCHOR_INVALID,
        IperammortamentoRegistryRuntimeReasonCode.RELEASE_FINGERPRINT_MISMATCH,
        IperammortamentoRegistryRuntimeReasonCode.EXECUTABLE_CATALOG_FINGERPRINT_MISMATCH,
        IperammortamentoRegistryRuntimeReasonCode.EXECUTABLE_PACK_FINGERPRINT_MISMATCH,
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
        prog="python -m app.rule_packs.iperammortamento_registry_activation_cli",
        add_help=False,
        allow_abbrev=False,
    )
    for flag in FLAGS:
        parser.add_argument(flag, required=True)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(_bounded_argv(argv))
        payload = _read_bounded_stdin()
        registry = load_governed_registry_v2_json(payload)
        wrapper = IperammortamentoRegistryActivationInputV1(registry=registry)
        active_to = None if args.active_to == "NONE" else args.active_to
        if active_to is not None:
            parse_registry_v2_utc_timestamp(active_to)
        outcome = activate_iperammortamento_governed_registry(
            wrapper,
            expected_source_registry_sha256=args.expected_source_registry_sha256,
            expected_release_sha256=args.expected_release_sha256,
            expected_executable_catalog_sha256=args.expected_executable_catalog_sha256,
            expected_executable_rule_pack_sha256=args.expected_executable_rule_pack_sha256,
            registry_entry_id=args.registry_entry_id,
            result_registry_id=args.result_registry_id,
            activation_record_id=args.activation_record_id,
            activation_decision_record_id=args.activation_decision_record_id,
            activated_by=args.activated_by,
            activated_at=args.activated_at,
            active_from=args.active_from,
            active_to=active_to,
        )
        output = _canonical_json(outcome.model_dump(mode="json", warnings="error"))
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except GovernedRegistryV2LoaderError:
        _write_error(STATIC_ERROR)
        return 1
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
