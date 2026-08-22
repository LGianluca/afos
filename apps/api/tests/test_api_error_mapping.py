from __future__ import annotations

import json

import pytest

from app.api.lib.errors import ApiErrorCode, error_response
from app.api.lib.request import RequestFailure, RequestFailureCode
from app.api.v1.errors.pre_eligibility import map_error as map_v1_error
from app.api.v2.errors.pre_eligibility import map_error as map_v2_error
from app.persistence.errors import (
    PersistenceConfigurationError,
    PersistenceError,
    PersistenceInitializationError,
    PersistenceUnavailableError,
)
from app.services.errors import (
    ApplicationExecutionError,
    ApplicationUnavailableError,
    ApplicationValidationError,
)


@pytest.mark.parametrize("mapper", [map_v1_error, map_v2_error])
@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (RequestFailure(RequestFailureCode.INVALID_JSON), 400, ApiErrorCode.INVALID_JSON),
        (
            RequestFailure(RequestFailureCode.INVALID_REQUEST),
            400,
            ApiErrorCode.INVALID_REQUEST,
        ),
        (
            RequestFailure(RequestFailureCode.REQUEST_TOO_LARGE),
            413,
            ApiErrorCode.REQUEST_TOO_LARGE,
        ),
        (
            RequestFailure(RequestFailureCode.UNSUPPORTED_MEDIA_TYPE),
            415,
            ApiErrorCode.UNSUPPORTED_MEDIA_TYPE,
        ),
        (ApplicationValidationError(), 400, ApiErrorCode.INVALID_REQUEST),
        (ApplicationUnavailableError(), 503, ApiErrorCode.SERVICE_UNAVAILABLE),
        (PersistenceConfigurationError(), 503, ApiErrorCode.SERVICE_UNAVAILABLE),
        (PersistenceInitializationError(), 503, ApiErrorCode.SERVICE_UNAVAILABLE),
        (PersistenceUnavailableError(), 503, ApiErrorCode.SERVICE_UNAVAILABLE),
        (PersistenceError(), 500, ApiErrorCode.INTERNAL_ERROR),
        (ApplicationExecutionError(), 500, ApiErrorCode.INTERNAL_ERROR),
        (RuntimeError(), 500, ApiErrorCode.INTERNAL_ERROR),
    ],
)
def test_each_version_maps_neutral_failures_explicitly(mapper, error, status, code) -> None:
    assert mapper(error).status_code == status
    assert mapper(error).code is code


@pytest.mark.parametrize("mapper", [map_v1_error, map_v2_error])
def test_mapped_response_never_exposes_infrastructure_details(mapper) -> None:
    marker = "postgresql://customer:secret@private-db/internal"
    response = error_response(mapper(PersistenceUnavailableError(marker)))
    payload = json.loads(response.body)
    assert response.status_code == 503
    assert payload == {
        "schema_version": "afos.api-error/v0",
        "code": "SERVICE_UNAVAILABLE",
        "message": "pre-eligibility service is unavailable",
    }
    assert marker.encode() not in response.body
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
