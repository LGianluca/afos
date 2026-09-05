from __future__ import annotations

import warnings
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import pytest
from fastapi import FastAPI
from starlette import exceptions as starlette_exceptions

from app.api.lib.auth_config import (
    AuthenticationConfigurationError,
    authentication_settings_from_env,
)
from app.api.v1.routers.auth import create_authentication_router
from app.api.v1.schemas.auth import LoginRequest, RegistrationRequest
from app.main import create_app
from app.persistence.errors import PersistenceOperationError, PersistenceUnavailableError
from app.services.authentication import (
    AuthenticatedUser,
    AuthenticationFailedError,
    AuthenticationRequiredError,
    LoginResult,
)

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
TOKEN = "secure-session-token-value-with-more-than-256-bits"


def _user() -> AuthenticatedUser:
    return AuthenticatedUser(
        user_id=UUID("11111111-1111-4111-8111-111111111111"),
        email="user@example.com",
        display_name="Example User",
        status="ACTIVE",
        created_at=NOW,
        updated_at=NOW,
    )


class FakeService:
    def __init__(
        self,
        *,
        register_error: BaseException | None = None,
        authenticate_error: BaseException | None = None,
        resolve_error: BaseException | None = None,
        logout_error: BaseException | None = None,
    ) -> None:
        self.logout_tokens: list[object] = []
        self.register_error = register_error
        self.authenticate_error = authenticate_error
        self.resolve_error = resolve_error
        self.logout_error = logout_error

    def register(self, email: object, display_name: object, password: object):
        if self.register_error is not None:
            raise self.register_error
        return _user()

    def authenticate(self, email: object, password: object):
        if self.authenticate_error is not None:
            raise self.authenticate_error
        if password == "incorrect password value":
            raise AuthenticationFailedError("authentication failed")
        return LoginResult(user=_user(), session_token=TOKEN)

    def resolve_current_session(self, token: object):
        if self.resolve_error is not None:
            raise self.resolve_error
        if token != TOKEN:
            raise AuthenticationRequiredError("authentication required")
        return _user()

    def logout(self, token: object) -> None:
        self.logout_tokens.append(token)
        if self.logout_error is not None:
            raise self.logout_error


@dataclass
class Runtime:
    service: FakeService
    cookie_secure: bool = True
    authorized_emails: frozenset[str] = frozenset()


def _client(
    *, secure: bool = True, service: FakeService | None = None
) -> tuple[TestClient, FakeService]:
    service = FakeService() if service is None else service
    runtime = Runtime(service=service, cookie_secure=secure)
    application = FastAPI()
    application.include_router(create_authentication_router(lambda _request: runtime))
    return TestClient(application), service


def test_register_uses_strict_parser_and_never_exposes_password() -> None:
    client, _ = _client()
    response = client.post(
        "/v1/auth/register",
        json={
            "email": "user@example.com",
            "display_name": "Example User",
            "password": "sufficiently long password",
        },
    )
    assert response.status_code == 201
    assert set(response.json()) == {
        "user_id",
        "email",
        "display_name",
        "status",
        "created_at",
        "updated_at",
    }
    assert "password" not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"

    invalid = client.post(
        "/v1/auth/register",
        content=b'{"email":"a","email":"b"}',
        headers={"content-type": "application/json"},
    )
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "INVALID_JSON"


def test_allowlist_blocks_registration_and_login_for_unauthorized_emails() -> None:
    service = FakeService()
    runtime = Runtime(service=service, authorized_emails=frozenset({"staff@example.com"}))
    application = FastAPI()
    application.include_router(create_authentication_router(lambda _request: runtime))
    client = TestClient(application)

    registration = client.post(
        "/v1/auth/register",
        json={
            "email": "external@example.com",
            "display_name": "External",
            "password": "sufficiently long password",
        },
    )
    assert registration.status_code == 401
    assert registration.json()["code"] == "AUTHENTICATION_FAILED"

    login = client.post(
        "/v1/auth/login",
        json={"email": "external@example.com", "password": "password"},
    )
    assert login.status_code == 401
    assert login.json()["code"] == "AUTHENTICATION_FAILED"


def test_login_cookie_is_httponly_secure_lax_root_and_not_in_body() -> None:
    client, _ = _client()
    response = client.post(
        "/v1/auth/login",
        json={"email": "user@example.com", "password": "valid password value"},
    )
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert "afos_session=" in cookie
    assert "HttpOnly" in cookie
    assert "Secure" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/" in cookie
    assert "Max-Age=2592000" in cookie
    assert "Domain=" not in cookie
    assert TOKEN not in response.text


def test_login_failures_and_missing_session_use_static_non_enumerating_errors() -> None:
    client, _ = _client()
    failed = client.post(
        "/v1/auth/login",
        json={"email": "user@example.com", "password": "incorrect password value"},
    )
    assert failed.status_code == 401
    assert failed.json() == {
        "schema_version": "afos.auth-api-error/v1",
        "code": "AUTHENTICATION_FAILED",
        "message": "authentication failed",
    }
    missing = client.get("/v1/auth/me")
    assert missing.status_code == 401
    assert missing.json()["code"] == "AUTHENTICATION_REQUIRED"


def test_me_and_logout_cookie_contract_are_session_safe_and_idempotent() -> None:
    client, service = _client()
    client.cookies.set("afos_session", TOKEN)
    assert client.get("/v1/auth/me").status_code == 200
    logout = client.post("/v1/auth/logout")
    assert logout.status_code == 204
    assert logout.content == b""
    cookie = logout.headers["set-cookie"]
    assert "afos_session=" in cookie and "Max-Age=0" in cookie
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie
    assert service.logout_tokens == [TOKEN]


def test_cookie_configuration_is_strict_injectable_and_fail_safe() -> None:
    assert authentication_settings_from_env({}).cookie_secure is True
    assert authentication_settings_from_env({"AFOS_SESSION_COOKIE_SECURE": "true"}).cookie_secure
    assert not authentication_settings_from_env(
        {"AFOS_SESSION_COOKIE_SECURE": "false"}
    ).cookie_secure
    for value in ("TRUE", "1", " false ", "yes"):
        with pytest.raises(AuthenticationConfigurationError):
            authentication_settings_from_env({"AFOS_SESSION_COOKIE_SECURE": value})


def test_auth_request_representations_hide_email_and_password() -> None:
    registration = RegistrationRequest(
        email="private@example.com",
        display_name="Private User",
        password="sufficiently long password",
    )
    login = LoginRequest(email="private@example.com", password="sufficiently long password")
    for representation in (repr(registration), repr(login)):
        assert "private@example.com" not in representation
        assert "sufficiently long password" not in representation


@pytest.mark.parametrize("secure", [True, False])
def test_cookie_policy_is_identical_for_creation_and_nominal_deletion(secure: bool) -> None:
    client, _ = _client(secure=secure)
    login = client.post(
        "/v1/auth/login",
        json={"email": "user@example.com", "password": "valid password value"},
    )
    created = login.headers["set-cookie"]
    assert "HttpOnly" in created
    assert "SameSite=lax" in created
    assert "Path=/" in created
    assert "Max-Age=2592000" in created
    assert "Domain=" not in created
    assert ("Secure" in created) is secure

    deleted = client.post("/v1/auth/logout").headers["set-cookie"]
    assert "HttpOnly" in deleted
    assert "SameSite=lax" in deleted
    assert "Path=/" in deleted
    assert "Max-Age=0" in deleted
    assert "expires=" in deleted.lower()
    assert "Domain=" not in deleted
    assert ("Secure" in deleted) is secure


@pytest.mark.parametrize("secure", [True, False])
def test_unavailable_auth_uses_configured_cookie_policy_for_logout(secure: bool) -> None:
    class RuntimeWithoutSessionFactory:
        def initialize(self, _environ=None) -> None:
            pass

        def is_ready(self) -> bool:
            return True

        def dispose(self) -> None:
            pass

    application = create_app(
        database_runtime_factory=RuntimeWithoutSessionFactory,
        authentication_environ={"AFOS_SESSION_COOKIE_SECURE": "true" if secure else "false"},
    )
    with TestClient(application) as client:
        response = client.post(
            "/v1/auth/logout",
            headers={"cookie": f"afos_session={TOKEN}"},
        )
    assert response.status_code == 503
    assert response.json() == {
        "schema_version": "afos.auth-api-error/v1",
        "code": "AUTHENTICATION_UNAVAILABLE",
        "message": "authentication service is unavailable",
    }
    assert TOKEN not in response.text
    cookie = response.headers["set-cookie"]
    assert "Max-Age=0" in cookie and "expires=" in cookie.lower()
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/" in cookie
    assert "Domain=" not in cookie
    assert ("Secure" in cookie) is secure


def test_login_commit_failure_never_emits_authentication_cookie() -> None:
    service = FakeService(
        authenticate_error=PersistenceOperationError("authentication persistence commit failed")
    )
    client, _ = _client(service=service)
    response = client.post(
        "/v1/auth/login",
        json={"email": "user@example.com", "password": "valid password value"},
    )
    assert response.status_code == 500
    assert response.json()["code"] == "AUTHENTICATION_INTERNAL_ERROR"
    assert "set-cookie" not in response.headers
    assert "commit" not in response.text


def test_logout_without_token_is_idempotent_and_failure_still_deletes_cookie() -> None:
    client, service = _client(secure=False)
    response = client.post("/v1/auth/logout")
    assert response.status_code == 204
    assert service.logout_tokens == [None]
    assert "Max-Age=0" in response.headers["set-cookie"]

    failing = FakeService(
        logout_error=PersistenceOperationError("authentication persistence operation failed")
    )
    failure_client, _ = _client(secure=False, service=failing)
    failure_client.cookies.set("afos_session", TOKEN)
    failure = failure_client.post("/v1/auth/logout")
    assert failure.status_code == 500
    assert failure.json()["code"] == "AUTHENTICATION_INTERNAL_ERROR"
    assert "Max-Age=0" in failure.headers["set-cookie"]
    assert "Secure" not in failure.headers["set-cookie"]
    assert TOKEN not in failure.text


@pytest.mark.parametrize(
    ("error", "expected_status", "expected_code"),
    [
        (
            PersistenceUnavailableError("private acquisition detail"),
            503,
            "AUTHENTICATION_UNAVAILABLE",
        ),
        (
            PersistenceOperationError("private operation detail"),
            500,
            "AUTHENTICATION_INTERNAL_ERROR",
        ),
    ],
)
def test_persistence_failures_map_without_leakage_or_auth_cookie(
    error: BaseException, expected_status: int, expected_code: str
) -> None:
    service = FakeService(
        register_error=error,
        authenticate_error=error,
        resolve_error=error,
    )
    client, _ = _client(service=service)
    requests = (
        client.post(
            "/v1/auth/register",
            json={
                "email": "user@example.com",
                "display_name": "Example User",
                "password": "sufficiently long password",
            },
        ),
        client.post(
            "/v1/auth/login",
            json={"email": "user@example.com", "password": "valid password value"},
        ),
        client.get("/v1/auth/me"),
    )
    for response in requests:
        assert response.status_code == expected_status
        assert response.json()["code"] == expected_code
        assert "set-cookie" not in response.headers
        assert "private" not in response.text
