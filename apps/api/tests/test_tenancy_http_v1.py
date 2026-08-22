from __future__ import annotations

import os
import warnings
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy import select
from starlette import exceptions as starlette_exceptions

from alembic import command
from app.api.composition import create_app
from app.api.v1.routers.auth import SESSION_COOKIE_NAME
from app.api.v1.routers.tenancy import create_tenancy_router
from app.api.v1.errors.tenancy import TenancyApiErrorCode, tenancy_error_spec
from app.services.authentication import (
    AuthenticatedPrincipal,
    AuthenticatedUser,
    AuthenticationRequiredError,
)
from app.services.tenancy import (
    AuthorizationDeniedError,
    OrganizationMembershipRecord,
    OrganizationRecord,
    OrganizationRole,
    OrganizationStatus,
    Page,
    ResourceConflictError,
    ResourceNotFoundError,
    TenancyService,
    WorkspaceMembershipRecord,
    WorkspaceRecord,
    WorkspaceRole,
    WorkspaceStatus,
)
from app.db.models.tenancy import (
    Organization,
    OrganizationMembership,
    Workspace,
    WorkspaceMembership,
)
from app.db.models.user import User, UserStatus
from app.db.models.user_session import UserSession
from app.db.session import create_engine_from_url, create_session_factory
from app.persistence.errors import PersistenceOperationError, PersistenceUnavailableError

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

NOW = datetime(2026, 8, 21, 10, 0, tzinfo=UTC)
USER = UUID("11111111-1111-4111-8111-111111111111")
TARGET = UUID("22222222-2222-4222-8222-222222222222")
ORG = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
WORKSPACE = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
SESSION = UUID("55555555-5555-4555-8555-555555555555")
MISSING_ORG = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaf")
MISSING_WORKSPACE = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbf")
API_ROOT = Path(__file__).parents[1]
ALEMBIC_CONFIG = API_ROOT / "alembic.ini"


def _user() -> AuthenticatedUser:
    return AuthenticatedUser(USER, "user@example.com", "User", "ACTIVE", NOW, NOW)


def _organization() -> OrganizationRecord:
    return OrganizationRecord(ORG, "Organization", OrganizationStatus.ACTIVE, NOW, NOW)


def _organization_membership() -> OrganizationMembershipRecord:
    return OrganizationMembershipRecord(ORG, TARGET, OrganizationRole.MEMBER, NOW)


def _workspace() -> WorkspaceRecord:
    return WorkspaceRecord(
        WORKSPACE, ORG, "Workspace", "workspace", WorkspaceStatus.ACTIVE, NOW, NOW
    )


def _workspace_membership() -> WorkspaceMembershipRecord:
    return WorkspaceMembershipRecord(ORG, WORKSPACE, TARGET, WorkspaceRole.VIEWER, NOW)


def _service() -> MagicMock:
    service = MagicMock(spec=TenancyService)
    service.create_organization.return_value = _organization()
    service.list_organizations.return_value = Page((_organization(),), None)
    service.get_organization.return_value = _organization()
    service.list_organization_members.return_value = Page((_organization_membership(),), None)
    service.add_organization_member.return_value = _organization_membership()
    service.change_organization_role.return_value = _organization_membership()
    service.create_workspace.return_value = _workspace()
    service.list_workspaces.return_value = Page((_workspace(),), None)
    service.get_workspace.return_value = _workspace()
    service.list_workspace_members.return_value = Page((_workspace_membership(),), None)
    service.put_workspace_member.return_value = _workspace_membership()
    return service


def _client(
    service: MagicMock | None = None,
    *,
    authentication_error: Exception | None = None,
    runtime: bool = True,
) -> TestClient:
    authentication = MagicMock()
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
    application.include_router(create_tenancy_router(lambda _request: value))
    client = TestClient(application)
    client.cookies.set(SESSION_COOKIE_NAME, "A" * 43)
    return client


SUCCESS_CASES = (
    ("POST", "/v1/organizations", {"display_name": "Organization"}, 201),
    ("GET", "/v1/organizations", None, 200),
    ("GET", f"/v1/organizations/{ORG}", None, 200),
    ("GET", f"/v1/organizations/{ORG}/members", None, 200),
    (
        "POST",
        f"/v1/organizations/{ORG}/members",
        {"user_id": str(TARGET), "role": "MEMBER"},
        201,
    ),
    (
        "PATCH",
        f"/v1/organizations/{ORG}/members/{TARGET}",
        {"role": "MEMBER"},
        200,
    ),
    ("DELETE", f"/v1/organizations/{ORG}/members/{TARGET}", None, 204),
    (
        "POST",
        f"/v1/organizations/{ORG}/workspaces",
        {"display_name": "Workspace"},
        201,
    ),
    ("GET", f"/v1/organizations/{ORG}/workspaces", None, 200),
    ("GET", f"/v1/organizations/{ORG}/workspaces/{WORKSPACE}", None, 200),
    ("GET", f"/v1/organizations/{ORG}/workspaces/{WORKSPACE}/members", None, 200),
    (
        "PUT",
        f"/v1/organizations/{ORG}/workspaces/{WORKSPACE}/members/{TARGET}",
        {"role": "VIEWER"},
        200,
    ),
    (
        "DELETE",
        f"/v1/organizations/{ORG}/workspaces/{WORKSPACE}/members/{TARGET}",
        None,
        204,
    ),
)
SERVICE_METHODS = (
    "create_organization",
    "list_organizations",
    "get_organization",
    "list_organization_members",
    "add_organization_member",
    "change_organization_role",
    "remove_organization_member",
    "create_workspace",
    "list_workspaces",
    "get_workspace",
    "list_workspace_members",
    "put_workspace_member",
    "remove_workspace_member",
)
NON_LIST_CASES = tuple(
    case for index, case in enumerate(SUCCESS_CASES) if index in {0, 2, 4, 5, 6, 7, 9, 11, 12}
)
LIST_CASES = (
    ("/v1/organizations", "list_organizations"),
    (f"/v1/organizations/{ORG}/members", "list_organization_members"),
    (f"/v1/organizations/{ORG}/workspaces", "list_workspaces"),
    (
        f"/v1/organizations/{ORG}/workspaces/{WORKSPACE}/members",
        "list_workspace_members",
    ),
)


@pytest.mark.parametrize(("method", "path", "payload", "status"), SUCCESS_CASES)
def test_every_endpoint_success_has_security_headers_and_never_modifies_cookie(
    method: str, path: str, payload: dict[str, str] | None, status: int
) -> None:
    with _client() as client:
        response = client.request(method, path, json=payload)
    assert response.status_code == status, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize(("method", "path", "payload", "_status"), SUCCESS_CASES)
def test_every_endpoint_requires_a_valid_session(
    method: str, path: str, payload: dict[str, str] | None, _status: int
) -> None:
    with _client(
        authentication_error=AuthenticationRequiredError("authentication required")
    ) as client:
        response = client.request(method, path, json=payload)
    assert response.status_code == 401
    assert response.json()["code"] == "AUTHENTICATION_REQUIRED"
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize(("method", "path", "payload", "_success"), SUCCESS_CASES)
@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (AuthorizationDeniedError("authorization denied"), 403, "AUTHORIZATION_DENIED"),
        (ResourceNotFoundError("hidden"), 404, "RESOURCE_NOT_FOUND"),
        (ResourceConflictError("conflict"), 409, "RESOURCE_CONFLICT"),
        (PersistenceUnavailableError("unavailable"), 503, "SERVICE_UNAVAILABLE"),
        (PersistenceOperationError("internal"), 500, "INTERNAL_ERROR"),
    ],
)
def test_every_endpoint_uses_the_governed_error_envelope(
    method: str,
    path: str,
    payload: dict[str, str] | None,
    _success: int,
    error: Exception,
    status: int,
    code: str,
) -> None:
    service = _service()
    for name in SERVICE_METHODS:
        getattr(service, name).side_effect = error
    with _client(service) as client:
        response = client.request(method, path, json=payload)
    assert response.status_code == status
    assert response.json()["code"] == code
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (AuthorizationDeniedError("authorization denied"), 403, "AUTHORIZATION_DENIED"),
        (ResourceNotFoundError("resource not found"), 404, "RESOURCE_NOT_FOUND"),
        (ResourceConflictError("resource conflict"), 409, "RESOURCE_CONFLICT"),
        (PersistenceUnavailableError("unavailable"), 503, "SERVICE_UNAVAILABLE"),
        (PersistenceOperationError("failed"), 500, "INTERNAL_ERROR"),
        (RuntimeError("unexpected"), 500, "INTERNAL_ERROR"),
    ],
)
def test_http_error_mapping_is_static_sanitized_and_no_store(error, status, code) -> None:
    service = _service()
    service.get_organization.side_effect = error
    with _client(service) as client:
        response = client.get(f"/v1/organizations/{ORG}")
    assert response.status_code == status
    assert response.json()["code"] == code
    assert "unexpected" not in response.text
    assert response.headers["cache-control"] == "no-store"


def test_non_member_existing_and_missing_resources_have_identical_response() -> None:
    bodies = []
    for marker in ("existing but hidden", "missing"):
        service = _service()
        service.get_organization.side_effect = ResourceNotFoundError(marker)
        with _client(service) as client:
            response = client.get(f"/v1/organizations/{ORG}")
        bodies.append((response.status_code, response.content))
    assert bodies[0] == bodies[1]


@pytest.mark.parametrize(("path", "service_method"), LIST_CASES)
@pytest.mark.parametrize(
    "query",
    [
        "unexpected=value",
        "limit=1&limit=2",
        f"cursor={USER}&cursor={TARGET}",
        "Limit=1",
        f"Cursor={USER}",
        "cursor=not-a-uuid",
        f"cursor={str(ORG).upper()}",
        "limit=1.0",
        "limit=01",
        "limit=+1",
        "limit=true",
        "limit=0",
        "limit=101",
    ],
)
def test_every_list_route_rejects_invalid_query_before_its_service_method(
    path: str,
    service_method: str,
    query: str,
) -> None:
    service = _service()
    with _client(service) as client:
        response = client.get(f"{path}?{query}")
    assert response.status_code == 400
    assert response.json() == {
        "schema_version": "afos.tenancy-api-error/v1",
        "code": "INVALID_REQUEST",
        "message": "request does not match the API contract",
    }
    assert response.headers["content-type"] == "application/json"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "set-cookie" not in response.headers
    getattr(service, service_method).assert_not_called()
    for other_method in SERVICE_METHODS:
        if other_method != service_method:
            getattr(service, other_method).assert_not_called()


@pytest.mark.parametrize(("path", "service_method"), LIST_CASES)
@pytest.mark.parametrize(
    ("query", "expected_cursor", "expected_limit"),
    [
        ("", None, 50),
        ("?limit=7", None, 7),
        (f"?cursor={TARGET}", TARGET, 50),
    ],
)
def test_every_list_route_positive_control_reaches_only_its_service_method(
    path: str,
    service_method: str,
    query: str,
    expected_cursor: UUID | None,
    expected_limit: int,
) -> None:
    service = _service()
    with _client(service) as client:
        response = client.get(f"{path}{query}")
    assert response.status_code == 200
    expected = getattr(service, service_method)
    expected.assert_called_once()
    call = expected.call_args
    assert call.args[0].user_id == USER
    if service_method != "list_organizations":
        assert call.args[1] == ORG
    if service_method == "list_workspace_members":
        assert call.args[2] == WORKSPACE
    assert call.kwargs == {"after": expected_cursor, "limit": expected_limit}
    for other_method in SERVICE_METHODS:
        if other_method != service_method:
            getattr(service, other_method).assert_not_called()


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("GET", "/v1/organizations?limit=0", None),
        ("GET", "/v1/organizations?limit=101", None),
        ("GET", "/v1/organizations?limit=1&limit=2", None),
        ("GET", "/v1/organizations?offset=1", None),
        ("GET", "/v1/organizations?cursor=not-a-uuid", None),
        ("GET", "/v1/organizations/NOT-A-UUID", None),
        ("POST", "/v1/organizations", {"display_name": "ok", "extra": "no"}),
        (
            "POST",
            f"/v1/organizations/{ORG}/members",
            {"user_id": str(TARGET), "role": "SUPERADMIN"},
        ),
    ],
)
def test_validation_and_cursor_fail_closed(method: str, path: str, payload) -> None:
    with _client() as client:
        response = client.request(method, path, json=payload)
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"


@pytest.mark.parametrize(("method", "path", "payload", "_status"), NON_LIST_CASES)
def test_every_non_list_endpoint_rejects_query_parameters_without_service_invocation(
    method: str,
    path: str,
    payload: dict[str, str] | None,
    _status: int,
) -> None:
    service = _service()
    with _client(service) as client:
        response = client.request(method, f"{path}?unexpected=value", json=payload)
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"
    for name in SERVICE_METHODS:
        getattr(service, name).assert_not_called()


@pytest.mark.parametrize(
    "query",
    [
        "unexpected=1&unexpected=2",
        "Unexpected=value",
        "=value",
    ],
)
def test_non_list_query_validation_is_case_sensitive_duplicate_safe_and_fail_closed(
    query: str,
) -> None:
    service = _service()
    with _client(service) as client:
        response = client.post(f"/v1/organizations?{query}", json={"display_name": "Organization"})
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"
    service.create_organization.assert_not_called()


def test_unexpected_query_on_delete_never_returns_nominal_204_or_mutates() -> None:
    service = _service()
    with _client(service) as client:
        response = client.delete(
            f"/v1/organizations/{ORG}/members/{TARGET}?unexpected=1&unexpected=2"
        )
    assert response.status_code == 400
    service.remove_organization_member.assert_not_called()


def test_missing_runtime_is_service_unavailable_not_authentication_oracle() -> None:
    with _client(runtime=False) as client:
        response = client.get("/v1/organizations")
    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (AuthorizationDeniedError(), 403, TenancyApiErrorCode.AUTHORIZATION_DENIED),
        (ResourceNotFoundError(), 404, TenancyApiErrorCode.RESOURCE_NOT_FOUND),
        (ResourceConflictError(), 409, TenancyApiErrorCode.RESOURCE_CONFLICT),
        (PersistenceUnavailableError(), 503, TenancyApiErrorCode.SERVICE_UNAVAILABLE),
        (PersistenceOperationError(), 500, TenancyApiErrorCode.INTERNAL_ERROR),
    ],
)
def test_error_spec_mutation_sensitive_matrix(error, status, code) -> None:
    assert tenancy_error_spec(error) == (status, code)


def _postgresql_url() -> str:
    value = os.environ.get("AFOS_TEST_DATABASE_URL")
    if value is None:
        pytest.skip("AFOS_TEST_DATABASE_URL is not configured for this test runtime")
    return value


def _tenancy_state(session_factory) -> tuple[tuple[object, ...], ...]:
    with session_factory() as session:
        organizations = tuple(
            (
                row.organization_id,
                row.display_name,
                row.status,
                row.created_at,
                row.updated_at,
            )
            for row in session.scalars(select(Organization).order_by(Organization.organization_id))
        )
        organization_memberships = tuple(
            (row.organization_id, row.user_id, row.role, row.created_at)
            for row in session.scalars(
                select(OrganizationMembership).order_by(
                    OrganizationMembership.organization_id,
                    OrganizationMembership.user_id,
                )
            )
        )
        workspaces = tuple(
            (
                row.organization_id,
                row.workspace_id,
                row.display_name,
                row.normalized_name,
                row.status,
                row.created_at,
                row.updated_at,
            )
            for row in session.scalars(
                select(Workspace).order_by(Workspace.organization_id, Workspace.workspace_id)
            )
        )
        workspace_memberships = tuple(
            (row.organization_id, row.workspace_id, row.user_id, row.role, row.created_at)
            for row in session.scalars(
                select(WorkspaceMembership).order_by(
                    WorkspaceMembership.organization_id,
                    WorkspaceMembership.workspace_id,
                    WorkspaceMembership.user_id,
                )
            )
        )
    return organizations, organization_memberships, workspaces, workspace_memberships


def _hidden_error_fingerprint(response) -> tuple[object, ...]:
    return (
        response.status_code,
        response.json(),
        response.headers.get("content-type"),
        response.headers.get("cache-control"),
        response.headers.get("x-content-type-options"),
        response.headers.get("set-cookie"),
    )


def _assert_sanitized_hidden_response(response, sensitive_values: tuple[str, ...]) -> None:
    assert response.status_code == 404
    assert response.json() == {
        "schema_version": "afos.tenancy-api-error/v1",
        "code": "RESOURCE_NOT_FOUND",
        "message": "resource not found",
    }
    assert response.headers["content-type"] == "application/json"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "set-cookie" not in response.headers
    lowered = response.text.lower()
    assert not any(value.lower() in lowered for value in sensitive_values)


def test_real_postgresql_composition_authentication_tenancy_idor_matrix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = _postgresql_url()
    monkeypatch.setenv("AFOS_DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine_from_url(database_url)
    session_factory = create_session_factory(engine)
    application = create_app(
        database_environ={
            "AFOS_DATABASE_URL": database_url,
            "AFOS_SESSION_COOKIE_SECURE": "false",
        }
    )
    password = "a sufficiently long integration password"
    victim_email = "victim-idor@example.com"
    attacker_email = "attacker-idor@example.com"
    owner_email = "owner-idor@example.com"
    try:
        with TestClient(application) as client:
            registered: dict[str, UUID] = {}
            for email, display_name in (
                (victim_email, "Victim"),
                (attacker_email, "Attacker"),
                (owner_email, "Owner"),
            ):
                response = client.post(
                    "/v1/auth/register",
                    json={
                        "email": email,
                        "display_name": display_name,
                        "password": password,
                    },
                )
                assert response.status_code == 201
                registered[email] = UUID(response.json()["user_id"])
            victim_id = registered[victim_email]
            attacker_id = registered[attacker_email]
            owner_id = registered[owner_email]

            with session_factory.begin() as session:
                session.add(
                    Organization(
                        organization_id=ORG,
                        display_name="Victim organization",
                        status=OrganizationStatus.ACTIVE,
                        created_at=NOW,
                        updated_at=NOW,
                    )
                )
                session.flush()
                session.add_all(
                    [
                        OrganizationMembership(
                            organization_id=ORG,
                            user_id=owner_id,
                            role=OrganizationRole.OWNER,
                            created_at=NOW,
                        ),
                        OrganizationMembership(
                            organization_id=ORG,
                            user_id=victim_id,
                            role=OrganizationRole.MEMBER,
                            created_at=NOW,
                        ),
                    ]
                )
                session.add(
                    Workspace(
                        workspace_id=WORKSPACE,
                        organization_id=ORG,
                        display_name="Victim workspace",
                        normalized_name="victim workspace",
                        status=WorkspaceStatus.ACTIVE,
                        created_at=NOW,
                        updated_at=NOW,
                    )
                )
                session.flush()
                session.add(
                    WorkspaceMembership(
                        organization_id=ORG,
                        workspace_id=WORKSPACE,
                        user_id=victim_id,
                        role=WorkspaceRole.VIEWER,
                        created_at=NOW,
                    )
                )

            login = client.post(
                "/v1/auth/login",
                json={"email": attacker_email, "password": password},
            )
            assert login.status_code == 200
            assert SESSION_COOKIE_NAME in client.cookies
            baseline = _tenancy_state(session_factory)
            sensitive_values = (
                str(ORG),
                str(WORKSPACE),
                str(victim_id),
                victim_email,
                "session_id",
                "token",
                "digest",
                "sql",
            )
            cases = (
                ("GET", f"/v1/organizations/{ORG}", f"/v1/organizations/{MISSING_ORG}", None),
                (
                    "GET",
                    f"/v1/organizations/{ORG}/members",
                    f"/v1/organizations/{MISSING_ORG}/members",
                    None,
                ),
                (
                    "POST",
                    f"/v1/organizations/{ORG}/members",
                    f"/v1/organizations/{MISSING_ORG}/members",
                    {"user_id": str(attacker_id), "role": "MEMBER"},
                ),
                (
                    "PATCH",
                    f"/v1/organizations/{ORG}/members/{victim_id}",
                    f"/v1/organizations/{MISSING_ORG}/members/{victim_id}",
                    {"role": "ADMIN"},
                ),
                (
                    "DELETE",
                    f"/v1/organizations/{ORG}/members/{victim_id}",
                    f"/v1/organizations/{MISSING_ORG}/members/{victim_id}",
                    None,
                ),
                (
                    "POST",
                    f"/v1/organizations/{ORG}/workspaces",
                    f"/v1/organizations/{MISSING_ORG}/workspaces",
                    {"display_name": "Unauthorized workspace"},
                ),
                (
                    "GET",
                    f"/v1/organizations/{ORG}/workspaces",
                    f"/v1/organizations/{MISSING_ORG}/workspaces",
                    None,
                ),
                (
                    "GET",
                    f"/v1/organizations/{ORG}/workspaces/{WORKSPACE}",
                    f"/v1/organizations/{MISSING_ORG}/workspaces/{MISSING_WORKSPACE}",
                    None,
                ),
                (
                    "GET",
                    f"/v1/organizations/{ORG}/workspaces/{WORKSPACE}/members",
                    f"/v1/organizations/{MISSING_ORG}/workspaces/{MISSING_WORKSPACE}/members",
                    None,
                ),
                (
                    "PUT",
                    f"/v1/organizations/{ORG}/workspaces/{WORKSPACE}/members/{attacker_id}",
                    (
                        f"/v1/organizations/{MISSING_ORG}/workspaces/"
                        f"{MISSING_WORKSPACE}/members/{attacker_id}"
                    ),
                    {"role": "VIEWER"},
                ),
                (
                    "DELETE",
                    f"/v1/organizations/{ORG}/workspaces/{WORKSPACE}/members/{victim_id}",
                    (
                        f"/v1/organizations/{MISSING_ORG}/workspaces/"
                        f"{MISSING_WORKSPACE}/members/{victim_id}"
                    ),
                    None,
                ),
            )
            for method, hidden_path, missing_path, payload in cases:
                hidden = client.request(method, hidden_path, json=payload)
                missing = client.request(method, missing_path, json=payload)
                _assert_sanitized_hidden_response(hidden, sensitive_values)
                _assert_sanitized_hidden_response(missing, sensitive_values)
                assert _hidden_error_fingerprint(hidden) == _hidden_error_fingerprint(missing)
                assert _tenancy_state(session_factory) == baseline

            with session_factory.begin() as session:
                organization = session.get(Organization, ORG)
                assert organization is not None
                organization.status = OrganizationStatus.DISABLED
            disabled_organization_state = _tenancy_state(session_factory)
            hidden = client.get(f"/v1/organizations/{ORG}")
            missing = client.get(f"/v1/organizations/{MISSING_ORG}")
            _assert_sanitized_hidden_response(hidden, sensitive_values)
            assert _hidden_error_fingerprint(hidden) == _hidden_error_fingerprint(missing)
            assert _tenancy_state(session_factory) == disabled_organization_state

            with session_factory.begin() as session:
                organization = session.get(Organization, ORG)
                workspace = session.get(Workspace, WORKSPACE)
                assert organization is not None and workspace is not None
                organization.status = OrganizationStatus.ACTIVE
                workspace.status = WorkspaceStatus.DISABLED
            disabled_workspace_state = _tenancy_state(session_factory)
            hidden = client.get(f"/v1/organizations/{ORG}/workspaces/{WORKSPACE}")
            missing = client.get(f"/v1/organizations/{MISSING_ORG}/workspaces/{MISSING_WORKSPACE}")
            _assert_sanitized_hidden_response(hidden, sensitive_values)
            assert _hidden_error_fingerprint(hidden) == _hidden_error_fingerprint(missing)
            assert _tenancy_state(session_factory) == disabled_workspace_state

            for invalidation in ("revoked", "disabled", "expired"):
                with session_factory.begin() as session:
                    attacker = session.get(User, attacker_id)
                    assert attacker is not None
                    attacker.status = UserStatus.ACTIVE
                client.cookies.clear()
                login = client.post(
                    "/v1/auth/login",
                    json={"email": attacker_email, "password": password},
                )
                assert login.status_code == 200
                with session_factory.begin() as session:
                    attacker_session = session.scalar(
                        select(UserSession)
                        .where(UserSession.user_id == attacker_id)
                        .order_by(UserSession.created_at.desc())
                    )
                    assert attacker_session is not None
                    if invalidation == "revoked":
                        attacker_session.revoked_at = datetime.now(UTC)
                    elif invalidation == "disabled":
                        attacker = session.get(User, attacker_id)
                        assert attacker is not None
                        attacker.status = UserStatus.DISABLED
                    else:
                        expired_session_id = attacker_session.session_id
                        expired_session_digest = attacker_session.token_digest
                        expired_session_created_at = attacker_session.created_at
                        expired_session_expires_at = expired_session_created_at + timedelta(
                            seconds=1
                        )
                        evaluation_time = expired_session_created_at + timedelta(seconds=2)
                        assert (
                            expired_session_created_at
                            < expired_session_expires_at
                            < evaluation_time
                        )
                        attacker_session.expires_at = expired_session_expires_at
                        tenancy_runtime = getattr(application.state, "afos_tenancy_runtime", None)
                        assert tenancy_runtime is not None
                        authentication_service = tenancy_runtime.authentication_service
                        assert authentication_service is not None
                        monkeypatch.setattr(
                            authentication_service,
                            "_clock",
                            lambda evaluation_time=evaluation_time: evaluation_time,
                        )
                if invalidation == "expired":
                    with session_factory() as session:
                        expired_session = session.get(UserSession, expired_session_id)
                        assert expired_session is not None
                        assert (
                            expired_session.created_at
                            < expired_session.expires_at
                            < evaluation_time
                        )
                        expired_session_state = (
                            expired_session.created_at,
                            expired_session.expires_at,
                            expired_session.revoked_at,
                        )
                state_before_request = _tenancy_state(session_factory)
                response = client.post(
                    f"/v1/organizations/{ORG}/workspaces",
                    json={"display_name": "Never created"},
                )
                assert response.status_code == 401
                assert response.json() == {
                    "schema_version": "afos.auth-api-error/v1",
                    "code": "AUTHENTICATION_REQUIRED",
                    "message": "authentication required",
                }
                assert "set-cookie" not in response.headers
                assert _tenancy_state(session_factory) == state_before_request
                if invalidation == "expired":
                    assert not any(
                        value.lower() in response.text.lower()
                        for value in (
                            str(expired_session_id),
                            expired_session_digest,
                            client.cookies[SESSION_COOKIE_NAME],
                        )
                    )
                    with session_factory() as session:
                        expired_session = session.get(UserSession, expired_session_id)
                        assert expired_session is not None
                        assert (
                            expired_session.created_at,
                            expired_session.expires_at,
                            expired_session.revoked_at,
                        ) == expired_session_state
    finally:
        engine.dispose()
