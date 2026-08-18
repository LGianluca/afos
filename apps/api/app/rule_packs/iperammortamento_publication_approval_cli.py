from __future__ import annotations

import argparse
import codecs
import json
import sys

from app.models.approval import ApprovalDecision
from app.rule_packs.iperammortamento_publication_approval import (
    IperammortamentoPublicationApprovalError,
    IperammortamentoPublicationApprovalInputV1,
    IperammortamentoPublicationApprovalReasonCode,
    evaluate_iperammortamento_publication_approval,
)

MAX_ARGV_ITEMS = 18
MAX_TOKEN_CHARS = 1024
MAX_STDIN_BYTES = 4 * 1024 * 1024
MAX_STDOUT_BYTES = 16 * 1024 * 1024
MAX_JSON_DEPTH = 32
MAX_JSON_NODES = 50_000
MAX_INTEGER_DIGITS = 100
STATIC_ERROR = "iperammortamento publication approval input error"
STATIC_BLOCKED = "iperammortamento publication approval blocked"


class _CliInputError(ValueError):
    pass


class _StaticArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise _CliInputError("invalid command line")


def _parser() -> argparse.ArgumentParser:
    parser = _StaticArgumentParser(
        prog="python -m app.rule_packs.iperammortamento_publication_approval_cli",
        add_help=False,
    )
    parser.add_argument("--presented-packet-sha256", required=True)
    parser.add_argument("--expected-automated-evidence-sha256", required=True)
    parser.add_argument("--expected-human-attestation-sha256", required=True)
    parser.add_argument("--expected-decision", required=True)
    parser.add_argument("--expected-automated-system-id", required=True)
    parser.add_argument("--expected-model-id", required=True)
    parser.add_argument("--approval-record-id", required=True)
    parser.add_argument("--recorded-at", required=True)
    parser.add_argument("--recorded-by", required=True)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(_bounded_argv(argv))
        wrapper = _read_wrapper()
        outcome = evaluate_iperammortamento_publication_approval(
            wrapper,
            presented_packet_sha256=args.presented_packet_sha256,
            expected_automated_evidence_sha256=(
                args.expected_automated_evidence_sha256
            ),
            expected_human_attestation_sha256=(
                args.expected_human_attestation_sha256
            ),
            expected_decision=ApprovalDecision(args.expected_decision),
            expected_automated_system_id=args.expected_automated_system_id,
            expected_model_id=args.expected_model_id,
            approval_record_id=args.approval_record_id,
            recorded_at=args.recorded_at,
            recorded_by=args.recorded_by,
        )
        output = _canonical_json(outcome.model_dump(mode="json", warnings="error"))
    except (KeyboardInterrupt, SystemExit):
        raise
    except IperammortamentoPublicationApprovalError as error:
        if error.code in {
            IperammortamentoPublicationApprovalReasonCode.DECISION_MISMATCH,
            IperammortamentoPublicationApprovalReasonCode.APPROVAL_GOVERNANCE_BLOCKED,
        }:
            _write_error(STATIC_BLOCKED)
            return 2
        _write_error(STATIC_ERROR)
        return 1
    except Exception:
        _write_error(STATIC_ERROR)
        return 1
    try:
        _write_stdout(output)
    except (KeyboardInterrupt, SystemExit):
        raise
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


def _read_wrapper() -> IperammortamentoPublicationApprovalInputV1:
    payload = _read_bounded_stdin()
    if not payload or payload.startswith(codecs.BOM_UTF8):
        raise _CliInputError("stdin encoding is invalid")
    raw = json.loads(
        payload.decode("utf-8", errors="strict"),
        object_pairs_hook=_unique_object,
        parse_constant=_reject_non_finite,
        parse_float=_reject_float,
        parse_int=_bounded_integer,
    )
    _validate_json_complexity(raw)
    if type(raw) is not dict:
        raise _CliInputError("stdin shape is invalid")
    encoded = json.dumps(raw, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return IperammortamentoPublicationApprovalInputV1.model_validate_json(encoded)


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


def _bounded_integer(value: str) -> int:
    digits = value.removeprefix("-")
    if len(digits) > MAX_INTEGER_DIGITS:
        raise _CliInputError("JSON integer is too large")
    return int(value)


def _validate_json_complexity(value: object) -> None:
    nodes = 0
    stack: list[tuple[object, int]] = [(value, 1)]
    while stack:
        current, depth = stack.pop()
        nodes += 1
        if nodes > MAX_JSON_NODES or depth > MAX_JSON_DEPTH:
            raise _CliInputError("JSON complexity limit exceeded")
        if type(current) is dict:
            stack.extend((item, depth + 1) for item in current.values())
        elif type(current) is list:
            stack.extend((item, depth + 1) for item in current)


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
        raise _CliInputError("serialized approval outcome exceeds the byte limit")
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
