from __future__ import annotations

import warnings
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from fastapi import FastAPI
from starlette import exceptions as starlette_exceptions

from app.api.v1.errors.projects import ProjectApiErrorCode, project_error_spec
from app.api.v1.routers.auth import SESSION_COOKIE_NAME
from app.api.v1.routers.projects import create_project_router
from app.persistence.errors import PersistenceOperationError, PersistenceUnavailableError
from app.services.authentication import (
    AuthenticatedPrincipal,
    AuthenticatedUser,
    AuthenticationRequiredError,
)
from app.services.projects import (
    ProjectAuthorizationDeniedError,
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectPage,
    ProjectRecord,
    ProjectService,
    ProjectStatus,
)
from app.services.tenancy import Actor

StarletteDeprecationWarning = getattr(
    starlette_exceptions,
    "StarletteDeprecationWarning",
    DeprecationWarning,
)
warnings.filterwarnings(
    "ignore",
    message=(
        r"^Using `httpx` with `starlette\.testclient` is deprecated; "
        r"install `httpx2` instead\.$"
    ),
    category=StarletteDeprecationWarning,
    module=r"^fastapi\.testclient$",
    append=False,
)

from fastapi.testclient import TestClient  # noqa: E402

NOW = datetime(2026, 8, 21, 12, tzinfo=UTC)
USER = UUID("11111111-1111-4111-8111-111111111111")
SESSION = UUID("22222222-2222-4222-8222-222222222222")
ORG = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
WORKSPACE = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
PROJECT = UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
BASE = f"/v1/organizations/{ORG}/workspaces/{WORKSPACE}/projects"
ITEM = f"{BASE}/{PROJECT}"
SERVICE_METHODS = (
    "create_project",
    "list_projects",
    "get_project",
    "update_project",
    "archive_project",
)


def _record() -> ProjectRecord:
    return ProjectRecord(
        PROJECT,
        ORG,
        WORKSPACE,
        "Project",
        "project",
        ProjectStatus.ACTIVE,
        USER,
        NOW,
        NOW,
    )


def _user() -> AuthenticatedUser:
    return AuthenticatedUser(USER, "user@example.com", "User", "ACTIVE", NOW, NOW)


def _service() -> MagicMock:
    service = MagicMock(spec=ProjectService)
    service.create_project.return_value = _record()
    service.list_projects.return_value = ProjectPage((_record(),), None)
    service.get_project.return_value = _record()
    service.update_project.return_value = _record()
    return service


def _client(
    service: MagicMock | None = None,
    *,
    authentication_error: Exception | None = None,
    authentication: MagicMock | None = None,
    runtime: bool = True,
) -> TestClient:
    authentication = MagicMock() if authentication is None else authentication
    if authentication_error is None:
        authentication.resolve_current_principal.return_value = AuthenticatedPrincipal(
            _user(), SESSION
        )
    else:
        authentication.resolve_current_principal.side_effect = authentication_error
    value = (
        SimpleNamespace(authentication_service=authentication, service=service or _service())
        if runtime
        else None
    )
    application = FastAPI()
    application.include_router(create_project_router(lambda _request: value))
    client = TestClient(application)
    client.cookies.set(SESSION_COOKIE_NAME, "A" * 43)
    return client


SUCCESS_CASES = (
    ("POST", BASE, {"display_name": "Project"}, 201, "create_project"),
    ("GET", BASE, None, 200, "list_projects"),
    ("GET", ITEM, None, 200, "get_project"),
    ("PATCH", ITEM, {"display_name": "Renamed"}, 200, "update_project"),
    ("DELETE", ITEM, None, 204, "archive_project"),
)


@pytest.mark.parametrize(("method", "path", "payload", "status", "service_method"), SUCCESS_CASES)
def test_all_project_endpoints_success_headers_and_exclusive_dispatch(
    method: str, path: str, payload, status: int, service_method: str
) -> None:
    service = _service()
    with _client(service) as client:
        response = client.request(method, path, json=payload)
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "set-cookie" not in response.headers
    getattr(service, service_method).assert_called_once()
    for other in SERVICE_METHODS:
        if other != service_method:
            getattr(service, other).assert_not_called()
    if status == 204:
        assert response.content == b""
        assert "content-type" not in response.headers
    else:
        assert response.headers["content-type"] == "application/json"


def test_success_payload_is_version_owned_and_excludes_private_normalized_name() -> None:
    with _client() as client:
        response = client.get(ITEM)
    assert response.json() == {
        "project_id": str(PROJECT),
        "organization_id": str(ORG),
        "workspace_id": str(WORKSPACE),
        "display_name": "Project",
        "status": "ACTIVE",
        "created_by_user_id": str(USER),
        "created_at": "2026-08-21T12:00:00Z",
        "updated_at": "2026-08-21T12:00:00Z",
    }
    assert "normalized_name" not in response.text


@pytest.mark.parametrize(
    "error",
    [AuthenticationRequiredError("authentication required"), AuthenticationRequiredError()],
)
def test_missing_or_invalid_authentication_uses_static_401(error: Exception) -> None:
    with _client(authentication_error=error) as client:
        response = client.get(ITEM)
    assert response.status_code == 401
    assert response.json() == {
        "schema_version": "afos.auth-api-error/v1",
        "code": "AUTHENTICATION_REQUIRED",
        "message": "authentication required",
    }
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (ProjectAuthorizationDeniedError("secret"), 403, "AUTHORIZATION_DENIED"),
        (ProjectNotFoundError("secret"), 404, "RESOURCE_NOT_FOUND"),
        (ProjectConflictError("secret"), 409, "RESOURCE_CONFLICT"),
        (PersistenceOperationError("secret"), 500, "INTERNAL_ERROR"),
        (PersistenceUnavailableError("secret"), 503, "SERVICE_UNAVAILABLE"),
    ],
)
def test_sanitized_error_matrix(error: Exception, status: int, code: str) -> None:
    service = _service()
    service.get_project.side_effect = error
    with _client(service) as client:
        response = client.get(ITEM)
    assert response.status_code == status
    assert response.json()["code"] == code
    assert "secret" not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "set-cookie" not in response.headers


def test_hidden_and_missing_http_responses_are_identical() -> None:
    fingerprints = []
    for error in (ProjectNotFoundError("hidden tenant"), ProjectNotFoundError("missing")):
        service = _service()
        service.get_project.side_effect = error
        with _client(service) as client:
            response = client.get(ITEM)
        fingerprints.append(
            (
                response.status_code,
                response.content,
                response.headers["content-type"],
                response.headers["cache-control"],
                response.headers["x-content-type-options"],
            )
        )
    assert fingerprints[0] == fingerprints[1]


def test_missing_project_runtime_is_deterministic_503_without_auth_oracle() -> None:
    with _client(runtime=False) as client:
        response = client.get(ITEM)
    assert response.status_code == 503
    assert response.json() == {
        "schema_version": "afos.project-api-error/v1",
        "code": "SERVICE_UNAVAILABLE",
        "message": "project service is unavailable",
    }


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("POST", BASE, {"display_name": "Project", "unexpected": True}),
        ("POST", BASE, {"display_name": 1}),
        ("POST", BASE, {}),
        ("PATCH", ITEM, {"display_name": "Project", "status": "ARCHIVED"}),
        ("PATCH", ITEM, {"display_name": 1}),
    ],
)
def test_request_body_is_strict_and_never_invokes_service(method, path, payload) -> None:
    service = _service()
    with _client(service) as client:
        response = client.request(method, path, json=payload)
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"
    for name in SERVICE_METHODS:
        getattr(service, name).assert_not_called()


@pytest.mark.parametrize(
    "path",
    [
        BASE.replace(str(ORG), str(ORG).upper()),
        BASE.replace(str(WORKSPACE), "not-a-uuid"),
        ITEM.replace(str(PROJECT), str(PROJECT).upper()),
    ],
)
def test_noncanonical_path_uuid_is_400_without_service_invocation(path: str) -> None:
    service = _service()
    with _client(service) as client:
        response = client.get(path)
    assert response.status_code == 400
    for name in SERVICE_METHODS:
        getattr(service, name).assert_not_called()


@pytest.mark.parametrize(
    "query",
    [
        "unexpected=1",
        "Limit=1",
        f"Cursor={PROJECT}",
        "limit=1&limit=2",
        f"cursor={PROJECT}&cursor={USER}",
        "limit=",
        "cursor=",
        "limit=0",
        "limit=101",
        "limit=-1",
        "limit=+1",
        "limit=1.0",
        "limit=true",
        "limit=False",
        "limit=%201",
        "cursor=not-a-uuid",
        f"cursor={str(PROJECT).upper()}",
        f"cursor=%20{PROJECT}",
        "limit=1&unexpected=1",
    ],
)
def test_list_query_is_strict(query: str) -> None:
    service = _service()
    authentication = MagicMock()
    with _client(service, authentication=authentication) as client:
        response = client.get(f"{BASE}?{query}")
    assert response.status_code == 400
    assert response.json() == {
        "schema_version": "afos.project-api-error/v1",
        "code": "INVALID_REQUEST",
        "message": "request does not match the API contract",
    }
    assert response.headers["content-type"] == "application/json"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "set-cookie" not in response.headers
    authentication.resolve_current_principal.assert_called_once_with("A" * 43)
    for name in SERVICE_METHODS:
        getattr(service, name).assert_not_called()


@pytest.mark.parametrize(
    ("query", "after", "limit"),
    [
        ("", None, 50),
        ("?limit=7", None, 7),
        (f"?cursor={PROJECT}", PROJECT, 50),
        (f"?cursor={PROJECT}&limit=7", PROJECT, 7),
    ],
)
def test_list_pagination_positive_controls_pass_exact_canonical_values(
    query: str, after: UUID | None, limit: int
) -> None:
    service = _service()
    with _client(service) as client:
        response = client.get(f"{BASE}{query}")
    assert response.status_code == 200
    service.list_projects.assert_called_once_with(
        Actor(user_id=USER, session_id=SESSION), ORG, WORKSPACE, after=after, limit=limit
    )
    for name in SERVICE_METHODS:
        if name != "list_projects":
            getattr(service, name).assert_not_called()


@pytest.mark.parametrize(
    ("method", "payload"),
    [
        ("GET", None),
        ("POST", {"display_name": "P"}),
        ("PATCH", {"display_name": "P"}),
        ("DELETE", None),
    ],
)
def test_non_list_routes_reject_every_query_before_service(method: str, payload) -> None:
    path = BASE if method == "POST" else ITEM
    service = _service()
    with _client(service) as client:
        response = client.request(method, f"{path}?unexpected=1", json=payload)
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"
    for name in SERVICE_METHODS:
        getattr(service, name).assert_not_called()


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (ProjectAuthorizationDeniedError(), 403, ProjectApiErrorCode.AUTHORIZATION_DENIED),
        (ProjectNotFoundError(), 404, ProjectApiErrorCode.RESOURCE_NOT_FOUND),
        (ProjectConflictError(), 409, ProjectApiErrorCode.RESOURCE_CONFLICT),
        (PersistenceUnavailableError(), 503, ProjectApiErrorCode.SERVICE_UNAVAILABLE),
        (PersistenceOperationError(), 500, ProjectApiErrorCode.INTERNAL_ERROR),
    ],
)
def test_error_spec_is_mutation_sensitive(error, status, code) -> None:
    assert project_error_spec(error) == (status, code)
