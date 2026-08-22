"""Authentication-specific v1 error envelope and deterministic mapping."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from fastapi.responses import JSONResponse
from pydantic import Field, model_validator

from app.api.shared.errors import SECURITY_HEADERS
from app.api.shared.request import RequestFailure, RequestFailureCode
from app.application.authentication import (
    AuthenticationFailedError,
    AuthenticationRequiredError,
    AuthenticationValidationError,
    RegistrationConflictError,
)
from app.models.pre_eligibility import ApplicationModel
from app.persistence.errors import (
    PersistenceConfigurationError,
    PersistenceInitializationError,
    PersistenceOperationError,
    PersistenceUnavailableError,
)

AUTH_API_ERROR_VERSION = "afos.auth-api-error/v1"


class AuthApiErrorCode(StrEnum):
    INVALID_JSON = "INVALID_JSON"
    INVALID_REQUEST = "INVALID_REQUEST"
    REQUEST_TOO_LARGE = "REQUEST_TOO_LARGE"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    AUTHENTICATION_FAILED = "AUTHENTICATION_FAILED"
    AUTHENTICATION_REQUIRED = "AUTHENTICATION_REQUIRED"
    REGISTRATION_CONFLICT = "REGISTRATION_CONFLICT"
    AUTHENTICATION_UNAVAILABLE = "AUTHENTICATION_UNAVAILABLE"
    AUTHENTICATION_INTERNAL_ERROR = "AUTHENTICATION_INTERNAL_ERROR"


AUTH_API_ERROR_MESSAGES = {
    AuthApiErrorCode.INVALID_JSON: "request body is not valid JSON",
    AuthApiErrorCode.INVALID_REQUEST: "request does not match the API contract",
    AuthApiErrorCode.REQUEST_TOO_LARGE: "request body exceeds the size limit",
    AuthApiErrorCode.UNSUPPORTED_MEDIA_TYPE: "content type must be application/json",
    AuthApiErrorCode.AUTHENTICATION_FAILED: "authentication failed",
    AuthApiErrorCode.AUTHENTICATION_REQUIRED: "authentication required",
    AuthApiErrorCode.REGISTRATION_CONFLICT: "registration could not be completed",
    AuthApiErrorCode.AUTHENTICATION_UNAVAILABLE: "authentication service is unavailable",
    AuthApiErrorCode.AUTHENTICATION_INTERNAL_ERROR: "authentication request did not complete",
}


class AuthApiError(ApplicationModel):
    schema_version: Literal["afos.auth-api-error/v1"] = AUTH_API_ERROR_VERSION
    code: AuthApiErrorCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_static_message(self) -> AuthApiError:
        if self.message != AUTH_API_ERROR_MESSAGES[self.code]:
            raise ValueError("authentication API error message must be static")
        return self


_REQUEST_CODES = {
    RequestFailureCode.INVALID_JSON: AuthApiErrorCode.INVALID_JSON,
    RequestFailureCode.INVALID_REQUEST: AuthApiErrorCode.INVALID_REQUEST,
    RequestFailureCode.REQUEST_TOO_LARGE: AuthApiErrorCode.REQUEST_TOO_LARGE,
    RequestFailureCode.UNSUPPORTED_MEDIA_TYPE: AuthApiErrorCode.UNSUPPORTED_MEDIA_TYPE,
}
_REQUEST_STATUS = {
    RequestFailureCode.INVALID_JSON: 400,
    RequestFailureCode.INVALID_REQUEST: 400,
    RequestFailureCode.REQUEST_TOO_LARGE: 413,
    RequestFailureCode.UNSUPPORTED_MEDIA_TYPE: 415,
}


def auth_error_spec(error: Exception) -> tuple[int, AuthApiErrorCode]:
    if isinstance(error, RequestFailure):
        return _REQUEST_STATUS[error.code], _REQUEST_CODES[error.code]
    if isinstance(error, AuthenticationValidationError):
        return 400, AuthApiErrorCode.INVALID_REQUEST
    if isinstance(error, RegistrationConflictError):
        return 409, AuthApiErrorCode.REGISTRATION_CONFLICT
    if isinstance(error, AuthenticationFailedError):
        return 401, AuthApiErrorCode.AUTHENTICATION_FAILED
    if isinstance(error, AuthenticationRequiredError):
        return 401, AuthApiErrorCode.AUTHENTICATION_REQUIRED
    if isinstance(
        error,
        (
            PersistenceConfigurationError,
            PersistenceInitializationError,
            PersistenceUnavailableError,
        ),
    ):
        return 503, AuthApiErrorCode.AUTHENTICATION_UNAVAILABLE
    if isinstance(error, PersistenceOperationError):
        return 500, AuthApiErrorCode.AUTHENTICATION_INTERNAL_ERROR
    return 500, AuthApiErrorCode.AUTHENTICATION_INTERNAL_ERROR


def auth_error_response(error: Exception) -> JSONResponse:
    status_code, code = auth_error_spec(error)
    payload = AuthApiError(code=code, message=AUTH_API_ERROR_MESSAGES[code])
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(mode="json"),
        headers=SECURITY_HEADERS,
    )


__all__ = ["AuthApiError", "AuthApiErrorCode", "auth_error_response", "auth_error_spec"]
