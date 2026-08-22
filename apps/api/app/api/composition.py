"""Composition root for the versioned AFOS HTTP application."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Protocol

from fastapi import FastAPI, Request
from fastapi.openapi.utils import get_openapi
from pydantic.json_schema import models_json_schema
from starlette.responses import JSONResponse

from app.api.v1.routers.auth import create_authentication_router
from app.api.v1.schemas.auth import LoginRequest, RegistrationRequest
from app.api.v1.pre_eligibility import create_pre_eligibility_router
from app.api.v1.schemas.project import CreateProjectRequest, UpdateProjectRequest
from app.api.v1.routers.project import create_project_router
from app.api.v1.routers.registry_provider import StaticRegistryProvider
from app.api.v1.routers.intake import create_intake_router
from app.api.v1.schemas import PreEligibilityApiRequest
from app.api.v1.schemas.intake import (
    CreateDossierRequest,
    RegisterDocumentRequest,
    UpdateDossierRequest,
)
from app.api.v1.routers.tenancy import create_tenancy_router
from app.api.v1.schemas.tenancy import (
    AddOrganizationMemberRequest,
    ChangeOrganizationRoleRequest,
    CreateOrganizationRequest,
    CreateWorkspaceRequest,
    PutWorkspaceMemberRequest,
)
from app.api.v2.dependencies import StaticGovernedRegistryProvider
from app.api.v2.pre_eligibility import create_pre_eligibility_v2_router
from app.api.v2.schemas import GovernedPreEligibilityApiRequest
from app.models.release_registry import RulePackReleaseRegistryV0
from app.api.rule_packs.release_registry_governance import RulePackReleaseRegistryV1
from app.schemas.system import HealthResponse

DATABASE_RUNTIME_STATE_KEY = "afos_database_runtime"
AUTHENTICATION_RUNTIME_STATE_KEY = "afos_authentication_runtime"
TENANCY_RUNTIME_STATE_KEY = "afos_tenancy_runtime"
PROJECT_RUNTIME_STATE_KEY = "afos_project_runtime"
INTAKE_RUNTIME_STATE_KEY = "afos_intake_runtime"
READINESS_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


class ApplicationDatabaseRuntime(Protocol):
    """Transport-facing surface of the per-application database runtime."""

    def initialize(self, environ: Mapping[str, str] | None = None) -> None: ...

    def is_ready(self) -> bool: ...

    def dispose(self) -> None: ...


@dataclass(frozen=True, slots=True)
class ApplicationAuthenticationRuntime:
    service: object | None
    cookie_secure: bool


@dataclass(frozen=True, slots=True)
class ApplicationTenancyRuntime:
    authentication_service: object | None
    service: object | None


@dataclass(frozen=True, slots=True)
class ApplicationProjectRuntime:
    authentication_service: object | None
    service: object | None


@dataclass(frozen=True, slots=True)
class ApplicationIntakeRuntime:
    authentication_service: object | None
    service: object | None


def _openapi_schema(application: FastAPI) -> dict[str, object]:
    if application.openapi_schema is not None:
        return application.openapi_schema
    schema = get_openapi(
        title=application.title,
        version=application.version,
        description=application.description,
        routes=application.routes,
    )
    _, generated = models_json_schema(
        [
            (PreEligibilityApiRequest, "validation"),
            (GovernedPreEligibilityApiRequest, "validation"),
            (RegistrationRequest, "validation"),
            (LoginRequest, "validation"),
            (CreateOrganizationRequest, "validation"),
            (AddOrganizationMemberRequest, "validation"),
            (ChangeOrganizationRoleRequest, "validation"),
            (CreateWorkspaceRequest, "validation"),
            (PutWorkspaceMemberRequest, "validation"),
            (CreateProjectRequest, "validation"),
            (UpdateProjectRequest, "validation"),
            (CreateDossierRequest, "validation"),
            (UpdateDossierRequest, "validation"),
            (RegisterDocumentRequest, "validation"),
        ],
        ref_template="#/components/schemas/{model}",
    )
    request_schemas = generated.get("$defs")
    if not isinstance(request_schemas, dict):
        raise RuntimeError("request schema generation failed")
    components = schema.setdefault("components", {}).setdefault("schemas", {})
    components.update(request_schemas)
    for path, operations in schema.get("paths", {}).items():
        if not path.startswith("/v1/organizations"):
            continue
        for operation in operations.values():
            if isinstance(operation, dict):
                responses = operation.get("responses")
                if isinstance(responses, dict):
                    responses.pop("422", None)
    application.openapi_schema = schema
    return schema


def create_app(
    registry: RulePackReleaseRegistryV0 | None = None,
    governed_registry: RulePackReleaseRegistryV1 | None = None,
    *,
    database_environ: Mapping[str, str] | None = None,
    authentication_environ: Mapping[str, str] | None = None,
    database_runtime_factory: Callable[[], ApplicationDatabaseRuntime] | None = None,
    project_service_factory: Callable[[object], object] | None = None,
    intake_service_factory: Callable[[object], object] | None = None,
) -> FastAPI:
    """Assemble the app, version-owned routers, dependencies, and metadata."""
    if database_runtime_factory is None:
        from app.db.runtime import DatabaseRuntime

        database_runtime_factory = DatabaseRuntime

    if project_service_factory is None:
        from app.db.projects import create_project_service

        project_service_factory = create_project_service

    if intake_service_factory is None:
        from app.db.intake import create_intake_service

        intake_service_factory = create_intake_service

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if getattr(application.state, DATABASE_RUNTIME_STATE_KEY, None) is not None:
            raise RuntimeError("AFOS database runtime is already active")
        runtime = database_runtime_factory()
        setattr(application.state, DATABASE_RUNTIME_STATE_KEY, runtime)
        authentication_runtime = None
        tenancy_runtime = None
        project_runtime = ApplicationProjectRuntime(
            authentication_service=None,
            service=None,
        )
        intake_runtime = ApplicationIntakeRuntime(
            authentication_service=None,
            service=None,
        )
        try:
            try:
                runtime.initialize(database_environ)
                from app.api.lib.auth_config import authentication_settings_from_env

                try:
                    settings = authentication_settings_from_env(
                        database_environ
                        if authentication_environ is None
                        else authentication_environ
                    )
                except Exception:
                    authentication_runtime = None
                else:
                    service = None
                    session_factory = getattr(runtime, "session_factory", None)
                    if callable(session_factory):
                        try:
                            from app.services.authentication import AuthenticationService
                            from app.db.auth import create_authentication_transaction_factory

                            service = AuthenticationService(
                                create_authentication_transaction_factory(session_factory)
                            )
                        except Exception:
                            service = None
                    authentication_runtime = ApplicationAuthenticationRuntime(
                        service=service,
                        cookie_secure=settings.cookie_secure,
                    )
                    tenancy_service = None
                    if service is not None and callable(session_factory):
                        try:
                            from app.services.tenancy import TenancyService
                            from app.db.tenancy import create_tenancy_transaction_factory

                            tenancy_service = TenancyService(
                                create_tenancy_transaction_factory(session_factory)
                            )
                        except Exception:
                            tenancy_service = None
                    tenancy_runtime = ApplicationTenancyRuntime(
                        authentication_service=service,
                        service=tenancy_service,
                    )
                    project_service = None
                    if (
                        service is not None
                        and callable(session_factory)
                        and project_service_factory is not None
                    ):
                        try:
                            project_service = project_service_factory(session_factory)
                        except Exception:
                            project_service = None
                    project_runtime = ApplicationProjectRuntime(
                        authentication_service=service,
                        service=project_service,
                    )
                    intake_service = None
                    if service is not None and callable(session_factory):
                        try:
                            intake_service = intake_service_factory(session_factory)
                        except Exception:
                            intake_service = None
                    intake_runtime = ApplicationIntakeRuntime(
                        authentication_service=service,
                        service=intake_service,
                    )
                setattr(
                    application.state,
                    AUTHENTICATION_RUNTIME_STATE_KEY,
                    authentication_runtime,
                )
                setattr(application.state, TENANCY_RUNTIME_STATE_KEY, tenancy_runtime)
                setattr(application.state, PROJECT_RUNTIME_STATE_KEY, project_runtime)
                setattr(application.state, INTAKE_RUNTIME_STATE_KEY, intake_runtime)
                yield
            except BaseException as error:
                try:
                    runtime.dispose()
                except BaseException:
                    BaseException.add_note(error, "AFOS database runtime shutdown also failed")
                raise
            else:
                runtime.dispose()
        finally:
            if getattr(application.state, DATABASE_RUNTIME_STATE_KEY, None) is runtime:
                delattr(application.state, DATABASE_RUNTIME_STATE_KEY)
            if hasattr(application.state, AUTHENTICATION_RUNTIME_STATE_KEY):
                delattr(application.state, AUTHENTICATION_RUNTIME_STATE_KEY)
            if hasattr(application.state, TENANCY_RUNTIME_STATE_KEY):
                delattr(application.state, TENANCY_RUNTIME_STATE_KEY)
            if hasattr(application.state, PROJECT_RUNTIME_STATE_KEY):
                delattr(application.state, PROJECT_RUNTIME_STATE_KEY)
            if hasattr(application.state, INTAKE_RUNTIME_STATE_KEY):
                delattr(application.state, INTAKE_RUNTIME_STATE_KEY)

    legacy_provider = None if registry is None else StaticRegistryProvider(registry)
    governed_provider = (
        None if governed_registry is None else StaticGovernedRegistryProvider(governed_registry)
    )
    application = FastAPI(
        title="AFOS Domain API",
        description="Deterministic services for Agentic Finance OS.",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.include_router(create_pre_eligibility_router(legacy_provider))
    application.include_router(create_pre_eligibility_v2_router(governed_provider))

    def authentication_runtime_provider(request: Request):
        return getattr(request.app.state, AUTHENTICATION_RUNTIME_STATE_KEY, None)

    application.include_router(create_authentication_router(authentication_runtime_provider))

    def tenancy_runtime_provider(request: Request):
        return getattr(request.app.state, TENANCY_RUNTIME_STATE_KEY, None)

    application.include_router(create_tenancy_router(tenancy_runtime_provider))

    def project_runtime_provider(request: Request):
        return getattr(request.app.state, PROJECT_RUNTIME_STATE_KEY, None)

    application.include_router(create_project_router(project_runtime_provider))

    def intake_runtime_provider(request: Request):
        return getattr(request.app.state, INTAKE_RUNTIME_STATE_KEY, None)

    application.include_router(create_intake_router(intake_runtime_provider))

    def application_openapi() -> dict[str, object]:
        return _openapi_schema(application)

    application.openapi = application_openapi

    @application.get("/health", response_model=HealthResponse, tags=["system"])
    def health() -> HealthResponse:
        return HealthResponse(status="ok", service="afos-api", version="0.1.0")

    @application.get("/ready", include_in_schema=False)
    def readiness(request: Request) -> JSONResponse:
        runtime = getattr(request.app.state, DATABASE_RUNTIME_STATE_KEY, None)
        try:
            auth_runtime = getattr(request.app.state, AUTHENTICATION_RUNTIME_STATE_KEY, None)
            tenancy_runtime = getattr(request.app.state, TENANCY_RUNTIME_STATE_KEY, None)
            project_runtime = getattr(request.app.state, PROJECT_RUNTIME_STATE_KEY, None)
            intake_runtime = getattr(request.app.state, INTAKE_RUNTIME_STATE_KEY, None)
            ready = (
                runtime is not None
                and runtime.is_ready() is True
                and auth_runtime is not None
                and auth_runtime.service is not None
                and tenancy_runtime is not None
                and tenancy_runtime.service is not None
                and project_runtime is not None
                and project_runtime.authentication_service is not None
                and project_runtime.service is not None
                and intake_runtime is not None
                and intake_runtime.authentication_service is not None
                and intake_runtime.service is not None
            )
        except Exception:
            ready = False
        return JSONResponse(
            {"status": "ready" if ready else "not_ready"},
            status_code=200 if ready else 503,
            headers=READINESS_HEADERS,
        )

    return application
