"""Version-neutral HTTP error representation and response rendering."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from fastapi.responses import JSONResponse
from pydantic import Field, model_validator

from app.models.pre_eligibility import ApplicationModel

API_ERROR_VERSION = "afos.api-error/v0"
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


class ApiErrorCode(StrEnum):
    INVALID_JSON = "INVALID_JSON"
    INVALID_REQUEST = "INVALID_REQUEST"
    REQUEST_TOO_LARGE = "REQUEST_TOO_LARGE"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


API_ERROR_MESSAGES = {
    ApiErrorCode.INVALID_JSON: "request body is not valid JSON",
    ApiErrorCode.INVALID_REQUEST: "request does not match the API contract",
    ApiErrorCode.REQUEST_TOO_LARGE: "request body exceeds the size limit",
    ApiErrorCode.UNSUPPORTED_MEDIA_TYPE: "content type must be application/json",
    ApiErrorCode.SERVICE_UNAVAILABLE: "pre-eligibility service is unavailable",
    ApiErrorCode.INTERNAL_ERROR: "pre-eligibility request processing did not complete",
}


class ApiError(ApplicationModel):
    schema_version: Literal["afos.api-error/v0"] = API_ERROR_VERSION
    code: ApiErrorCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_static_message(self) -> ApiError:
        if self.message != API_ERROR_MESSAGES[self.code]:
            raise ValueError("API error message must be static")
        return self


@dataclass(frozen=True, slots=True)
class HttpErrorSpec:
    status_code: int
    code: ApiErrorCode


def error_response(spec: HttpErrorSpec) -> JSONResponse:
    payload = ApiError(code=spec.code, message=API_ERROR_MESSAGES[spec.code])
    return JSONResponse(
        status_code=spec.status_code,
        content=payload.model_dump(mode="json"),
        headers=SECURITY_HEADERS,
    )
