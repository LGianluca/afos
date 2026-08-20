"""Transport helpers shared without coupling one API version to another."""

from __future__ import annotations

from collections.abc import Iterable

from fastapi import Request
from fastapi.responses import JSONResponse

from app.schemas.pre_eligibility import API_ERROR_MESSAGES, ApiError, ApiErrorCode

MAX_API_REQUEST_BYTES = 1_048_576
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


class DuplicateKeyError(ValueError):
    pass


def unique_object(pairs: Iterable[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKeyError
        result[key] = value
    return result


def reject_constant(_value: str) -> object:
    raise ValueError("non-finite number")


def has_supported_content_type(value: str | None) -> bool:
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


def error_response(status_code: int, code: ApiErrorCode) -> JSONResponse:
    payload = ApiError(code=code, message=API_ERROR_MESSAGES[code])
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(mode="json"),
        headers=SECURITY_HEADERS,
    )


async def bounded_body(request: Request) -> bytes | None:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_API_REQUEST_BYTES:
            return None
        body.extend(chunk)
    return bytes(body)
