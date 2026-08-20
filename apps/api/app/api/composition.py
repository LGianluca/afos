"""Composition root for the versioned AFOS HTTP application."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from typing import Protocol

from fastapi import FastAPI, Request
from fastapi.openapi.utils import get_openapi
from pydantic.json_schema import models_json_schema
from starlette.responses import JSONResponse

from app.api.v1.pre_eligibility import create_pre_eligibility_router
from app.api.v1.registry_provider import StaticRegistryProvider
from app.api.v1.schemas import PreEligibilityApiRequest
from app.api.v2.dependencies import StaticGovernedRegistryProvider
from app.api.v2.pre_eligibility import create_pre_eligibility_v2_router
from app.api.v2.schemas import GovernedPreEligibilityApiRequest
from app.models.release_registry import RulePackReleaseRegistryV0
from app.rule_packs.release_registry_governance import RulePackReleaseRegistryV1
from app.schemas.system import HealthResponse

DATABASE_RUNTIME_STATE_KEY = "afos_database_runtime"
READINESS_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


class ApplicationDatabaseRuntime(Protocol):
    """Transport-facing surface of the per-application database runtime."""

    def initialize(self, environ: Mapping[str, str] | None = None) -> None: ...

    def is_ready(self) -> bool: ...

    def dispose(self) -> None: ...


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
        ],
        ref_template="#/components/schemas/{model}",
    )
    request_schemas = generated.get("$defs")
    if not isinstance(request_schemas, dict):
        raise RuntimeError("request schema generation failed")
    components = schema.setdefault("components", {}).setdefault("schemas", {})
    components.update(request_schemas)
    application.openapi_schema = schema
    return schema


def create_app(
    registry: RulePackReleaseRegistryV0 | None = None,
    governed_registry: RulePackReleaseRegistryV1 | None = None,
    *,
    database_environ: Mapping[str, str] | None = None,
    database_runtime_factory: Callable[[], ApplicationDatabaseRuntime] | None = None,
) -> FastAPI:
    """Assemble the app, version-owned routers, dependencies, and metadata."""
    if database_runtime_factory is None:
        from app.db.runtime import DatabaseRuntime

        database_runtime_factory = DatabaseRuntime

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if getattr(application.state, DATABASE_RUNTIME_STATE_KEY, None) is not None:
            raise RuntimeError("AFOS database runtime is already active")
        runtime = database_runtime_factory()
        setattr(application.state, DATABASE_RUNTIME_STATE_KEY, runtime)
        try:
            try:
                runtime.initialize(database_environ)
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
            ready = runtime is not None and runtime.is_ready() is True
        except Exception:
            ready = False
        return JSONResponse(
            {"status": "ready" if ready else "not_ready"},
            status_code=200 if ready else 503,
            headers=READINESS_HEADERS,
        )

    return application
