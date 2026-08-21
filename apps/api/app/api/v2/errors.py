"""Deterministic application-to-HTTP error mapping owned by API v2."""

from app.api.shared.errors import ApiErrorCode, HttpErrorSpec
from app.api.shared.request import RequestFailure, RequestFailureCode
from app.application.errors import (
    ApplicationUnavailableError,
    ApplicationValidationError,
)
from app.persistence.errors import (
    PersistenceConfigurationError,
    PersistenceError,
    PersistenceInitializationError,
    PersistenceUnavailableError,
)

_REQUEST_CODES = {
    RequestFailureCode.INVALID_JSON: ApiErrorCode.INVALID_JSON,
    RequestFailureCode.INVALID_REQUEST: ApiErrorCode.INVALID_REQUEST,
    RequestFailureCode.REQUEST_TOO_LARGE: ApiErrorCode.REQUEST_TOO_LARGE,
    RequestFailureCode.UNSUPPORTED_MEDIA_TYPE: ApiErrorCode.UNSUPPORTED_MEDIA_TYPE,
}
_REQUEST_STATUS = {
    RequestFailureCode.INVALID_JSON: 400,
    RequestFailureCode.INVALID_REQUEST: 400,
    RequestFailureCode.REQUEST_TOO_LARGE: 413,
    RequestFailureCode.UNSUPPORTED_MEDIA_TYPE: 415,
}


def map_error(error: Exception) -> HttpErrorSpec:
    if isinstance(error, RequestFailure):
        return HttpErrorSpec(_REQUEST_STATUS[error.code], _REQUEST_CODES[error.code])
    if isinstance(error, ApplicationValidationError):
        return HttpErrorSpec(400, ApiErrorCode.INVALID_REQUEST)
    if isinstance(error, ApplicationUnavailableError):
        return HttpErrorSpec(503, ApiErrorCode.SERVICE_UNAVAILABLE)
    if isinstance(
        error,
        (
            PersistenceConfigurationError,
            PersistenceInitializationError,
            PersistenceUnavailableError,
        ),
    ):
        return HttpErrorSpec(503, ApiErrorCode.SERVICE_UNAVAILABLE)
    if isinstance(error, PersistenceError):
        return HttpErrorSpec(500, ApiErrorCode.INTERNAL_ERROR)
    return HttpErrorSpec(500, ApiErrorCode.INTERNAL_ERROR)
