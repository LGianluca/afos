from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.rule_packs.registry_bootstrap import (
    RegistryBootstrapRequest,
    bootstrap_authoritative_registry,
)

ERROR_OUTPUT = "authoritative rule pack registry bootstrap failed"
_MAX_ARGUMENTS = 10
_MAX_ARGUMENT_CHARS = 1024


class _SanitizedArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise ValueError("invalid command line")


def _parser() -> argparse.ArgumentParser:
    parser = _SanitizedArgumentParser(
        prog="python -m app.cli.bootstrap_rule_pack_registry",
        description="Install an authoritative governed Rule Pack registry snapshot.",
    )
    parser.add_argument("--approval-dir", required=True)
    parser.add_argument("--release-dir", required=True)
    parser.add_argument("--registry-dir", required=True)
    parser.add_argument("--pack-root", required=True)
    parser.add_argument("--output", required=True)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        supplied = tuple(sys.argv[1:]) if argv is None else argv
        if (
            type(supplied) is not tuple
            or len(supplied) > _MAX_ARGUMENTS
            or any(type(item) is not str or len(item) > _MAX_ARGUMENT_CHARS for item in supplied)
        ):
            raise ValueError("invalid command line")
        args = _parser().parse_args(supplied)
        request = RegistryBootstrapRequest(
            approval_directory=Path(args.approval_dir),
            release_directory=Path(args.release_dir),
            registry_directory=Path(args.registry_dir),
            rule_pack_directory=Path(args.pack_root),
            output_path=Path(args.output),
        )
        result = bootstrap_authoritative_registry(request)
        payload = {
            "byte_length": result.byte_length,
            "disposition": result.disposition,
            "executable_rule_pack_sha256": result.executable_rule_pack_sha256,
            "registry_entry_id": result.registry_entry_id,
            "registry_entry_sha256": result.registry_entry_sha256,
            "registry_id": result.registry_id,
            "registry_sha256": result.registry_sha256,
            "release_id": result.release_id,
            "release_sha256": result.release_sha256,
            "status": "OK",
        }
        sys.stdout.write(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
        )
        return 0
    except SystemExit as error:
        return int(error.code)
    except Exception:
        _write_error()
        return 1


def _write_error() -> None:
    try:
        sys.stderr.write(ERROR_OUTPUT + "\n")
    except Exception:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
