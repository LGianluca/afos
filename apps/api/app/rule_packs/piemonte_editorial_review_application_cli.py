from __future__ import annotations

import argparse
import codecs
import hashlib
import json
import math
import os
import sys
import tempfile
from pathlib import Path

from afos_api.rule_packs.candidate import load_declared_candidate_documents
from afos_api.rule_packs.editorial_review_application_models import (
    EditorialReviewApplicationPlanV0,
    EditorialReviewApplicationStatus,
    EditorialReviewRecordSetInputV0,
)
from afos_api.rule_packs.editorial_review_models import (
    EditorialReviewPacketOutcome,
    EditorialReviewRecordSetOutcome,
)
from afos_api.rule_packs.piemonte_editorial_review_application import (
    build_piemonte_editorial_review_application_plan,
)
from afos_api.rule_packs.validator import validate_draft_rule_pack

MAX_ARTIFACT_BYTES = 4 * 1024 * 1024
STATIC_ERROR = "piemonte editorial review application input error"


class _CliInputError(ValueError):
    pass


class _StaticArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise _CliInputError("invalid command line")


def _parser() -> argparse.ArgumentParser:
    parser = _StaticArgumentParser(
        prog="python -m afos_api.rule_packs.piemonte_editorial_review_application_cli"
    )
    parser.add_argument("--pack-root", type=Path, required=True)
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--record-set", type=Path, required=True)
    parser.add_argument("--record-set-input", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    return parser


def _read_json_artifact(path: Path, model_type):
    try:
        size = path.stat().st_size
        if size <= 0 or size > MAX_ARTIFACT_BYTES or not path.is_file():
            raise _CliInputError("artifact size is invalid")
        content = path.read_bytes()
    except (OSError, ValueError) as exc:
        raise _CliInputError("artifact cannot be read") from exc
    if len(content) != size or content.startswith(codecs.BOM_UTF8):
        raise _CliInputError("artifact encoding is invalid")
    try:
        text = content.decode("utf-8", errors="strict")
        raw = json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_non_finite,
            parse_float=_finite_float,
        )
        trusted = model_type.model_validate_json(
            json.dumps(raw, ensure_ascii=False, allow_nan=False)
        )
        trusted = model_type.model_validate_json(
            trusted.model_dump_json(warnings="error")
        )
    except Exception as exc:
        raise _CliInputError("artifact JSON is invalid") from exc
    return content, trusted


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


def _finite_float(value: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise _CliInputError("non-finite JSON number")
    return result


def _apply_plan_with_rollback(
    pack_root: Path, plan: EditorialReviewApplicationPlanV0
) -> None:
    root = pack_root.resolve(strict=True)
    staged: list[tuple[Path, Path, Path]] = []
    replaced: list[tuple[Path, Path]] = []
    try:
        for item in plan.applied_files:
            target = root.joinpath(*item.source_file.split("/"))
            resolved = target.resolve(strict=True)
            resolved.relative_to(root)
            current = resolved.read_bytes()
            if not hmac_compare(hashlib.sha256(current).hexdigest(), item.previous_source_sha256):
                raise _CliInputError("pack changed before application")
            descriptor, temporary_name = tempfile.mkstemp(
                prefix=f".{resolved.name}.afos-", suffix=".tmp", dir=resolved.parent
            )
            os.close(descriptor)
            temporary = Path(temporary_name)
            temporary.write_bytes(item.content_utf8.encode("utf-8", errors="strict"))
            backup = resolved.with_name(f".{resolved.name}.afos-rollback")
            if backup.exists():
                raise _CliInputError("rollback artifact already exists")
            staged.append((resolved, temporary, backup))
        for target, temporary, backup in staged:
            os.replace(target, backup)
            try:
                os.replace(temporary, target)
            except Exception:
                os.replace(backup, target)
                raise
            replaced.append((target, backup))
        validation = validate_draft_rule_pack(root)
        if (
            not validation.report.is_structurally_valid
            or validation.manifest is None
            or validation.manifest.pack_version != plan.target_pack_version
            or validation.report.pack_semantic_sha256 != plan.applied_pack_semantic_sha256
        ):
            raise _CliInputError("applied pack validation failed")
    except Exception:
        for target, backup in reversed(replaced):
            if backup.exists():
                if target.exists():
                    target.unlink()
                os.replace(backup, target)
        raise
    finally:
        for _target, temporary, _backup in staged:
            if temporary.exists():
                temporary.unlink()
    for _target, backup in replaced:
        backup.unlink()


def hmac_compare(left: str, right: str) -> bool:
    import hmac

    return hmac.compare_digest(left, right)


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
        packet_bytes, packet = _read_json_artifact(
            args.packet, EditorialReviewPacketOutcome
        )
        record_bytes, record_set = _read_json_artifact(
            args.record_set, EditorialReviewRecordSetOutcome
        )
        record_input_bytes, record_input = _read_json_artifact(
            args.record_set_input, EditorialReviewRecordSetInputV0
        )
        draft = validate_draft_rule_pack(args.pack_root)
        documents = load_declared_candidate_documents(args.pack_root, draft)
        outcome = build_piemonte_editorial_review_application_plan(
            draft,
            documents,
            packet,
            record_input,
            record_set,
            packet_file_sha256=hashlib.sha256(packet_bytes).hexdigest(),
            record_set_input_file_sha256=hashlib.sha256(
                record_input_bytes
            ).hexdigest(),
            record_set_file_sha256=hashlib.sha256(record_bytes).hexdigest(),
        )
        if args.apply and outcome.plan is not None:
            _apply_plan_with_rollback(args.pack_root, outcome.plan)
        serialized = json.dumps(
            outcome.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        completed = outcome.status is EditorialReviewApplicationStatus.COMPLETED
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
