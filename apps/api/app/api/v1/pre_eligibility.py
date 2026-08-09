from __future__ import annotations

import json
from collections.abc import Iterable

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from app.api.v1.registry_provider import (
    RegistryProvider,
    load_server_controlled_registry,
)
from app.models.registry_backed_pre_eligibility import (
    RegistryBackedPreEligibilityOutcome,
)
from app.schemas.pre_eligibility import (
    API_ERROR_MESSAGES,
    ApiError,
    ApiErrorCode,
    PreEligibilityApiRequest,
)
from app.workflows.registry_backed_pre_eligibility import (
    execute_registry_backed_pre_eligibility_workflow,
)

MAX_API_REQUEST_BYTES = 1_048_576
_SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


class _DuplicateKeyError(ValueError):
    pass


def _unique_object(pairs: Iterable[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKeyError
        result[key] = value
    return result


def _reject_constant(_value: str) -> object:
    raise ValueError("non-finite number")


def _has_supported_content_type(value: str | None) -> bool:
    if value is None:
        return False
    parts = [part.strip() for part in value.split(";")]
    if parts[0].lower() != "application/json":
        return False
    if len(parts) == 1:
        return True
    if len(parts) != 2 or "=" not in parts[1]:
        return False
    name, charset = (part.strip().lower() for part in parts[1].split("=", 1))
    return name == "charset" and charset.strip('"') == "utf-8"


def _error(status_code: int, code: ApiErrorCode) -> JSONResponse:
    payload = ApiError(code=code, message=API_ERROR_MESSAGES[code])
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(mode="json"),
        headers=_SECURITY_HEADERS,
    )


async def _bounded_body(request: Request) -> bytes | None:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_API_REQUEST_BYTES:
            return None
        body.extend(chunk)
    return bytes(body)


async def _create_pre_eligibility_dossier(
    request: Request,
    response: Response,
    registry_provider: RegistryProvider | None,
) -> RegistryBackedPreEligibilityOutcome | JSONResponse:
    if registry_provider is None:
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
        parsed = json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError, TypeError):
        return _error(400, ApiErrorCode.INVALID_JSON)
    except Exception:
        return _error(400, ApiErrorCode.INVALID_JSON)
    if type(parsed) is not dict:
        return _error(400, ApiErrorCode.INVALID_JSON)
    try:
        envelope = PreEligibilityApiRequest.model_validate_json(text, strict=True)
    except Exception:
        return _error(400, ApiErrorCode.INVALID_REQUEST)

    try:
        registry = load_server_controlled_registry(registry_provider)
        raw_outcome = execute_registry_backed_pre_eligibility_workflow(envelope.snapshot, registry)
        if type(raw_outcome) is not RegistryBackedPreEligibilityOutcome:
            raise TypeError("unsupported workflow outcome")
        outcome = RegistryBackedPreEligibilityOutcome.model_validate_json(
            RegistryBackedPreEligibilityOutcome.model_dump_json(raw_outcome)
        )
    except Exception:
        return _error(500, ApiErrorCode.INTERNAL_ERROR)
    response.headers.update(_SECURITY_HEADERS)
    return outcome


def create_pre_eligibility_router(registry_provider: RegistryProvider | None) -> APIRouter:
    router = APIRouter(tags=["pre-eligibility"])

    def provide_registry_provider() -> RegistryProvider | None:
        return registry_provider

    provider_dependency = Depends(provide_registry_provider)

    @router.post(
        "/v1/pre-eligibility/dossiers",
        summary="Build a pre-eligibility dossier",
        description=(
            "Deprecated legacy endpoint. Validates a v0 case snapshot, resolves a legacy "
            "v0 executable Rule Pack exclusively "
            "from the server-controlled registry, builds the hash-bound dossier, and "
            "renders its deterministic Markdown. A structurally valid request returns "
            "HTTP 200 for COMPLETED, NOT_FOUND, and BLOCKED. Client-supplied executable "
            "Rule Packs are rejected."
        ),
        deprecated=True,
        response_model=RegistryBackedPreEligibilityOutcome,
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
    ) -> RegistryBackedPreEligibilityOutcome | JSONResponse:
        return await _create_pre_eligibility_dossier(request, response, supplied_provider)

    return router
