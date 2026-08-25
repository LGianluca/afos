from __future__ import annotations

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from conftest import STARLETTE_TESTCLIENT_WARNING, StarletteDeprecationWarning
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_api_contract_snapshots import _assert_contract_matches, _snapshot
from test_governed_evaluation_service import (
    DOSSIER,
    NOW,
    ORG,
    PROJECT,
    SESSION,
    USER,
    WORKSPACE,
    _transaction,
)
from test_release_registry_governance import registry as build_registry

from app.api.v1.routers.governed_evaluation import create_governed_evaluation_router
from app.main import create_app
from app.persistence.errors import PersistenceOperationError
from app.services.authentication import AuthenticationRequiredError
from app.services.governed_evaluation import (
    GovernedEvaluationAuthorizationDeniedError,
    GovernedEvaluationConflictError,
    GovernedEvaluationNotFoundError,
    GovernedEvaluationService,
    GovernedEvaluationUnavailableError,
    GovernedEvaluationValidationError,
)
from app.services.intake import DocumentRecord, DocumentStatus

DOCUMENT_SENTINEL = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
FACT_VALUE_SENTINEL = "AFOS-PR65A-FACT-VALUE-SENTINEL"
PAGE_SENTINEL = 98_765


class FakeAuthenticationService:
    def resolve_current_principal(self, _token):
        return SimpleNamespace(user=SimpleNamespace(user_id=USER), session_id=SESSION)


@pytest.fixture
def client(tmp_path):
    governed_registry = build_registry(tmp_path)
    transaction = _transaction()
    transaction.locked_documents.return_value = (
        DocumentRecord(
            UUID(DOCUMENT_SENTINEL),
            ORG,
            WORKSPACE,
            PROJECT,
            DOSSIER,
            "AFOS-PR65A-DOCUMENT-SENTINEL.pdf",
            "afos-pr65a-document-sentinel.pdf",
            "application/pdf",
            100,
            "b" * 64,
            DocumentStatus.REGISTERED,
            USER,
            NOW,
            NOW,
        ),
    )
    service = GovernedEvaluationService(
        lambda: transaction,
        lambda: governed_registry,
        clock=lambda: NOW,
    )
    runtime = SimpleNamespace(authentication_service=FakeAuthenticationService(), service=service)
    application = FastAPI()
    application.include_router(create_governed_evaluation_router(lambda _request: runtime))
    with TestClient(application) as value:
        value.cookies.set("afos_session", "opaque")
        yield value, transaction


def _path(suffix: str) -> str:
    return (
        f"/v1/organizations/{ORG}/workspaces/{WORKSPACE}/projects/{PROJECT}"
        f"/dossiers/{DOSSIER}/{suffix}"
    )


def test_get_form_and_post_evaluation_are_nominal_and_secure(client) -> None:
    http, _transaction = client
    form = http.get(_path("governed-evaluation/form"))
    fact_id_sentinel = form.json()["fields"][0]["fact_id"]
    binding = form.json()["fields"][0]["bindings"][0]
    fact = {
        "fact_id": fact_id_sentinel,
        "value": {"type": "string", "value": FACT_VALUE_SENTINEL},
    }
    binding = form.json()["fields"][0]["bindings"][0]
    fact = {
        "fact_id": fact_id_sentinel,
        "value": {"type": "string", "value": FACT_VALUE_SENTINEL},
    }
    if binding["evidence_mode"] == "REQUIRED":
        fact["evidence"] = {
            "document_id": DOCUMENT_SENTINEL,
            "page": PAGE_SENTINEL,
        }
    evaluation = http.post(
        _path("governed-evaluations"),
        json={
            "facts": [fact]
        },
    )

    assert form.status_code == 200
    assert form.json()["fields"]
    assert form.json()["fields"][0]["bindings"][0]["evidence_mode"] in {
        "REQUIRED",
        "OPTIONAL",
        "FORBIDDEN",
    }
    assert evaluation.status_code == 200
    payload = evaluation.json()
    assert set(payload) == {
        "snapshot_id",
        "snapshot_sha256",
        "measure_id",
        "measure_version",
        "rule_pack_id",
        "rule_pack_version",
        "outcome",
        "reason_codes",
        "missing_fact_paths",
    }
    assert payload["snapshot_id"] == str(DOSSIER)
    assert payload["missing_fact_paths"] == []
    serialized = json.dumps({"body": payload, "headers": dict(evaluation.headers)}, sort_keys=True)
    for forbidden in (
        fact_id_sentinel,
        FACT_VALUE_SENTINEL,
        DOCUMENT_SENTINEL,
        str(PAGE_SENTINEL),
        "evidence",
        "locator",
        "rule_id",
        "rule_sha256",
        "document_catalog_sha256",
        "fact_set_sha256",
        "release_id",
        "release_sha256",
        "executable_rule_pack_sha256",
        "registry_id",
        "registry_sha256",
        "registry_entry_id",
        "registry_entry_sha256",
        "executable_catalog_sha256",
        "available_evidence_ids",
        "runtime_evaluation_report",
        "evaluation",
        "token",
        "session",
        "digest",
    ):
        assert forbidden not in serialized
    for response in (form, evaluation):
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "set-cookie" not in response.headers


@pytest.mark.parametrize(
    ("method", "suffix", "kwargs", "status"),
    [
        ("get", "governed-evaluation/form?extra=1", {}, 400),
        (
            "post",
            "governed-evaluations",
            {"json": {"facts": [], "snapshot_sha256": "a" * 64}},
            400,
        ),
        (
            "post",
            "governed-evaluations",
            {"json": {"facts": [], "rule_pack_id": "client-controlled"}},
            400,
        ),
    ],
)
def test_query_and_governed_metadata_are_rejected(client, method, suffix, kwargs, status) -> None:
    http, transaction = client
    response = getattr(http, method)(_path(suffix), **kwargs)
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    transaction.principal_is_active.assert_not_called()


def test_noncanonical_uuid_is_rejected_before_service_dispatch(client) -> None:
    http, transaction = client
    response = http.get(
        _path("governed-evaluation/form").replace(str(ORG), str(ORG).upper()),
    )
    assert response.status_code == 400
    transaction.principal_is_active.assert_not_called()


@pytest.mark.parametrize(
    ("content", "headers", "expected_status"),
    [
        ('{"facts":[],"facts":[]}', {"content-type": "application/json"}, 400),
        ('{"facts":[]}', {"content-type": "text/plain"}, 415),
        (
            '{"facts":[],"registry_id":"client"}',
            {"content-type": "application/json"},
            400,
        ),
    ],
)
def test_transport_rejections_precede_service_dispatch(client, content, headers, expected_status):
    http, transaction = client
    response = http.post(
        _path("governed-evaluations"),
        content=content,
        headers=headers,
    )
    assert response.status_code == expected_status
    transaction.principal_is_active.assert_not_called()


def test_oversized_body_is_413_before_service_dispatch(client) -> None:
    http, transaction = client
    content = '{"facts":[],"padding":"' + ("a" * 1_048_576) + '"}'
    response = http.post(
        _path("governed-evaluations"),
        content=content,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413
    transaction.principal_is_active.assert_not_called()


@pytest.mark.parametrize(
    "document_id",
    [
        "EEEEEEEE-EEEE-4EEE-8EEE-EEEEEEEEEEEE",
        "{eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee}",
        "urn:uuid:eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
        "eeeeeeeeeeee4eee8eeeeeeeeeeeeeee",
        " eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
        "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee ",
        "%65eeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
        42,
    ],
)
def test_document_uuid_must_preserve_canonical_lowercase_form(client, document_id) -> None:
    http, transaction = client
    response = http.post(
        _path("governed-evaluations"),
        json={
            "facts": [
                {
                    "fact_id": "applicant.example",
                    "value": {"type": "boolean", "value": True},
                    "evidence": {"document_id": document_id, "page": 1},
                }
            ]
        },
    )
    assert response.status_code == 400
    transaction.principal_is_active.assert_not_called()


@pytest.mark.parametrize(
    "hostile",
    [
        {"locator": "https://example.invalid/evidence"},
        {"locator": "C:\\private\\document.pdf"},
        {"locator": "/private/document.pdf"},
        {"locator": "file:///private/document.pdf"},
        {"locator": "page\u0000metadata"},
        {"metadata": {"source": "client"}},
    ],
)
def test_free_form_provenance_metadata_is_rejected_before_dispatch(client, hostile) -> None:
    http, transaction = client
    evidence = {
        "document_id": "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
        "page": 1,
        **hostile,
    }
    response = http.post(
        _path("governed-evaluations"),
        json={
            "facts": [
                {
                    "fact_id": "applicant.example",
                    "value": {"type": "boolean", "value": True},
                    "evidence": evidence,
                }
            ]
        },
    )
    assert response.status_code == 400
    transaction.principal_is_active.assert_not_called()


def test_duplicate_and_unexpected_queries_are_rejected_before_dispatch(client) -> None:
    http, transaction = client
    for method, suffix in (
        ("get", "governed-evaluation/form?extra=1&extra=2"),
        ("post", "governed-evaluations?EXTRA=1"),
    ):
        response = (
            http.get(_path(suffix))
            if method == "get"
            else http.post(_path(suffix), json={"facts": []})
        )
        assert response.status_code == 400
    transaction.principal_is_active.assert_not_called()


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (GovernedEvaluationValidationError("private fact"), 400),
        (AuthenticationRequiredError("private session"), 401),
        (GovernedEvaluationAuthorizationDeniedError("private role"), 403),
        (GovernedEvaluationNotFoundError("private tenant"), 404),
        (GovernedEvaluationConflictError("private lifecycle"), 409),
        (PersistenceOperationError("private sql"), 500),
        (GovernedEvaluationUnavailableError("private registry"), 503),
    ],
)
def test_error_matrix_is_static_and_non_leaking(error, status) -> None:
    service = MagicMock()
    service.get_form.side_effect = error
    runtime = SimpleNamespace(authentication_service=FakeAuthenticationService(), service=service)
    application = FastAPI()
    application.include_router(create_governed_evaluation_router(lambda _request: runtime))
    with TestClient(application) as http:
        response = http.get(_path("governed-evaluation/form"))
    assert response.status_code == status
    assert "private" not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers


def test_temporally_unselectable_pack_maps_get_and_post_to_the_same_409() -> None:
    service = MagicMock()
    service.get_form.side_effect = GovernedEvaluationConflictError("private pack period")
    service.evaluate.side_effect = GovernedEvaluationConflictError("private pack period")
    runtime = SimpleNamespace(authentication_service=FakeAuthenticationService(), service=service)
    application = FastAPI()
    application.include_router(create_governed_evaluation_router(lambda _request: runtime))
    with TestClient(application) as http:
        form = http.get(_path("governed-evaluation/form"))
        command = http.post(_path("governed-evaluations"), json={"facts": []})
    assert (form.status_code, command.status_code) == (409, 409)
    assert form.json() == command.json()


_WARNING_MESSAGE = (
    "Setting per-request cookies=<...> is being deprecated, because the expected "
    "behaviour on cookie persistence is ambiguous. Set cookies directly on the client "
    "instance instead."
)


def _warning_probe(message: str, category: str, module: str) -> subprocess.CompletedProcess[str]:
    test_root = Path(__file__).resolve().parent
    script = (
        "import sys,warnings;"
        f"sys.path.insert(0,{str(test_root)!r});"
        "import conftest as configured;"
        f"warnings.warn_explicit({message!r},{category},'testclient.py',1,module={module!r});"
        "print('STARLETTE_WARNING_FILTER_OK')"
    )
    return subprocess.run(
        [sys.executable, "-B", "-W", "error", "-c", script],
        check=False,
        capture_output=True,
        text=True,
    )


def test_starlette_warning_filter_subprocess_controls() -> None:
    target = _warning_probe(
        _WARNING_MESSAGE,
        "configured.StarletteDeprecationWarning",
        "starlette.testclient",
    )
    assert (target.returncode, target.stdout, target.stderr) == (
        0,
        "STARLETTE_WARNING_FILTER_OK\n",
        "",
    )
    for result in (
        _warning_probe(
            "different warning",
            "configured.StarletteDeprecationWarning",
            "starlette.testclient",
        ),
        _warning_probe(_WARNING_MESSAGE, "UserWarning", "starlette.testclient"),
        _warning_probe(
            _WARNING_MESSAGE,
            "configured.StarletteDeprecationWarning",
            "fastapi.testclient",
        ),
        _warning_probe("ordinary user warning", "UserWarning", "ordinary.module"),
    ):
        assert result.returncode != 0
        assert result.stdout == ""


def test_starlette_warning_filter_is_exact_and_precedes_testclient_imports() -> None:
    import warnings

    matches = [
        item
        for item in warnings.filters
        if item[0] == "ignore"
        and getattr(item[1], "pattern", None) == STARLETTE_TESTCLIENT_WARNING
        and item[2] is StarletteDeprecationWarning
        and getattr(item[3], "pattern", None) == r"^starlette\.testclient$"
    ]
    assert matches


def test_openapi_contract_has_stable_additive_operations() -> None:
    schema = create_app().openapi()
    form = schema["paths"][
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}"
        "/dossiers/{dossier_id}/governed-evaluation/form"
    ]["get"]
    command = schema["paths"][
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}"
        "/dossiers/{dossier_id}/governed-evaluations"
    ]["post"]
    assert form["operationId"] == "readGovernedEvaluationFormV1"
    assert command["operationId"] == "createGovernedEvaluationV1"
    assert command["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/GovernedEvaluationRequest"
    }
    assert "422" not in form["responses"]
    assert "422" not in command["responses"]


@pytest.mark.parametrize(
    "case",
    [
        "method",
        "endpoint-removal",
        "operation-id",
        "status",
        "request-schema",
        "response-schema",
        "error-enum",
        "unexpected-path",
        "reachable-component",
    ],
)
def test_governed_evaluation_contract_mutations_are_detected(case) -> None:
    path = (
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}"
        "/dossiers/{dossier_id}/governed-evaluations"
    )
    for snapshot_name in ("full", "v1"):
        approved = _snapshot(snapshot_name)
        contract = deepcopy(approved)
        paths = contract["paths"]
        schemas = (
            contract["components"]["schemas"] if snapshot_name == "full" else contract["schemas"]
        )
        operation = paths[path]["post"]
        if case == "method":
            paths[path]["put"] = paths[path].pop("post")
        elif case == "endpoint-removal":
            paths.pop(path)
        elif case == "operation-id":
            operation["operationId"] += "Mutated"
        elif case == "status":
            operation["responses"]["201"] = operation["responses"].pop("200")
        elif case == "request-schema":
            operation["requestBody"]["required"] = False
        elif case == "response-schema":
            operation["responses"]["200"]["content"]["application/json"]["schema"] = {
                "type": "string"
            }
        elif case == "error-enum":
            schemas["GovernedEvaluationApiErrorCode"]["enum"].append("MUTATED")
        elif case == "unexpected-path":
            paths[f"{path}/unexpected"] = deepcopy(paths[path])
        elif case == "reachable-component":
            schemas["GovernedEvaluationRequest"]["additionalProperties"] = True
        with pytest.raises(AssertionError):
            _assert_contract_matches(contract, approved)


@pytest.mark.parametrize(
    "case",
    [
        "method",
        "endpoint-removal",
        "operation-id",
        "status",
        "response-schema",
        "error-enum",
        "unexpected-path",
        "reachable-component",
    ],
)
def test_governed_form_contract_mutations_are_detected(case) -> None:
    path = (
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}"
        "/dossiers/{dossier_id}/governed-evaluation/form"
    )
    for snapshot_name in ("full", "v1"):
        approved = _snapshot(snapshot_name)
        contract = deepcopy(approved)
        paths = contract["paths"]
        schemas = (
            contract["components"]["schemas"] if snapshot_name == "full" else contract["schemas"]
        )
        operation = paths[path]["get"]
        if case == "method":
            paths[path]["post"] = paths[path].pop("get")
        elif case == "endpoint-removal":
            paths.pop(path)
        elif case == "operation-id":
            operation["operationId"] += "Mutated"
        elif case == "status":
            operation["responses"]["201"] = operation["responses"].pop("200")
        elif case == "response-schema":
            operation["responses"]["200"]["content"]["application/json"]["schema"] = {
                "type": "string"
            }
        elif case == "error-enum":
            schemas["GovernedEvaluationApiErrorCode"]["enum"].append("MUTATED")
        elif case == "unexpected-path":
            paths[f"{path}/unexpected"] = deepcopy(paths[path])
        elif case == "reachable-component":
            schemas["GovernedEvaluationFormRead"]["additionalProperties"] = True
        with pytest.raises(AssertionError):
            _assert_contract_matches(contract, approved)
