import os
from collections.abc import Mapping
from pathlib import Path

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from pydantic.json_schema import models_json_schema

from app.adapters.release_registry_json_file import (
    RegistryAdapterError,
    RegistryAdapterErrorCode,
    load_governed_release_registry_json_file,
    load_release_registry_json_file,
)
from app.api.v1.auth import router as auth_router
from app.api.v1.pre_eligibility import create_pre_eligibility_router
from app.api.v1.registry_provider import StaticRegistryProvider
from app.api.v2.pre_eligibility import (
    StaticGovernedRegistryProvider,
    create_pre_eligibility_v2_router,
)
from app.models.release_registry import RulePackReleaseRegistryV0
from app.rule_packs.release_registry_governance import RulePackReleaseRegistryV1
from app.schemas.governed_pre_eligibility import GovernedPreEligibilityApiRequest
from app.schemas.pre_eligibility import PreEligibilityApiRequest
from app.schemas.system import HealthResponse

REGISTRY_PATH_ENVIRONMENT_VARIABLE = "AFOS_RULE_PACK_RELEASE_REGISTRY_PATH"
GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE = (
    "AFOS_GOVERNED_RULE_PACK_RELEASE_REGISTRY_PATH"
)
_ENVIRONMENT_VALUE_MISSING = object()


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
        None if registry is None else StaticRegistryProvider(registry)
    )
    application = FastAPI(
        title="AFOS Domain API",
        description="Deterministic services for Agentic Finance OS.",
        version="0.1.0",
    )
    application.include_router(create_pre_eligibility_router(registry_provider))
    application.include_router(auth_router)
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


def _configured_registry_path(source: Mapping[str, str], variable: str) -> Path | None:
    try:
        configured_path = source.get(variable, _ENVIRONMENT_VALUE_MISSING)
    except Exception:
        raise RegistryAdapterError(RegistryAdapterErrorCode.PATH_INVALID) from None
    if configured_path is _ENVIRONMENT_VALUE_MISSING:
        return None
    try:
        if type(configured_path) is not str:
            raise TypeError
        if not configured_path.strip() or "\x00" in configured_path:
            raise ValueError
        return Path(configured_path)
    except Exception:
        raise RegistryAdapterError(RegistryAdapterErrorCode.PATH_INVALID) from None


def create_configured_app(environ: Mapping[str, str] | None = None) -> FastAPI:
    source = os.environ if environ is None else environ
    registry_path = _configured_registry_path(source, REGISTRY_PATH_ENVIRONMENT_VARIABLE)
    governed_registry_path = _configured_registry_path(
        source, GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE
    )
    if registry_path is None and governed_registry_path is None:
        raise RegistryAdapterError(RegistryAdapterErrorCode.CONFIGURATION_MISSING)
    try:
        registry = (
            None if registry_path is None else load_release_registry_json_file(registry_path)
        )
    except RegistryAdapterError as error:
        if type(error) is RegistryAdapterError and type(error.code) is RegistryAdapterErrorCode:
            raise RegistryAdapterError(error.code) from None
        raise RegistryAdapterError(RegistryAdapterErrorCode.REGISTRY_INCOHERENT) from None
    except Exception:
        raise RegistryAdapterError(RegistryAdapterErrorCode.REGISTRY_INCOHERENT) from None
    try:
        governed_registry = (
            None
            if governed_registry_path is None
            else load_governed_release_registry_json_file(governed_registry_path)
        )
    except RegistryAdapterError as error:
        if type(error) is RegistryAdapterError and type(error.code) is RegistryAdapterErrorCode:
            raise RegistryAdapterError(error.code) from None
        raise RegistryAdapterError(RegistryAdapterErrorCode.REGISTRY_INCOHERENT) from None
    except Exception:
        raise RegistryAdapterError(RegistryAdapterErrorCode.REGISTRY_INCOHERENT) from None
    return create_app(registry=registry, governed_registry=governed_registry)


app = create_app()
