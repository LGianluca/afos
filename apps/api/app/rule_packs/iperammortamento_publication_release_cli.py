from __future__ import annotations

import argparse
import codecs
import json
import sys

from app.models.release import PublicationReleaseOutcomeStatus
from app.rule_packs.iperammortamento_publication_approval import (
    IperammortamentoPublicationApprovalOutcomeV1,
)
from app.rule_packs.iperammortamento_publication_release import (
    IperammortamentoPublicationReleaseError,
    IperammortamentoPublicationReleaseReasonCode,
    build_iperammortamento_publication_release,
)

MAX_ARGV_ITEMS = 12
MAX_TOKEN_CHARS = 1024
MAX_STDIN_BYTES = 2 * 1024 * 1024
MAX_STDOUT_BYTES = 1 * 1024 * 1024
MAX_JSON_DEPTH = 24
MAX_JSON_NODES = 50_000
MAX_INTEGER_DIGITS = 100
STATIC_ERROR = "iperammortamento publication release input error"
STATIC_BLOCKED = "iperammortamento publication release blocked"
ALLOWED_FLAGS = frozenset(
    {
        "--presented-approval-outcome-sha256",
        "--expected-approval-record-sha256",
        "--release-id",
        "--released-at",
        "--released-by",
        "--decision-record-id",
    }
)
NON_RELEASE_ERROR_CODES = frozenset(
    {
        IperammortamentoPublicationReleaseReasonCode.RELEASE_OUTCOME_INCOHERENT,
        IperammortamentoPublicationReleaseReasonCode.UNAUTHORIZED_RELEASE,
        IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH,
        IperammortamentoPublicationReleaseReasonCode.RELEASE_CATALOG_MISMATCH,
        IperammortamentoPublicationReleaseReasonCode.RELEASE_TRANSITION_MISMATCH,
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
        prog="python -m app.rule_packs.iperammortamento_publication_release_cli",
        add_help=False,
        allow_abbrev=False,
    )
    parser.add_argument("--presented-approval-outcome-sha256", required=True)
    parser.add_argument("--expected-approval-record-sha256", required=True)
    parser.add_argument("--release-id", required=True)
    parser.add_argument("--released-at", required=True)
    parser.add_argument("--released-by", required=True)
    parser.add_argument("--decision-record-id", required=True)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(_bounded_argv(argv))
        approval = _read_approval_outcome()
        outcome = build_iperammortamento_publication_release(
            approval,
            presented_approval_outcome_sha256=(args.presented_approval_outcome_sha256),
            expected_approval_record_sha256=args.expected_approval_record_sha256,
            release_id=args.release_id,
            released_at=args.released_at,
            released_by=args.released_by,
            decision_record_id=args.decision_record_id,
        )
        output = _canonical_json(outcome.model_dump(mode="json", warnings="error"))
    except (KeyboardInterrupt, SystemExit):
        raise
    except IperammortamentoPublicationReleaseError as exc:
        _write_error(STATIC_BLOCKED if exc.code in NON_RELEASE_ERROR_CODES else STATIC_ERROR)
        return 2 if exc.code in NON_RELEASE_ERROR_CODES else 1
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
    if outcome.status is not PublicationReleaseOutcomeStatus.RELEASED:
        _write_error(STATIC_BLOCKED)
        return 2
    return 0


def _bounded_argv(argv: tuple[str, ...] | None) -> tuple[str, ...]:
    supplied: object = sys.argv[1:] if argv is None else argv
    expected_type = list if argv is None else tuple
    if type(supplied) is not expected_type or len(supplied) > MAX_ARGV_ITEMS:
        raise _CliInputError("argument vector is invalid")
    if any(type(item) is not str or not item or len(item) > MAX_TOKEN_CHARS for item in supplied):
        raise _CliInputError("argument token is invalid")
    bounded = tuple(supplied)
    seen: set[str] = set()
    index = 0
    while index < len(bounded):
        token = bounded[index]
        if "=" in token:
            flag, separator, value = token.partition("=")
            if not separator or not value:
                raise _CliInputError("command line shape is invalid")
            index += 1
        else:
            flag = token
            if index + 1 >= len(bounded) or bounded[index + 1].startswith("--"):
                raise _CliInputError("command line shape is invalid")
            index += 2
        if flag not in ALLOWED_FLAGS or flag in seen:
            raise _CliInputError("command line flag is invalid")
        seen.add(flag)
    if seen != ALLOWED_FLAGS:
        raise _CliInputError("command line is incomplete")
    return bounded


def _read_approval_outcome() -> IperammortamentoPublicationApprovalOutcomeV1:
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
    return IperammortamentoPublicationApprovalOutcomeV1.model_validate_json(encoded)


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
    if len(value.removeprefix("-")) > MAX_INTEGER_DIGITS:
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
        raise _CliInputError("serialized release outcome exceeds the byte limit")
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
