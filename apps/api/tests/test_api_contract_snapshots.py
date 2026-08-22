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


def _assert_contract_matches(actual: dict[str, object], approved: dict[str, object]) -> None:
    """Authoritative in-memory comparator used by all snapshot validations."""
    assert actual == approved


@pytest.mark.parametrize("name", ["full", "v1", "v2"])
def test_snapshot_bytes_use_the_governed_serialization(name: str) -> None:
    target = SNAPSHOT_DIRECTORY / f"{name}_openapi_contract.json"
    expected = (json.dumps(_snapshot(name), indent=2, sort_keys=True) + "\n").encode()
    assert target.read_bytes() == expected


def test_full_openapi_contract_matches_approved_snapshot() -> None:
    _assert_contract_matches(full_contract(), _snapshot("full"))


def test_v1_openapi_contract_matches_approved_snapshot() -> None:
    _assert_contract_matches(version_contract("v1"), _snapshot("v1"))


def test_v2_openapi_contract_matches_approved_snapshot() -> None:
    _assert_contract_matches(version_contract("v2"), _snapshot("v2"))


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
    with pytest.raises(AssertionError):
        _assert_contract_matches(_mutated_full_contract(case), _snapshot("full"))


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_version_snapshot_detects_its_operation_and_response_mutations(version: str) -> None:
    contract = deepcopy(_snapshot(version))
    operation = next(iter(next(iter(contract["paths"].values())).values()))
    operation["operationId"] += "_mutated"
    with pytest.raises(AssertionError):
        _assert_contract_matches(contract, _snapshot(version))

    contract = deepcopy(_snapshot(version))
    operation = next(iter(next(iter(contract["paths"].values())).values()))
    responses = operation["responses"]
    status = next(iter(responses))
    responses[f"{int(status) + 1}"] = responses.pop(status)
    with pytest.raises(AssertionError):
        _assert_contract_matches(contract, _snapshot(version))


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_version_snapshot_detects_reachable_schema_mutation(version: str) -> None:
    contract = deepcopy(_snapshot(version))
    schema = contract["schemas"][next(iter(contract["schemas"]))]
    schema["description"] = "mutation"
    with pytest.raises(AssertionError):
        _assert_contract_matches(contract, _snapshot(version))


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


@pytest.mark.parametrize(
    "case",
    [
        "path",
        "endpoint-removal",
        "method",
        "operation-id",
        "status",
        "request",
        "response",
        "cookie-header",
        "error-schema",
        "error-code-enum",
        "unexpected-public-path",
        "reachable-auth-component",
    ],
)
def test_v1_snapshot_detects_authentication_contract_mutations(case: str) -> None:
    for snapshot_name in ("full", "v1"):
        approved = _snapshot(snapshot_name)
        contract = deepcopy(approved)
        paths = contract["paths"]
        schemas = (
            contract["components"]["schemas"] if snapshot_name == "full" else contract["schemas"]
        )
        login_path = paths["/v1/auth/login"]
        login = login_path["post"]
        if case == "path":
            paths["/v1/auth/sign-in"] = paths.pop("/v1/auth/login")
        elif case == "endpoint-removal":
            paths.pop("/v1/auth/login")
        elif case == "method":
            login_path["put"] = login_path.pop("post")
        elif case == "operation-id":
            login["operationId"] += "Mutated"
        elif case == "status":
            login["responses"]["202"] = login["responses"].pop("200")
        elif case == "request":
            login["requestBody"]["required"] = False
        elif case == "response":
            login["responses"]["200"]["content"]["application/json"]["schema"] = {"type": "string"}
        elif case == "cookie-header":
            login["responses"]["200"]["headers"].pop("Set-Cookie")
        elif case == "error-schema":
            schemas["AuthApiError"]["additionalProperties"] = True
        elif case == "error-code-enum":
            schemas["AuthApiErrorCode"]["enum"].append("MUTATED_ERROR")
        elif case == "unexpected-public-path":
            paths["/v1/auth/unexpected"] = deepcopy(login_path)
        elif case == "reachable-auth-component":
            schemas["LoginRequest"]["additionalProperties"] = True
        with pytest.raises(AssertionError):
            _assert_contract_matches(contract, approved)


@pytest.mark.parametrize(
    "case",
    [
        "method",
        "endpoint-removal",
        "operation-id",
        "organization-role-enum",
        "workspace-role-enum",
        "error-code-enum",
        "status",
        "request-ref",
        "response-ref",
        "cursor-schema",
        "unexpected-path",
        "reachable-tenancy-component",
    ],
)
def test_v1_snapshot_detects_tenancy_contract_mutations(case: str) -> None:
    for snapshot_name in ("full", "v1"):
        approved = _snapshot(snapshot_name)
        contract = deepcopy(approved)
        paths = contract["paths"]
        schemas = (
            contract["components"]["schemas"] if snapshot_name == "full" else contract["schemas"]
        )
        organization_path = paths["/v1/organizations"]
        create = organization_path["post"]
        if case == "method":
            organization_path["put"] = organization_path.pop("post")
        elif case == "endpoint-removal":
            paths.pop("/v1/organizations/{organization_id}/workspaces/{workspace_id}")
        elif case == "operation-id":
            create["operationId"] += "Mutated"
        elif case == "organization-role-enum":
            schemas["OrganizationRoleValue"]["enum"].append("SUPERADMIN")
        elif case == "workspace-role-enum":
            schemas["WorkspaceRoleValue"]["enum"].append("EDITOR")
        elif case == "error-code-enum":
            schemas["TenancyApiErrorCode"]["enum"].append("MUTATED")
        elif case == "status":
            create["responses"]["202"] = create["responses"].pop("201")
        elif case == "request-ref":
            create["requestBody"]["content"]["application/json"]["schema"] = {
                "$ref": "#/components/schemas/CreateWorkspaceRequest"
            }
        elif case == "response-ref":
            create["responses"]["201"]["content"]["application/json"]["schema"] = {
                "$ref": "#/components/schemas/WorkspaceRead"
            }
        elif case == "cursor-schema":
            paths["/v1/organizations"]["get"]["parameters"][0]["schema"] = {"type": "integer"}
        elif case == "unexpected-path":
            paths["/v1/organizations/unexpected"] = deepcopy(organization_path)
        elif case == "reachable-tenancy-component":
            schemas["OrganizationRead"]["additionalProperties"] = True
        with pytest.raises(AssertionError):
            _assert_contract_matches(contract, approved)


@pytest.mark.parametrize(
    "case",
    [
        "method",
        "endpoint",
        "operation-id",
        "status",
        "request-ref",
        "response-ref",
        "project-status-enum",
        "error-code-enum",
        "pagination",
        "delete-response-body",
        "unexpected-path",
        "reachable-project-component",
    ],
)
def test_v1_snapshot_detects_project_contract_mutations(case: str) -> None:
    for snapshot_name in ("full", "v1"):
        approved = _snapshot(snapshot_name)
        contract = deepcopy(approved)
        paths = contract["paths"]
        schemas = (
            contract["components"]["schemas"] if snapshot_name == "full" else contract["schemas"]
        )
        collection_path = "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects"
        item_path = f"{collection_path}/{{project_id}}"
        collection = paths[collection_path]
        create = collection["post"]
        if case == "method":
            collection["put"] = collection.pop("post")
        elif case == "endpoint":
            paths.pop(item_path)
        elif case == "operation-id":
            create["operationId"] += "Mutated"
        elif case == "status":
            create["responses"]["202"] = create["responses"].pop("201")
        elif case == "request-ref":
            create["requestBody"]["content"]["application/json"]["schema"] = {
                "$ref": "#/components/schemas/UpdateProjectRequest"
            }
        elif case == "response-ref":
            create["responses"]["201"]["content"]["application/json"]["schema"] = {
                "$ref": "#/components/schemas/ProjectList"
            }
        elif case == "project-status-enum":
            schemas["ProjectStatusValue"]["enum"].append("DELETED")
        elif case == "error-code-enum":
            schemas["ProjectApiErrorCode"]["enum"].append("MUTATED")
        elif case == "pagination":
            collection["get"]["parameters"][0]["schema"] = {"type": "integer"}
        elif case == "delete-response-body":
            paths[item_path]["delete"]["responses"]["204"]["content"] = {
                "application/json": {"schema": {"$ref": "#/components/schemas/ProjectRead"}}
            }
        elif case == "unexpected-path":
            paths[f"{collection_path}/unexpected"] = deepcopy(collection)
        elif case == "reachable-project-component":
            schemas["ProjectRead"]["additionalProperties"] = True
        with pytest.raises(AssertionError):
            _assert_contract_matches(contract, approved)
