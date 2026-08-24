"""Strict request-body parsing shared by compatible HTTP versions."""

from __future__ import annotations

import json
from collections.abc import Iterable
from enum import StrEnum
from uuid import UUID

from fastapi import Request

MAX_API_REQUEST_BYTES = 1_048_576


class RequestFailureCode(StrEnum):
    INVALID_JSON = "INVALID_JSON"
    INVALID_REQUEST = "INVALID_REQUEST"
    REQUEST_TOO_LARGE = "REQUEST_TOO_LARGE"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"


class RequestFailure(ValueError):
    def __init__(self, code: RequestFailureCode) -> None:
        self.code = code
        super().__init__(code.value)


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


async def _bounded_body(request: Request) -> bytes | None:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_API_REQUEST_BYTES:
            return None
        body.extend(chunk)
    return bytes(body)


async def parse_restricted_json_object(request: Request) -> str:
    if not _has_supported_content_type(request.headers.get("content-type")):
        raise RequestFailure(RequestFailureCode.UNSUPPORTED_MEDIA_TYPE)
    content_length = request.headers.get("content-length")
    if content_length is not None:
        if not content_length.isdecimal():
            raise RequestFailure(RequestFailureCode.INVALID_REQUEST)
        if int(content_length) > MAX_API_REQUEST_BYTES:
            raise RequestFailure(RequestFailureCode.REQUEST_TOO_LARGE)
    try:
        body = await _bounded_body(request)
    except Exception:
        raise RequestFailure(RequestFailureCode.INVALID_REQUEST) from None
    if body is None:
        raise RequestFailure(RequestFailureCode.REQUEST_TOO_LARGE)
    try:
        text = body.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise RequestFailure(RequestFailureCode.INVALID_JSON) from None
    if not text or text.startswith("\ufeff"):
        raise RequestFailure(RequestFailureCode.INVALID_JSON)
    try:
        parsed = json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError, TypeError):
        raise RequestFailure(RequestFailureCode.INVALID_JSON) from None
    except Exception:
        raise RequestFailure(RequestFailureCode.INVALID_JSON) from None
    if type(parsed) is not dict:
        raise RequestFailure(RequestFailureCode.INVALID_JSON)
    return text


def parse_canonical_uuid(value: str) -> UUID:
    try:
        parsed = UUID(value)
    except (ValueError, TypeError, AttributeError):
        raise RequestFailure(RequestFailureCode.INVALID_REQUEST) from None
    if str(parsed) != value:
        raise RequestFailure(RequestFailureCode.INVALID_REQUEST)
    return parsed


def require_no_query(request: Request) -> None:
    if request.query_params:
        raise RequestFailure(RequestFailureCode.INVALID_REQUEST)
