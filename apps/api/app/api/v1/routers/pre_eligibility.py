"""Version 1 pre-eligibility HTTP router."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from app.api.lib.errors import SECURITY_HEADERS, ApiError, error_response
from app.api.lib.request import parse_restricted_json_object
from app.api.v1.dependencies import RegistryProvider
from app.api.v1.errors.pre_eligibility import map_error
from app.api.v1.policy import DEPRECATED, ROUTE_PREFIX
from app.api.v1.schemas.pre_eligibility import PreEligibilityApiRequest, PreEligibilityResponse
from app.services.errors import ApplicationUnavailableError, ApplicationValidationError
from app.services.pre_eligibility import execute_legacy_pre_eligibility


async def _create_pre_eligibility_dossier(
    request: Request,
    response: Response,
    registry_provider: RegistryProvider | None,
) -> PreEligibilityResponse | JSONResponse:
    if registry_provider is None:
        return error_response(map_error(ApplicationUnavailableError()))
    try:
        text = await parse_restricted_json_object(request)
    except Exception as error:
        return error_response(map_error(error))
    try:
        envelope = PreEligibilityApiRequest.model_validate_json(text, strict=True)
    except Exception:
        return error_response(map_error(ApplicationValidationError()))
    try:
        outcome = execute_legacy_pre_eligibility(envelope.snapshot, registry_provider)
    except Exception as error:
        return error_response(map_error(error))
    response.headers.update(SECURITY_HEADERS)
    return outcome


def create_pre_eligibility_router(registry_provider: RegistryProvider | None) -> APIRouter:
    router = APIRouter(tags=["pre-eligibility"])

    def provide_registry_provider() -> RegistryProvider | None:
        return registry_provider

    provider_dependency = Depends(provide_registry_provider)

    @router.post(
        f"{ROUTE_PREFIX}/pre-eligibility/dossiers",
        summary="Build a pre-eligibility dossier",
        description=(
            "Deprecated legacy endpoint. Validates a v0 case snapshot, resolves a legacy "
            "v0 executable Rule Pack exclusively "
            "from the server-controlled registry, builds the hash-bound dossier, and "
            "renders its deterministic Markdown. A structurally valid request returns "
            "HTTP 200 for COMPLETED, NOT_FOUND, and BLOCKED. Client-supplied executable "
            "Rule Packs are rejected."
        ),
        deprecated=DEPRECATED,
        response_model=PreEligibilityResponse,
        responses={
            400: {"model": ApiError, "description": "Invalid JSON or request contract"},
            413: {"model": ApiError, "description": "Request body exceeds the v0 limit"},
            415: {"model": ApiError, "description": "Unsupported media type"},
            503: {"model": ApiError, "description": "Legacy capability not configured"},
            500: {"model": ApiError, "description": "Internal workflow boundary failure"},
        },
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/PreEligibilityApiRequest"}
                    }
                },
            }
        },
    )
    async def create_pre_eligibility_dossier(
        request: Request,
        response: Response,
        supplied_provider: RegistryProvider | None = provider_dependency,
    ) -> PreEligibilityResponse | JSONResponse:
        return await _create_pre_eligibility_dossier(request, response, supplied_provider)

    return router
