"""Composition root for the versioned AFOS HTTP application."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from pydantic.json_schema import models_json_schema

from app.api.v1.pre_eligibility import create_pre_eligibility_router
from app.api.v1.registry_provider import StaticRegistryProvider
from app.api.v1.schemas import PreEligibilityApiRequest
from app.api.v2.dependencies import StaticGovernedRegistryProvider
from app.api.v2.pre_eligibility import create_pre_eligibility_v2_router
from app.api.v2.schemas import GovernedPreEligibilityApiRequest
from app.models.release_registry import RulePackReleaseRegistryV0
from app.rule_packs.release_registry_governance import RulePackReleaseRegistryV1
from app.schemas.system import HealthResponse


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
) -> FastAPI:
    """Assemble the app, version-owned routers, dependencies, and metadata."""
    legacy_provider = None if registry is None else StaticRegistryProvider(registry)
    governed_provider = (
        None if governed_registry is None else StaticGovernedRegistryProvider(governed_registry)
    )
    application = FastAPI(
        title="AFOS Domain API",
        description="Deterministic services for Agentic Finance OS.",
        version="0.1.0",
    )
    application.include_router(create_pre_eligibility_router(legacy_provider))
    application.include_router(create_pre_eligibility_v2_router(governed_provider))

    def application_openapi() -> dict[str, object]:
        return _openapi_schema(application)

    application.openapi = application_openapi

    @application.get("/health", response_model=HealthResponse, tags=["system"])
    def health() -> HealthResponse:
        return HealthResponse(status="ok", service="afos-api", version="0.1.0")

    return application
