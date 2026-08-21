"""Tenancy-specific v1 error envelope and deterministic mapping."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from fastapi.responses import JSONResponse
from pydantic import Field, model_validator

from app.api.shared.errors import SECURITY_HEADERS
from app.api.shared.request import RequestFailure, RequestFailureCode
from app.application.tenancy import (
    AuthorizationDeniedError,
    ResourceConflictError,
    ResourceNotFoundError,
    TenancyValidationError,
)
from app.models.pre_eligibility import ApplicationModel
from app.persistence.errors import (
    PersistenceConfigurationError,
    PersistenceInitializationError,
    PersistenceOperationError,
    PersistenceUnavailableError,
)

TENANCY_API_ERROR_VERSION = "afos.tenancy-api-error/v1"


class TenancyApiErrorCode(StrEnum):
    INVALID_JSON = "INVALID_JSON"
    INVALID_REQUEST = "INVALID_REQUEST"
    REQUEST_TOO_LARGE = "REQUEST_TOO_LARGE"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    AUTHORIZATION_DENIED = "AUTHORIZATION_DENIED"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    RESOURCE_CONFLICT = "RESOURCE_CONFLICT"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


TENANCY_API_ERROR_MESSAGES = {
    TenancyApiErrorCode.INVALID_JSON: "request body is not valid JSON",
    TenancyApiErrorCode.INVALID_REQUEST: "request does not match the API contract",
    TenancyApiErrorCode.REQUEST_TOO_LARGE: "request body exceeds the size limit",
    TenancyApiErrorCode.UNSUPPORTED_MEDIA_TYPE: "content type must be application/json",
    TenancyApiErrorCode.AUTHORIZATION_DENIED: "authorization denied",
    TenancyApiErrorCode.RESOURCE_NOT_FOUND: "resource not found",
    TenancyApiErrorCode.RESOURCE_CONFLICT: "resource conflicts with current state",
    TenancyApiErrorCode.SERVICE_UNAVAILABLE: "tenancy service is unavailable",
    TenancyApiErrorCode.INTERNAL_ERROR: "tenancy request did not complete",
}


class TenancyApiError(ApplicationModel):
    schema_version: Literal["afos.tenancy-api-error/v1"] = TENANCY_API_ERROR_VERSION
    code: TenancyApiErrorCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_static_message(self) -> TenancyApiError:
        if self.message != TENANCY_API_ERROR_MESSAGES[self.code]:
            raise ValueError("tenancy API error message must be static")
        return self


_REQUEST_CODES = {
    RequestFailureCode.INVALID_JSON: TenancyApiErrorCode.INVALID_JSON,
    RequestFailureCode.INVALID_REQUEST: TenancyApiErrorCode.INVALID_REQUEST,
    RequestFailureCode.REQUEST_TOO_LARGE: TenancyApiErrorCode.REQUEST_TOO_LARGE,
    RequestFailureCode.UNSUPPORTED_MEDIA_TYPE: TenancyApiErrorCode.UNSUPPORTED_MEDIA_TYPE,
}
_REQUEST_STATUS = {
    RequestFailureCode.INVALID_JSON: 400,
    RequestFailureCode.INVALID_REQUEST: 400,
    RequestFailureCode.REQUEST_TOO_LARGE: 413,
    RequestFailureCode.UNSUPPORTED_MEDIA_TYPE: 415,
}


def tenancy_error_spec(error: Exception) -> tuple[int, TenancyApiErrorCode]:
    if isinstance(error, RequestFailure):
        return _REQUEST_STATUS[error.code], _REQUEST_CODES[error.code]
    if isinstance(error, TenancyValidationError):
        return 400, TenancyApiErrorCode.INVALID_REQUEST
    if isinstance(error, AuthorizationDeniedError):
        return 403, TenancyApiErrorCode.AUTHORIZATION_DENIED
    if isinstance(error, ResourceNotFoundError):
        return 404, TenancyApiErrorCode.RESOURCE_NOT_FOUND
    if isinstance(error, ResourceConflictError):
        return 409, TenancyApiErrorCode.RESOURCE_CONFLICT
    if isinstance(
        error,
        (
            PersistenceConfigurationError,
            PersistenceInitializationError,
            PersistenceUnavailableError,
        ),
    ):
        return 503, TenancyApiErrorCode.SERVICE_UNAVAILABLE
    if isinstance(error, PersistenceOperationError):
        return 500, TenancyApiErrorCode.INTERNAL_ERROR
    return 500, TenancyApiErrorCode.INTERNAL_ERROR


def tenancy_error_response(error: Exception) -> JSONResponse:
    status_code, code = tenancy_error_spec(error)
    payload = TenancyApiError(code=code, message=TENANCY_API_ERROR_MESSAGES[code])
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(mode="json"),
        headers=SECURITY_HEADERS,
    )


__all__ = [
    "TenancyApiError",
    "TenancyApiErrorCode",
    "tenancy_error_response",
    "tenancy_error_spec",
]
