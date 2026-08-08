from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from afos_api.rule_packs import (
    load_declared_candidate_documents,
    parse_editorial_yaml,
    validate_draft_rule_pack,
)
from afos_api.rule_packs.piemonte_publication_readiness import (
    build_piemonte_publication_readiness,
)
from afos_api.rule_packs.publication_readiness_models import PublicationReadinessStatus
from afos_api.rule_packs.test_models import EditorialRuleTestSuiteV0


class _CliInputError(ValueError):
    pass


class _StaticArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise _CliInputError("invalid command line")


def _parser() -> argparse.ArgumentParser:
    parser = _StaticArgumentParser(
        prog="python -m afos_api.rule_packs.piemonte_publication_readiness_cli"
    )
    parser.add_argument("--pack-root", type=Path, required=True)
    parser.add_argument("--candidate-id", required=True)
    parser.add_argument("--candidate-created-at", required=True)
    parser.add_argument("--candidate-created-by", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--executed-at", required=True)
    parser.add_argument("--executed-by", required=True)
    parser.add_argument("--evaluation-id", required=True)
    parser.add_argument("--evaluated-at", required=True)
    parser.add_argument("--evaluated-by", required=True)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
        draft = validate_draft_rule_pack(args.pack_root)
        documents = load_declared_candidate_documents(args.pack_root, draft)
        document_map = {item.source_file: item.content for item in documents}
        assert draft.manifest is not None
        suites = tuple(
            EditorialRuleTestSuiteV0.model_validate(
                parse_editorial_yaml(
                    document_map[declaration.path], source_file=declaration.path
                )
            )
            for declaration in draft.manifest.test_vector_files
        )
        outcome = build_piemonte_publication_readiness(
            draft,
            documents,
            suites,
            candidate_id=args.candidate_id,
            candidate_created_at=args.candidate_created_at,
            candidate_created_by=args.candidate_created_by,
            run_id=args.run_id,
            executed_at=args.executed_at,
            executed_by=args.executed_by,
            evaluation_id=args.evaluation_id,
            evaluated_at=args.evaluated_at,
            evaluated_by=args.evaluated_by,
        )
        serialized = json.dumps(
            outcome.bundle.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        ready = (
            outcome.bundle.status
            is PublicationReadinessStatus.READY_FOR_HUMAN_REVIEW
        )
    except Exception:
        print("piemonte publication readiness input error", file=sys.stderr)
        return 1

    try:
        print(serialized)
    except Exception:
        print("piemonte publication readiness input error", file=sys.stderr)
        return 1
    return 0 if ready else 2


if __name__ == "__main__":
    raise SystemExit(main())
