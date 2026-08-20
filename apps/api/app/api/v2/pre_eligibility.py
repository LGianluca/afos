from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import APIRouter, Depends, Request, Response

from app.api.pre_eligibility_http import (
    MAX_API_REQUEST_BYTES,
)
from app.api.pre_eligibility_http import (
    bounded_body as _bounded_body,
)
from app.api.pre_eligibility_http import (
    error_response as _error,
)
from app.api.pre_eligibility_http import (
    has_supported_content_type as _has_supported_content_type,
)
from app.api.pre_eligibility_http import (
    reject_constant as _reject_constant,
)
from app.api.pre_eligibility_http import (
    unique_object as _unique_object,
)
from app.rule_packs.release_registry_governance import (
    RulePackReleaseRegistryV1,
    load_server_controlled_governed_registry,
)
from app.schemas.pre_eligibility import ApiError, ApiErrorCode
from app.workflows.governed_pre_eligibility import (
    GovernedPreEligibilityApiRequest,
    GovernedPreEligibilityOutcome,
    execute_governed_pre_eligibility_workflow,
)

GovernedRegistryProvider = Callable[[], RulePackReleaseRegistryV1 | None]


@dataclass(frozen=True, slots=True)
class StaticGovernedRegistryProvider:
    registry: RulePackReleaseRegistryV1

    def __post_init__(self):
        object.__setattr__(
            self, "registry", load_server_controlled_governed_registry(self.registry)
        )

    def __call__(self):
        return self.registry


async def _create(
    request: Request,
    response: Response,
    provider: GovernedRegistryProvider | None,
):
    if provider is None:
        return _error(503, ApiErrorCode.SERVICE_UNAVAILABLE)
    if not _has_supported_content_type(request.headers.get("content-type")):
        return _error(415, ApiErrorCode.UNSUPPORTED_MEDIA_TYPE)
    content_length = request.headers.get("content-length")
    if content_length is not None:
        if not content_length.isdecimal():
            return _error(400, ApiErrorCode.INVALID_REQUEST)
        if int(content_length) > MAX_API_REQUEST_BYTES:
            return _error(413, ApiErrorCode.REQUEST_TOO_LARGE)
    try:
        body = await _bounded_body(request)
    except Exception:
        return _error(400, ApiErrorCode.INVALID_REQUEST)
    if body is None:
        return _error(413, ApiErrorCode.REQUEST_TOO_LARGE)
    try:
        text = body.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return _error(400, ApiErrorCode.INVALID_JSON)
    if not text or text.startswith("\ufeff"):
        return _error(400, ApiErrorCode.INVALID_JSON)
    try:
        parsed = json.loads(text, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError, TypeError):
        return _error(400, ApiErrorCode.INVALID_JSON)
    except Exception:
        return _error(400, ApiErrorCode.INVALID_JSON)
    if type(parsed) is not dict:
        return _error(400, ApiErrorCode.INVALID_JSON)
    try:
        envelope = GovernedPreEligibilityApiRequest.model_validate_json(text, strict=True)
    except Exception:
        return _error(400, ApiErrorCode.INVALID_REQUEST)
    try:
        supplied = provider()
        registry = load_server_controlled_governed_registry(supplied)
        outcome = execute_governed_pre_eligibility_workflow(envelope.snapshot, registry)
        outcome = GovernedPreEligibilityOutcome.model_validate_json(outcome.model_dump_json())
    except Exception:
        return _error(500, ApiErrorCode.INTERNAL_ERROR)
    response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
    return outcome


def create_pre_eligibility_v2_router(provider: GovernedRegistryProvider | None = None) -> APIRouter:
    router = APIRouter(tags=["pre-eligibility-governed"])

    def provide_registry_provider() -> GovernedRegistryProvider | None:
        return provider

    dependency = Depends(provide_registry_provider)

    @router.post(
        "/v2/pre-eligibility/dossiers",
        response_model=GovernedPreEligibilityOutcome,
        summary="Build a governed pre-eligibility dossier",
        description=(
            "Uses only the governed v1 release chain and requires at least "
            "HUMAN_CONFIRMED assurance. No legacy or PROVISIONAL fallback is performed."
        ),
        deprecated=False,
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
    async def create(request: Request, response: Response, supplied=dependency):
        return await _create(request, response, supplied)

    return router
