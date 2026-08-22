"""Version 2 pre-eligibility HTTP router."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from app.api.lib.errors import SECURITY_HEADERS, ApiError, error_response
from app.api.lib.request import parse_restricted_json_object
from app.api.v2.dependencies import GovernedRegistryProvider
from app.api.v2.errors.pre_eligibility import map_error
from app.api.v2.policy import DEPRECATED, ROUTE_PREFIX
from app.api.v2.schemas.pre_eligibility import (
    GovernedPreEligibilityApiRequest,
    GovernedPreEligibilityResponse,
)
from app.services.errors import ApplicationUnavailableError, ApplicationValidationError
from app.services.pre_eligibility import execute_governed_pre_eligibility


async def _create(
    request: Request,
    response: Response,
    provider: GovernedRegistryProvider | None,
) -> GovernedPreEligibilityResponse | JSONResponse:
    if provider is None:
        return error_response(map_error(ApplicationUnavailableError()))
    try:
        text = await parse_restricted_json_object(request)
    except Exception as error:
        return error_response(map_error(error))
    try:
        envelope = GovernedPreEligibilityApiRequest.model_validate_json(text, strict=True)
    except Exception:
        return error_response(map_error(ApplicationValidationError()))
    try:
        outcome = execute_governed_pre_eligibility(envelope.snapshot, provider)
    except Exception as error:
        return error_response(map_error(error))
    response.headers.update(SECURITY_HEADERS)
    return outcome


def create_pre_eligibility_v2_router(
    provider: GovernedRegistryProvider | None = None,
) -> APIRouter:
    router = APIRouter(tags=["pre-eligibility-governed"])

    def provide_registry_provider() -> GovernedRegistryProvider | None:
        return provider

    dependency = Depends(provide_registry_provider)

    @router.post(
        f"{ROUTE_PREFIX}/pre-eligibility/dossiers",
        response_model=GovernedPreEligibilityResponse,
        summary="Build a governed pre-eligibility dossier",
        description=(
            "Uses only the governed v1 release chain and requires at least "
            "HUMAN_CONFIRMED assurance. No legacy or PROVISIONAL fallback is performed."
        ),
        deprecated=DEPRECATED,
        responses={
            400: {"model": ApiError, "description": "Invalid JSON or request contract"},
            413: {"model": ApiError, "description": "Request body exceeds the v1 limit"},
            415: {"model": ApiError, "description": "Unsupported media type"},
            500: {"model": ApiError, "description": "Internal workflow boundary failure"},
            503: {"model": ApiError, "description": "Governed capability not configured"},
        },
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/GovernedPreEligibilityApiRequest"}
                    }
                },
            }
        },
    )
    async def create(
        request: Request,
        response: Response,
        supplied: GovernedRegistryProvider | None = dependency,
    ) -> GovernedPreEligibilityResponse | JSONResponse:
        return await _create(request, response, supplied)

    return router
