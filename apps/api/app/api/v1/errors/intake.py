"""Dossier and Document intake v1 error envelope and deterministic mapping."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from fastapi.responses import JSONResponse
from pydantic import Field, model_validator

from app.api.lib.errors import SECURITY_HEADERS
from app.api.lib.request import RequestFailure, RequestFailureCode
from app.models.pre_eligibility import ApplicationModel
from app.persistence.errors import (
    PersistenceConfigurationError,
    PersistenceInitializationError,
    PersistenceOperationError,
    PersistenceUnavailableError,
)
from app.services.intake import (
    IntakeAuthorizationDeniedError,
    IntakeConflictError,
    IntakeNotFoundError,
    IntakeStorageUnavailableError,
    IntakeValidationError,
)

INTAKE_API_ERROR_VERSION = "afos.intake-api-error/v1"


class IntakeApiErrorCode(StrEnum):
    INVALID_JSON = "INVALID_JSON"
    INVALID_REQUEST = "INVALID_REQUEST"
    REQUEST_TOO_LARGE = "REQUEST_TOO_LARGE"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    AUTHORIZATION_DENIED = "AUTHORIZATION_DENIED"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    RESOURCE_CONFLICT = "RESOURCE_CONFLICT"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


INTAKE_API_ERROR_MESSAGES = {
    IntakeApiErrorCode.INVALID_JSON: "request body is not valid JSON",
    IntakeApiErrorCode.INVALID_REQUEST: "request does not match the API contract",
    IntakeApiErrorCode.REQUEST_TOO_LARGE: "request body exceeds the size limit",
    IntakeApiErrorCode.UNSUPPORTED_MEDIA_TYPE: "content type must be application/json",
    IntakeApiErrorCode.AUTHORIZATION_DENIED: "authorization denied",
    IntakeApiErrorCode.RESOURCE_NOT_FOUND: "resource not found",
    IntakeApiErrorCode.RESOURCE_CONFLICT: "resource conflicts with current state",
    IntakeApiErrorCode.SERVICE_UNAVAILABLE: "intake service is unavailable",
    IntakeApiErrorCode.INTERNAL_ERROR: "intake request did not complete",
}


class IntakeApiError(ApplicationModel):
    schema_version: Literal["afos.intake-api-error/v1"] = INTAKE_API_ERROR_VERSION
    code: IntakeApiErrorCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_static_message(self) -> IntakeApiError:
        if self.message != INTAKE_API_ERROR_MESSAGES[self.code]:
            raise ValueError("Intake API error message must be static")
        return self


_REQUEST_CODES = {
    RequestFailureCode.INVALID_JSON: IntakeApiErrorCode.INVALID_JSON,
    RequestFailureCode.INVALID_REQUEST: IntakeApiErrorCode.INVALID_REQUEST,
    RequestFailureCode.REQUEST_TOO_LARGE: IntakeApiErrorCode.REQUEST_TOO_LARGE,
    RequestFailureCode.UNSUPPORTED_MEDIA_TYPE: IntakeApiErrorCode.UNSUPPORTED_MEDIA_TYPE,
}
_REQUEST_STATUS = {
    RequestFailureCode.INVALID_JSON: 400,
    RequestFailureCode.INVALID_REQUEST: 400,
    RequestFailureCode.REQUEST_TOO_LARGE: 413,
    RequestFailureCode.UNSUPPORTED_MEDIA_TYPE: 415,
}


def intake_error_spec(error: Exception) -> tuple[int, IntakeApiErrorCode]:
    if isinstance(error, RequestFailure):
        return _REQUEST_STATUS[error.code], _REQUEST_CODES[error.code]
    if isinstance(error, IntakeValidationError):
        return 400, IntakeApiErrorCode.INVALID_REQUEST
    if isinstance(error, IntakeAuthorizationDeniedError):
        return 403, IntakeApiErrorCode.AUTHORIZATION_DENIED
    if isinstance(error, IntakeNotFoundError):
        return 404, IntakeApiErrorCode.RESOURCE_NOT_FOUND
    if isinstance(error, IntakeConflictError):
        return 409, IntakeApiErrorCode.RESOURCE_CONFLICT
    if isinstance(
        error,
        (
            PersistenceConfigurationError,
            PersistenceInitializationError,
            PersistenceUnavailableError,
            IntakeStorageUnavailableError,
        ),
    ):
        return 503, IntakeApiErrorCode.SERVICE_UNAVAILABLE
    if isinstance(error, PersistenceOperationError):
        return 500, IntakeApiErrorCode.INTERNAL_ERROR
    return 500, IntakeApiErrorCode.INTERNAL_ERROR


def intake_error_response(error: Exception) -> JSONResponse:
    status, code = intake_error_spec(error)
    payload = IntakeApiError(code=code, message=INTAKE_API_ERROR_MESSAGES[code])
    return JSONResponse(
        status_code=status,
        content=payload.model_dump(mode="json"),
        headers=SECURITY_HEADERS,
    )
