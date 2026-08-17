from __future__ import annotations

import argparse
import codecs
import json
import sys

from app.rule_packs.iperammortamento_publication_readiness import (
    IperammortamentoPublicationReadinessError,
    build_iperammortamento_publication_readiness,
)
from app.rule_packs.iperammortamento_runner import IperammortamentoRunnerEnvelope

MAX_ARGV_ITEMS = 18
MAX_TOKEN_CHARS = 1024
MAX_STDIN_BYTES = 4 * 1024 * 1024
MAX_STDOUT_BYTES = 16 * 1024 * 1024
STATIC_ERROR = "iperammortamento publication readiness input error"
STATIC_BLOCKED = "iperammortamento publication readiness blocked"


class _CliInputError(ValueError):
    pass


class _StaticArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise _CliInputError("invalid command line")


def _parser() -> argparse.ArgumentParser:
    parser = _StaticArgumentParser(
        prog="python -m app.rule_packs.iperammortamento_publication_readiness_cli",
        add_help=False,
    )
    parser.add_argument("--expected-candidate-id", required=True)
    parser.add_argument("--expected-candidate-sha256", required=True)
    parser.add_argument("--expected-run-id", required=True)
    parser.add_argument("--expected-test-report-sha256", required=True)
    parser.add_argument("--expected-executed-at", required=True)
    parser.add_argument("--expected-executed-by", required=True)
    parser.add_argument("--evaluation-id", required=True)
    parser.add_argument("--evaluated-at", required=True)
    parser.add_argument("--evaluated-by", required=True)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(_bounded_argv(argv))
        envelope = _read_runner_envelope()
        outcome = build_iperammortamento_publication_readiness(
            envelope,
            expected_candidate_id=args.expected_candidate_id,
            expected_candidate_sha256=args.expected_candidate_sha256,
            expected_run_id=args.expected_run_id,
            expected_test_report_sha256=args.expected_test_report_sha256,
            expected_executed_at=args.expected_executed_at,
            expected_executed_by=args.expected_executed_by,
            evaluation_id=args.evaluation_id,
            evaluated_at=args.evaluated_at,
            evaluated_by=args.evaluated_by,
        )
        output = _canonical_json(outcome.model_dump(mode="json", warnings="error"))
    except IperammortamentoPublicationReadinessError:
        _write_error(STATIC_BLOCKED)
        return 2
    except Exception:
        _write_error(STATIC_ERROR)
        return 1
    try:
        _write_stdout(output)
    except Exception:
        _write_error(STATIC_ERROR)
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


def _read_runner_envelope() -> IperammortamentoRunnerEnvelope:
    payload = _read_bounded_stdin()
    if not payload or payload.startswith(codecs.BOM_UTF8):
        raise _CliInputError("stdin encoding is invalid")
    raw = json.loads(
        payload.decode("utf-8", errors="strict"),
        object_pairs_hook=_unique_object,
        parse_constant=_reject_non_finite,
        parse_float=_reject_float,
    )
    if type(raw) is not dict or set(raw) != {"candidate", "test_report"}:
        raise _CliInputError("stdin shape is invalid")
    encoded = json.dumps(raw, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return IperammortamentoRunnerEnvelope.model_validate_json(encoded)


def _read_bounded_stdin() -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        remaining = MAX_STDIN_BYTES + 1 - total
        chunk = sys.stdin.buffer.read(min(64 * 1024, remaining))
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


def _reject_non_finite(value: str) -> object:
    del value
    raise _CliInputError("non-finite JSON number")


def _reject_float(value: str) -> object:
    del value
    raise _CliInputError("JSON floats are forbidden")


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


def _write_error(message: str) -> None:
    try:
        sys.stderr.write(message + "\n")
    except Exception:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
