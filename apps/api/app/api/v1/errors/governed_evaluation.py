"""Sanitized HTTP error mapping for governed evaluation v1."""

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
from app.services.governed_evaluation import (
    GovernedEvaluationAuthorizationDeniedError,
    GovernedEvaluationConflictError,
    GovernedEvaluationNotFoundError,
    GovernedEvaluationUnavailableError,
    GovernedEvaluationValidationError,
)


class GovernedEvaluationApiErrorCode(StrEnum):
    INVALID_JSON = "INVALID_JSON"
    INVALID_REQUEST = "INVALID_REQUEST"
    REQUEST_TOO_LARGE = "REQUEST_TOO_LARGE"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    AUTHORIZATION_DENIED = "AUTHORIZATION_DENIED"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    RESOURCE_CONFLICT = "RESOURCE_CONFLICT"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


_MESSAGES = {
    GovernedEvaluationApiErrorCode.INVALID_JSON: "request body is not valid JSON",
    GovernedEvaluationApiErrorCode.INVALID_REQUEST: "request does not match the API contract",
    GovernedEvaluationApiErrorCode.REQUEST_TOO_LARGE: "request body exceeds the size limit",
    GovernedEvaluationApiErrorCode.UNSUPPORTED_MEDIA_TYPE: "content type must be application/json",
    GovernedEvaluationApiErrorCode.AUTHORIZATION_DENIED: "authorization denied",
    GovernedEvaluationApiErrorCode.RESOURCE_NOT_FOUND: "resource not found",
    GovernedEvaluationApiErrorCode.RESOURCE_CONFLICT: "resource conflicts with current state",
    GovernedEvaluationApiErrorCode.SERVICE_UNAVAILABLE: "governed evaluation is unavailable",
    GovernedEvaluationApiErrorCode.INTERNAL_ERROR: "governed evaluation did not complete",
}


class GovernedEvaluationApiError(ApplicationModel):
    schema_version: Literal["afos.governed-evaluation-api-error/v1"] = (
        "afos.governed-evaluation-api-error/v1"
    )
    code: GovernedEvaluationApiErrorCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_static_message(self):
        if self.message != _MESSAGES[self.code]:
            raise ValueError("governed evaluation API error message must be static")
        return self


def governed_evaluation_error_response(error: Exception) -> JSONResponse:
    if isinstance(error, RequestFailure):
        status, code = {
            RequestFailureCode.INVALID_JSON: (400, GovernedEvaluationApiErrorCode.INVALID_JSON),
            RequestFailureCode.INVALID_REQUEST: (
                400,
                GovernedEvaluationApiErrorCode.INVALID_REQUEST,
            ),
            RequestFailureCode.REQUEST_TOO_LARGE: (
                413,
                GovernedEvaluationApiErrorCode.REQUEST_TOO_LARGE,
            ),
            RequestFailureCode.UNSUPPORTED_MEDIA_TYPE: (
                415,
                GovernedEvaluationApiErrorCode.UNSUPPORTED_MEDIA_TYPE,
            ),
        }[error.code]
    elif isinstance(error, GovernedEvaluationValidationError):
        status, code = 400, GovernedEvaluationApiErrorCode.INVALID_REQUEST
    elif isinstance(error, GovernedEvaluationAuthorizationDeniedError):
        status, code = 403, GovernedEvaluationApiErrorCode.AUTHORIZATION_DENIED
    elif isinstance(error, GovernedEvaluationNotFoundError):
        status, code = 404, GovernedEvaluationApiErrorCode.RESOURCE_NOT_FOUND
    elif isinstance(error, GovernedEvaluationConflictError):
        status, code = 409, GovernedEvaluationApiErrorCode.RESOURCE_CONFLICT
    elif isinstance(
        error,
        (
            GovernedEvaluationUnavailableError,
            PersistenceConfigurationError,
            PersistenceInitializationError,
            PersistenceUnavailableError,
        ),
    ):
        status, code = 503, GovernedEvaluationApiErrorCode.SERVICE_UNAVAILABLE
    elif isinstance(error, PersistenceOperationError):
        status, code = 500, GovernedEvaluationApiErrorCode.INTERNAL_ERROR
    else:
        status, code = 500, GovernedEvaluationApiErrorCode.INTERNAL_ERROR
    payload = GovernedEvaluationApiError(code=code, message=_MESSAGES[code])
    return JSONResponse(
        status_code=status,
        content=payload.model_dump(mode="json"),
        headers=SECURITY_HEADERS,
    )


__all__ = [
    "GovernedEvaluationApiError",
    "GovernedEvaluationApiErrorCode",
    "governed_evaluation_error_response",
]
