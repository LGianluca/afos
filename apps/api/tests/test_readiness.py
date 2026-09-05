from __future__ import annotations

import asyncio
import subprocess
import sys
import warnings
from pathlib import Path

import pytest
from starlette import exceptions as starlette_exceptions
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.api.lib.runtime_state import (
    AUTHENTICATION_RUNTIME_STATE_KEY,
    DATABASE_RUNTIME_STATE_KEY,
    PROJECT_RUNTIME_STATE_KEY,
)
from app.db.runtime import DatabaseRuntime
from app.main import create_app
from app.services.authentication import AuthenticationService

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

API_ROOT = Path(__file__).parents[1]
DATABASE_URL = "postgresql+psycopg://user:password@database/afos"
READINESS_HEADERS = {
    "cache-control": "no-store",
    "x-content-type-options": "nosniff",
}


class FakeRuntime:
    def __init__(
        self,
        *,
        ready: bool = False,
        initialize_error: BaseException | None = None,
        dispose_error: BaseException | None = None,
    ) -> None:
        self.ready = ready
        self.initialize_error = initialize_error
        self.dispose_error = dispose_error
        self.initialize_calls = 0
        self.probe_calls = 0
        self.dispose_calls = 0
        self.session_factory = lambda: object()

    def initialize(self, _environ=None) -> None:
        self.initialize_calls += 1
        if self.initialize_error is not None:
            raise self.initialize_error

    def is_ready(self) -> bool:
        self.probe_calls += 1
        return self.ready

    def dispose(self) -> None:
        self.dispose_calls += 1
        if self.dispose_error is not None:
            raise self.dispose_error


class FailingConnectionEngine:
    def __init__(self) -> None:
        self.connect_calls = 0
        self.dispose_calls = 0

    def connect(self):
        self.connect_calls += 1
        raise RuntimeError("postgresql://user:credential-canary@private/db")

    def dispose(self) -> None:
        self.dispose_calls += 1


def _assert_readiness(response, *, status_code: int, status: str) -> None:
    assert response.status_code == status_code
    assert response.content == f'{{"status":"{status}"}}'.encode()
    assert response.json() == {"status": status}
    for name, value in READINESS_HEADERS.items():
        assert response.headers[name] == value
    assert response.headers["content-type"] == "application/json"
    assert "postgres" not in response.text.lower()
    assert "database" not in response.text.lower()


def test_ready_is_200_static_and_probes_exactly_once_per_request() -> None:
    runtime = FakeRuntime(ready=True)
    application = create_app(database_runtime_factory=lambda: runtime)
    with TestClient(application) as client:
        _assert_readiness(client.get("/ready"), status_code=200, status="ready")
        assert runtime.initialize_calls == 1
        assert runtime.probe_calls == 1
    assert runtime.dispose_calls == 1


@pytest.mark.parametrize("database_environ", [{}, {"AFOS_DATABASE_URL": "invalid"}])
def test_ready_is_503_for_missing_or_invalid_configuration(database_environ) -> None:
    application = create_app(database_environ=database_environ)
    with TestClient(application) as client:
        _assert_readiness(client.get("/ready"), status_code=503, status="not_ready")


def test_ready_is_503_for_initialization_failure_without_leakage() -> None:
    runtime = DatabaseRuntime(
        engine_factory=lambda _url: (_ for _ in ()).throw(
            RuntimeError("postgresql://user:credential-canary@private/db")
        )
    )
    application = create_app(
        database_environ={"AFOS_DATABASE_URL": DATABASE_URL},
        database_runtime_factory=lambda: runtime,
    )
    with TestClient(application) as client:
        response = client.get("/ready")
    _assert_readiness(response, status_code=503, status="not_ready")
    assert "credential-canary" not in response.text


def test_ready_is_503_for_connection_failure_without_retry_or_leakage() -> None:
    engine = FailingConnectionEngine()
    runtime = DatabaseRuntime(
        engine_factory=lambda _url: engine,  # type: ignore[arg-type]
        session_factory_factory=lambda _engine: object(),  # type: ignore[arg-type]
    )
    application = create_app(
        database_environ={"AFOS_DATABASE_URL": DATABASE_URL},
        database_runtime_factory=lambda: runtime,
    )
    with TestClient(application) as client:
        response = client.get("/ready")
    _assert_readiness(response, status_code=503, status="not_ready")
    assert engine.connect_calls == 1
    assert engine.dispose_calls == 1
    assert "credential-canary" not in response.text


def test_app_instances_own_independent_runtime_lifecycles() -> None:
    created: list[FakeRuntime] = []

    def runtime_factory() -> FakeRuntime:
        runtime = FakeRuntime(ready=True)
        created.append(runtime)
        return runtime

    first = create_app(database_runtime_factory=runtime_factory)
    second = create_app(database_runtime_factory=runtime_factory)
    with TestClient(first) as first_client, TestClient(second) as second_client:
        assert first_client.get("/ready").status_code == 200
        assert second_client.get("/ready").status_code == 200
    assert len(created) == 2
    assert created[0] is not created[1]
    assert all(runtime.initialize_calls == 1 for runtime in created)
    assert all(runtime.probe_calls == 1 for runtime in created)
    assert all(runtime.dispose_calls == 1 for runtime in created)
    assert getattr(first.state, DATABASE_RUNTIME_STATE_KEY, None) is None
    assert getattr(second.state, DATABASE_RUNTIME_STATE_KEY, None) is None


def test_lifespan_never_overwrites_an_existing_runtime() -> None:
    application = create_app(database_runtime_factory=lambda: FakeRuntime(ready=True))
    marker = object()
    setattr(application.state, DATABASE_RUNTIME_STATE_KEY, marker)

    async def enter_lifespan() -> None:
        async with application.router.lifespan_context(application):
            pass

    with pytest.raises(RuntimeError, match="already active"):
        asyncio.run(enter_lifespan())
    assert getattr(application.state, DATABASE_RUNTIME_STATE_KEY) is marker


def test_sequential_lifespans_on_one_app_never_reuse_stale_runtime() -> None:
    created: list[FakeRuntime] = []

    def runtime_factory() -> FakeRuntime:
        runtime = FakeRuntime(ready=True)
        created.append(runtime)
        return runtime

    application = create_app(database_runtime_factory=runtime_factory)

    async def enter_lifespan() -> None:
        async with application.router.lifespan_context(application):
            assert getattr(application.state, DATABASE_RUNTIME_STATE_KEY) is created[-1]

    asyncio.run(enter_lifespan())
    asyncio.run(enter_lifespan())
    assert len(created) == 2
    assert created[0] is not created[1]
    assert all(runtime.initialize_calls == 1 for runtime in created)
    assert all(runtime.dispose_calls == 1 for runtime in created)
    assert getattr(application.state, DATABASE_RUNTIME_STATE_KEY, None) is None


def test_health_is_identical_without_configuration_or_with_database_failure() -> None:
    initialization_calls = 0

    def initialization_failure(_url: str):
        nonlocal initialization_calls
        initialization_calls += 1
        raise RuntimeError("postgresql://user:credential-canary@private/db")

    applications = (
        create_app(database_environ={}),
        create_app(
            database_environ={"AFOS_DATABASE_URL": DATABASE_URL},
            database_runtime_factory=lambda: DatabaseRuntime(engine_factory=initialization_failure),
        ),
    )
    for application in applications:
        with TestClient(application) as client:
            response = client.get("/health")
        assert response.status_code == 200
        assert response.content == (b'{"status":"ok","service":"afos-api","version":"0.1.0"}')
        assert response.headers["content-type"] == "application/json"
        assert "credential-canary" not in response.text
    assert initialization_calls == 1


def test_invalid_authentication_configuration_only_disables_readiness() -> None:
    runtime = FakeRuntime(ready=True)
    application = create_app(
        database_runtime_factory=lambda: runtime,
        authentication_environ={"AFOS_SESSION_COOKIE_SECURE": "TRUE"},
    )
    with TestClient(application) as client:
        _assert_readiness(client.get("/ready"), status_code=503, status="not_ready")
        assert client.get("/health").content == (
            b'{"status":"ok","service":"afos-api","version":"0.1.0"}'
        )
        auth = client.get("/v1/auth/me")
    assert auth.status_code == 503
    assert auth.json()["code"] == "AUTHENTICATION_UNAVAILABLE"
    assert "TRUE" not in auth.text


def test_authentication_runtime_is_per_app_and_uses_injected_cookie_policy() -> None:
    runtime = FakeRuntime(ready=True)
    application = create_app(
        database_runtime_factory=lambda: runtime,
        authentication_environ={"AFOS_SESSION_COOKIE_SECURE": "false"},
    )
    with TestClient(application):
        auth_runtime = getattr(application.state, AUTHENTICATION_RUNTIME_STATE_KEY)
        assert isinstance(auth_runtime.service, AuthenticationService)
        assert auth_runtime.cookie_secure is False
    assert getattr(application.state, AUTHENTICATION_RUNTIME_STATE_KEY, None) is None


def test_project_runtime_is_per_app_optional_and_does_not_change_readiness() -> None:
    runtime = FakeRuntime(ready=True)
    project_service = object()
    factory_calls: list[object] = []

    def project_service_factory(session_factory):
        factory_calls.append(session_factory)
        return project_service

    application = create_app(
        database_runtime_factory=lambda: runtime,
        authentication_environ={"AFOS_SESSION_COOKIE_SECURE": "false"},
        project_service_factory=project_service_factory,
    )
    with TestClient(application) as client:
        project_runtime = getattr(application.state, PROJECT_RUNTIME_STATE_KEY)
        assert project_runtime.authentication_service is not None
        assert project_runtime.service is project_service
        _assert_readiness(client.get("/ready"), status_code=200, status="ready")
    assert factory_calls == [runtime.session_factory]
    assert getattr(application.state, PROJECT_RUNTIME_STATE_KEY, None) is None


def test_composed_project_router_has_a_service_and_requires_authentication() -> None:
    runtime = FakeRuntime(ready=True)
    application = create_app(
        database_runtime_factory=lambda: runtime,
        authentication_environ={"AFOS_SESSION_COOKIE_SECURE": "false"},
    )
    path = (
        "/v1/organizations/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/"
        "workspaces/bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb/projects"
    )
    with TestClient(application) as client:
        _assert_readiness(client.get("/ready"), status_code=200, status="ready")
        response = client.get(path)
        project_runtime = getattr(application.state, PROJECT_RUNTIME_STATE_KEY)
        assert project_runtime.authentication_service is not None
        assert project_runtime.service is not None
    assert response.status_code == 401
    assert response.json() == {
        "schema_version": "afos.auth-api-error/v1",
        "code": "AUTHENTICATION_REQUIRED",
        "message": "authentication required",
    }


def test_ready_is_not_public_openapi_and_health_operation_is_unchanged() -> None:
    schema = create_app().openapi()
    assert "/ready" not in schema["paths"]
    assert schema["paths"]["/health"]["get"]["operationId"] == "health_health_get"
    assert len(schema["paths"]) == 30
    assert {
        "/health",
        "/v1/pre-eligibility/dossiers",
        "/v2/pre-eligibility/dossiers",
        "/v1/auth/register",
        "/v1/auth/login",
        "/v1/auth/logout",
        "/v1/auth/me",
    } <= set(schema["paths"])
    assert len(schema["components"]["schemas"]) == 124
    assert {
        "AuthApiError",
        "LoginRequest",
        "LoginResponse",
        "RegistrationRequest",
        "UserRead",
        "HealthResponse",
    } <= set(schema["components"]["schemas"])


@pytest.mark.parametrize("signal", [KeyboardInterrupt(), SystemExit()])
def test_lifespan_preserves_control_exception_and_cleanup_failure(
    signal: BaseException,
) -> None:
    runtime = FakeRuntime(
        initialize_error=signal,
        dispose_error=RuntimeError("sensitive-dispose-detail"),
    )
    application = create_app(database_runtime_factory=lambda: runtime)

    async def enter_lifespan() -> None:
        async with application.router.lifespan_context(application):
            pass

    with pytest.raises(type(signal)) as captured:
        asyncio.run(enter_lifespan())
    assert captured.value is signal
    assert runtime.initialize_calls == 1
    assert runtime.dispose_calls == 1
    assert getattr(signal, "__notes__", []) == ["AFOS database runtime shutdown also failed"]
    assert "sensitive" not in repr(signal.__notes__)


def test_lifespan_body_error_is_primary_when_dispose_also_fails() -> None:
    primary = RuntimeError("application-primary")
    runtime = FakeRuntime(dispose_error=RuntimeError("sensitive-dispose-detail"))
    application = create_app(database_runtime_factory=lambda: runtime)

    async def enter_lifespan() -> None:
        async with application.router.lifespan_context(application):
            raise primary

    with pytest.raises(RuntimeError) as captured:
        asyncio.run(enter_lifespan())
    assert captured.value is primary
    assert runtime.dispose_calls == 1
    assert getattr(primary, "__notes__", []) == ["AFOS database runtime shutdown also failed"]
    assert "sensitive" not in repr(primary.__notes__)
    assert getattr(application.state, DATABASE_RUNTIME_STATE_KEY, None) is None


def test_nominal_shutdown_failure_is_observable_and_runtime_state_is_removed() -> None:
    shutdown_error = RuntimeError("shutdown-primary")
    runtime = FakeRuntime(ready=True, dispose_error=shutdown_error)
    application = create_app(database_runtime_factory=lambda: runtime)

    async def enter_lifespan() -> None:
        async with application.router.lifespan_context(application):
            pass

    with pytest.raises(RuntimeError) as captured:
        asyncio.run(enter_lifespan())
    assert captured.value is shutdown_error
    assert runtime.dispose_calls == 1
    assert getattr(application.state, DATABASE_RUNTIME_STATE_KEY, None) is None


def _call_readiness_endpoint(application, runtime: FakeRuntime) -> JSONResponse:
    route = next(route for route in application.routes if getattr(route, "path", None) == "/ready")
    setattr(application.state, DATABASE_RUNTIME_STATE_KEY, runtime)
    request = Request({"type": "http", "app": application})
    try:
        return route.endpoint(request)
    finally:
        delattr(application.state, DATABASE_RUNTIME_STATE_KEY)


def test_composition_sanitizes_injected_runtime_probe_failure() -> None:
    marker = "postgresql://user:credential-canary@private/db"

    class FailingRuntime(FakeRuntime):
        def is_ready(self) -> bool:
            self.probe_calls += 1
            raise RuntimeError(marker)

    runtime = FailingRuntime()
    response = _call_readiness_endpoint(create_app(), runtime)
    assert response.status_code == 503
    assert response.body == b'{"status":"not_ready"}'
    assert marker.encode() not in response.body
    assert runtime.probe_calls == 1


@pytest.mark.parametrize("signal", [KeyboardInterrupt(), SystemExit()])
def test_composition_preserves_readiness_control_exception(signal: BaseException) -> None:
    class SignallingRuntime(FakeRuntime):
        def is_ready(self) -> bool:
            self.probe_calls += 1
            raise signal

    runtime = SignallingRuntime()
    with pytest.raises(type(signal)) as captured:
        _call_readiness_endpoint(create_app(), runtime)
    assert captured.value is signal
    assert runtime.probe_calls == 1


def test_imported_application_never_reads_database_environment_or_creates_engine() -> None:
    script = """
import os
import secrets
import sqlalchemy

class HostileEnvironment:
    def get(self, key, default=None):
        if key in {"AFOS_DATABASE_URL", "AFOS_SESSION_COOKIE_SECURE"}:
            raise AssertionError("runtime environment accessed during import")
        return default

def forbidden_engine(*args, **kwargs):
    raise AssertionError("engine created during import")

os.environ = HostileEnvironment()
sqlalchemy.create_engine = forbidden_engine
secrets.token_urlsafe = lambda *args, **kwargs: (_ for _ in ()).throw(
    AssertionError("session token generated during import")
)
import app.main
assert app.main.app is not None
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=API_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stderr
