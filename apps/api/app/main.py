import os
from collections.abc import Mapping
from pathlib import Path

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from pydantic.json_schema import models_json_schema

from afos_api.adapters.release_registry_json_file import (
    RegistryAdapterError,
    RegistryAdapterErrorCode,
    load_governed_release_registry_json_file,
    load_release_registry_json_file,
)
from afos_api.application.governed_pre_eligibility import GovernedPreEligibilityApiRequest
from afos_api.application.pre_eligibility_models import PreEligibilityApiRequest
from afos_api.routes.pre_eligibility import create_pre_eligibility_router
from afos_api.routes.pre_eligibility_v2 import (
    StaticGovernedRegistryProvider,
    create_pre_eligibility_v2_router,
)
from afos_api.routes.registry_provider import (
    StaticRegistryProvider,
    get_rule_pack_release_registry_provider,
)
from afos_api.rule_packs.release_registry_governance import RulePackReleaseRegistryV1
from afos_api.rule_packs.release_registry_models import RulePackReleaseRegistryV0
from afos_api.schemas import HealthResponse

REGISTRY_PATH_ENVIRONMENT_VARIABLE = "AFOS_RULE_PACK_RELEASE_REGISTRY_PATH"
GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE = (
    "AFOS_GOVERNED_RULE_PACK_RELEASE_REGISTRY_PATH"
)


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
    registry_provider = (
        get_rule_pack_release_registry_provider()
        if registry is None
        else StaticRegistryProvider(registry)
    )
    application = FastAPI(
        title="AFOS Domain API",
        description="Deterministic services for Agentic Finance OS.",
        version="0.1.0",
    )
    application.include_router(create_pre_eligibility_router(registry_provider))
    governed_provider = (
        None if governed_registry is None else StaticGovernedRegistryProvider(governed_registry)
    )
    application.include_router(create_pre_eligibility_v2_router(governed_provider))

    def application_openapi() -> dict[str, object]:
        return _openapi_schema(application)

    application.openapi = application_openapi

    @application.get("/health", response_model=HealthResponse, tags=["system"])
    def health() -> HealthResponse:
        return HealthResponse(status="ok", service="afos-api", version="0.1.0")

    return application


def create_configured_app(environ: Mapping[str, str] | None = None) -> FastAPI:
    source = os.environ if environ is None else environ
    try:
        configured_path = source.get(REGISTRY_PATH_ENVIRONMENT_VARIABLE)
    except Exception:
        raise RegistryAdapterError(RegistryAdapterErrorCode.PATH_INVALID) from None
    if configured_path is None:
        raise RegistryAdapterError(RegistryAdapterErrorCode.CONFIGURATION_MISSING)
    try:
        if type(configured_path) is not str:
            raise TypeError
        if not configured_path.strip() or "\x00" in configured_path:
            raise ValueError
        path = Path(configured_path)
    except Exception:
        raise RegistryAdapterError(RegistryAdapterErrorCode.PATH_INVALID) from None
    registry = load_release_registry_json_file(path)
    try:
        governed_configured_path = (
            source.get(GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE)
            if any(
                key == GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE
                for key in source
            )
            else None
        )
    except Exception:
        raise RegistryAdapterError(RegistryAdapterErrorCode.PATH_INVALID) from None
    governed_registry = None
    if governed_configured_path is not None:
        try:
            if type(governed_configured_path) is not str:
                raise TypeError
            if not governed_configured_path.strip() or "\x00" in governed_configured_path:
                raise ValueError
            governed_path = Path(governed_configured_path)
        except Exception:
            raise RegistryAdapterError(RegistryAdapterErrorCode.PATH_INVALID) from None
        governed_registry = load_governed_release_registry_json_file(governed_path)
    return create_app(registry=registry, governed_registry=governed_registry)


app = create_app()
