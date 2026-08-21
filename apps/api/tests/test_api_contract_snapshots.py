"""Freeze each published API version's OpenAPI wire contract."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from scripts.generate_openapi_contract_snapshots import full_contract, version_contract

SNAPSHOT_DIRECTORY = Path(__file__).resolve().parent / "contract_snapshots"


def _snapshot(name: str) -> dict[str, object]:
    target = SNAPSHOT_DIRECTORY / f"{name}_openapi_contract.json"
    return json.loads(target.read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["full", "v1", "v2"])
def test_snapshot_bytes_use_the_governed_serialization(name: str) -> None:
    target = SNAPSHOT_DIRECTORY / f"{name}_openapi_contract.json"
    expected = (json.dumps(_snapshot(name), indent=2, sort_keys=True) + "\n").encode()
    assert target.read_bytes() == expected


def test_full_openapi_contract_matches_approved_snapshot() -> None:
    assert full_contract() == _snapshot("full")


def test_v1_openapi_contract_matches_approved_snapshot() -> None:
    assert version_contract("v1") == _snapshot("v1")


def test_v2_openapi_contract_matches_approved_snapshot() -> None:
    assert version_contract("v2") == _snapshot("v2")


def _mutated_full_contract(case: str) -> dict[str, object]:
    schema = deepcopy(_snapshot("full"))
    paths = schema["paths"]
    schemas = schema["components"]["schemas"]
    health = paths["/health"]["get"]
    if case == "health-response-schema":
        health["responses"]["200"]["content"]["application/json"]["schema"] = {"type": "string"}
    elif case == "health-status":
        health["responses"]["201"] = health["responses"].pop("200")
    elif case == "health-ref":
        health["responses"]["200"]["content"]["application/json"]["schema"] = {
            "$ref": "#/components/schemas/ApiError"
        }
    elif case == "unversioned-path":
        paths["/readiness"] = deepcopy(paths["/health"])
    elif case == "unreferenced-component":
        schemas["UnusedGlobalSchema"] = {"type": "object"}
    elif case == "removed-component":
        schemas.pop(next(iter(schemas)))
    else:  # pragma: no cover - test helper guard
        raise AssertionError(case)
    return schema


@pytest.mark.parametrize(
    "case",
    [
        "health-response-schema",
        "health-status",
        "health-ref",
        "unversioned-path",
        "unreferenced-component",
        "removed-component",
    ],
)
def test_full_snapshot_detects_global_contract_mutations(case: str) -> None:
    assert _mutated_full_contract(case) != _snapshot("full")


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_version_snapshot_detects_its_operation_and_response_mutations(version: str) -> None:
    contract = deepcopy(_snapshot(version))
    operation = next(iter(next(iter(contract["paths"].values())).values()))
    operation["operationId"] += "_mutated"
    assert contract != _snapshot(version)

    contract = deepcopy(_snapshot(version))
    operation = next(iter(next(iter(contract["paths"].values())).values()))
    responses = operation["responses"]
    status = next(iter(responses))
    responses[f"{int(status) + 1}"] = responses.pop(status)
    assert contract != _snapshot(version)


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_version_snapshot_detects_reachable_schema_mutation(version: str) -> None:
    contract = deepcopy(_snapshot(version))
    schema = contract["schemas"][next(iter(contract["schemas"]))]
    schema["description"] = "mutation"
    assert contract != _snapshot(version)


def test_full_and_version_snapshots_have_complementary_scope() -> None:
    full = _snapshot("full")
    assert "/health" in full["paths"]
    assert "/health" not in _snapshot("v1")["paths"]
    assert "/health" not in _snapshot("v2")["paths"]
    assert len(full["components"]["schemas"]) > len(_snapshot("v1")["schemas"])
    assert len(full["components"]["schemas"]) > len(_snapshot("v2")["schemas"])


def test_contract_comparison_helpers_never_write_snapshots() -> None:
    targets = sorted(SNAPSHOT_DIRECTORY.glob("*_openapi_contract.json"))
    before = {target: target.read_bytes() for target in targets}
    full_contract()
    version_contract("v1")
    version_contract("v2")
    assert {target: target.read_bytes() for target in targets} == before
