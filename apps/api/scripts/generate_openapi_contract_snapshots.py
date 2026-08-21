"""Generate reviewable OpenAPI contract snapshots on explicit request only."""

from __future__ import annotations

import json
from pathlib import Path

from app.api.composition import create_app

SNAPSHOT_DIRECTORY = Path(__file__).resolve().parents[1] / "tests" / "contract_snapshots"


def _visit_references(value: object, pending: list[str], seen: set[str]) -> None:
    if isinstance(value, dict):
        reference = value.get("$ref")
        if isinstance(reference, str) and reference.startswith("#/components/schemas/"):
            name = reference.rsplit("/", 1)[-1]
            if name not in seen:
                seen.add(name)
                pending.append(name)
        for nested in value.values():
            _visit_references(nested, pending, seen)
    elif isinstance(value, list):
        for nested in value:
            _visit_references(nested, pending, seen)


def full_contract() -> dict[str, object]:
    return create_app().openapi()


def version_contract(version: str, schema: dict[str, object] | None = None) -> dict[str, object]:
    schema = full_contract() if schema is None else schema
    prefix = f"/{version}/"
    paths = {
        path: operation for path, operation in schema["paths"].items() if path.startswith(prefix)
    }
    schemas = schema["components"]["schemas"]
    pending: list[str] = []
    seen: set[str] = set()
    _visit_references(paths, pending, seen)
    for name in pending:
        _visit_references(schemas[name], pending, seen)
    return {
        "paths": paths,
        "schemas": {name: schemas[name] for name in sorted(seen)},
    }


def _write_snapshot(target: Path, contract: dict[str, object]) -> None:
    with target.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(contract, indent=2, sort_keys=True))
        stream.write("\n")


def main() -> None:
    SNAPSHOT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    schema = full_contract()
    _write_snapshot(SNAPSHOT_DIRECTORY / "full_openapi_contract.json", schema)
    for version in ("v1", "v2"):
        target = SNAPSHOT_DIRECTORY / f"{version}_openapi_contract.json"
        _write_snapshot(target, version_contract(version, schema))


if __name__ == "__main__":
    main()
