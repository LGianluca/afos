from __future__ import annotations

import argparse
import codecs
import json
import math
import sys
from pathlib import Path

from afos_api.rule_packs.candidate import load_declared_candidate_documents
from afos_api.rule_packs.editorial_review_models import (
    EXPECTED_INTERPRETATION_COUNT,
    EditorialReviewDecisionV0,
    EditorialReviewOutcomeStatus,
    EditorialReviewPacketV0,
)
from afos_api.rule_packs.piemonte_editorial_review import (
    build_piemonte_editorial_review_packet,
    evaluate_piemonte_editorial_review,
)
from afos_api.rule_packs.validator import validate_draft_rule_pack

MAX_STDIN_BYTES = 1024 * 1024
STATIC_ERROR = "piemonte editorial review input error"


class _CliInputError(ValueError):
    pass


class _StaticArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise _CliInputError("invalid command line")


def _parser() -> argparse.ArgumentParser:
    parser = _StaticArgumentParser(
        prog="python -m afos_api.rule_packs.piemonte_editorial_review_cli"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    packet = commands.add_parser("packet")
    packet.add_argument("--pack-root", type=Path, required=True)
    packet.add_argument("--packet-id", required=True)
    packet.add_argument("--prepared-at", required=True)
    packet.add_argument("--prepared-by", required=True)
    record_set = commands.add_parser("record-set")
    record_set.add_argument("--record-set-id", required=True)
    record_set.add_argument("--recorded-at", required=True)
    record_set.add_argument("--recorded-by", required=True)
    return parser


def _read_record_set_input() -> tuple[
    EditorialReviewPacketV0, tuple[EditorialReviewDecisionV0, ...]
]:
    payload = _read_bounded_stdin()
    if payload.startswith(codecs.BOM_UTF8):
        raise _CliInputError("UTF-8 BOM is forbidden")
    text = payload.decode("utf-8", errors="strict")
    raw = json.loads(
        text,
        object_pairs_hook=_unique_object,
        parse_constant=_reject_non_finite,
        parse_float=_finite_float,
    )
    if type(raw) is not dict or set(raw) != {"packet", "decisions"}:
        raise _CliInputError("stdin shape is invalid")
    raw_decisions = raw["decisions"]
    if type(raw_decisions) is not list or len(raw_decisions) != EXPECTED_INTERPRETATION_COUNT:
        raise _CliInputError("decision catalog is invalid")
    packet = EditorialReviewPacketV0.model_validate_json(
        json.dumps(raw["packet"], ensure_ascii=False, allow_nan=False)
    )
    decisions = tuple(
        EditorialReviewDecisionV0.model_validate_json(
            json.dumps(item, ensure_ascii=False, allow_nan=False)
        )
        for item in raw_decisions
    )
    return packet, decisions


def _read_bounded_stdin() -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        remaining = MAX_STDIN_BYTES + 1 - total
        chunk = sys.stdin.buffer.read(min(64 * 1024, remaining))
        if not isinstance(chunk, bytes):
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


def _reject_non_finite(value: str) -> object:
    del value
    raise _CliInputError("non-finite JSON number")


def _finite_float(value: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise _CliInputError("non-finite JSON number")
    return result


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
        if args.command == "packet":
            draft = validate_draft_rule_pack(args.pack_root)
            documents = load_declared_candidate_documents(args.pack_root, draft)
            outcome = build_piemonte_editorial_review_packet(
                draft,
                documents,
                packet_id=args.packet_id,
                prepared_at=args.prepared_at,
                prepared_by=args.prepared_by,
            )
        else:
            packet, decisions = _read_record_set_input()
            outcome = evaluate_piemonte_editorial_review(
                packet,
                decisions,
                record_set_id=args.record_set_id,
                recorded_at=args.recorded_at,
                recorded_by=args.recorded_by,
            )
        serialized = json.dumps(
            outcome.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        completed = outcome.status is EditorialReviewOutcomeStatus.COMPLETED
    except Exception:
        print(STATIC_ERROR, file=sys.stderr)
        return 1
    try:
        print(serialized)
    except Exception:
        print(STATIC_ERROR, file=sys.stderr)
        return 1
    return 0 if completed else 2


if __name__ == "__main__":
    raise SystemExit(main())
