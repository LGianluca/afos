"""Project-specific v1 error envelope and deterministic mapping."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from fastapi.responses import JSONResponse
from pydantic import Field, model_validator

from app.api.shared.errors import SECURITY_HEADERS
from app.api.shared.request import RequestFailure, RequestFailureCode
from app.application.projects import (
    ProjectAuthorizationDeniedError,
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectValidationError,
)
from app.models.pre_eligibility import ApplicationModel
from app.persistence.errors import (
    PersistenceConfigurationError,
    PersistenceInitializationError,
    PersistenceOperationError,
    PersistenceUnavailableError,
)

PROJECT_API_ERROR_VERSION = "afos.project-api-error/v1"


class ProjectApiErrorCode(StrEnum):
    INVALID_JSON = "INVALID_JSON"
    INVALID_REQUEST = "INVALID_REQUEST"
    REQUEST_TOO_LARGE = "REQUEST_TOO_LARGE"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    AUTHORIZATION_DENIED = "AUTHORIZATION_DENIED"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    RESOURCE_CONFLICT = "RESOURCE_CONFLICT"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


PROJECT_API_ERROR_MESSAGES = {
    ProjectApiErrorCode.INVALID_JSON: "request body is not valid JSON",
    ProjectApiErrorCode.INVALID_REQUEST: "request does not match the API contract",
    ProjectApiErrorCode.REQUEST_TOO_LARGE: "request body exceeds the size limit",
    ProjectApiErrorCode.UNSUPPORTED_MEDIA_TYPE: "content type must be application/json",
    ProjectApiErrorCode.AUTHORIZATION_DENIED: "authorization denied",
    ProjectApiErrorCode.RESOURCE_NOT_FOUND: "resource not found",
    ProjectApiErrorCode.RESOURCE_CONFLICT: "resource conflicts with current state",
    ProjectApiErrorCode.SERVICE_UNAVAILABLE: "project service is unavailable",
    ProjectApiErrorCode.INTERNAL_ERROR: "project request did not complete",
}


class ProjectApiError(ApplicationModel):
    schema_version: Literal["afos.project-api-error/v1"] = PROJECT_API_ERROR_VERSION
    code: ProjectApiErrorCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_static_message(self) -> ProjectApiError:
        if self.message != PROJECT_API_ERROR_MESSAGES[self.code]:
            raise ValueError("Project API error message must be static")
        return self


_REQUEST_CODES = {
    RequestFailureCode.INVALID_JSON: ProjectApiErrorCode.INVALID_JSON,
    RequestFailureCode.INVALID_REQUEST: ProjectApiErrorCode.INVALID_REQUEST,
    RequestFailureCode.REQUEST_TOO_LARGE: ProjectApiErrorCode.REQUEST_TOO_LARGE,
    RequestFailureCode.UNSUPPORTED_MEDIA_TYPE: ProjectApiErrorCode.UNSUPPORTED_MEDIA_TYPE,
}
_REQUEST_STATUS = {
    RequestFailureCode.INVALID_JSON: 400,
    RequestFailureCode.INVALID_REQUEST: 400,
    RequestFailureCode.REQUEST_TOO_LARGE: 413,
    RequestFailureCode.UNSUPPORTED_MEDIA_TYPE: 415,
}


def project_error_spec(error: Exception) -> tuple[int, ProjectApiErrorCode]:
    if isinstance(error, RequestFailure):
        return _REQUEST_STATUS[error.code], _REQUEST_CODES[error.code]
    if isinstance(error, ProjectValidationError):
        return 400, ProjectApiErrorCode.INVALID_REQUEST
    if isinstance(error, ProjectAuthorizationDeniedError):
        return 403, ProjectApiErrorCode.AUTHORIZATION_DENIED
    if isinstance(error, ProjectNotFoundError):
        return 404, ProjectApiErrorCode.RESOURCE_NOT_FOUND
    if isinstance(error, ProjectConflictError):
        return 409, ProjectApiErrorCode.RESOURCE_CONFLICT
    if isinstance(
        error,
        (
            PersistenceConfigurationError,
            PersistenceInitializationError,
            PersistenceUnavailableError,
        ),
    ):
        return 503, ProjectApiErrorCode.SERVICE_UNAVAILABLE
    if isinstance(error, PersistenceOperationError):
        return 500, ProjectApiErrorCode.INTERNAL_ERROR
    return 500, ProjectApiErrorCode.INTERNAL_ERROR


def project_error_response(error: Exception) -> JSONResponse:
    status_code, code = project_error_spec(error)
    payload = ProjectApiError(code=code, message=PROJECT_API_ERROR_MESSAGES[code])
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(mode="json"),
        headers=SECURITY_HEADERS,
    )


__all__ = [
    "ProjectApiError",
    "ProjectApiErrorCode",
    "project_error_response",
    "project_error_spec",
]
