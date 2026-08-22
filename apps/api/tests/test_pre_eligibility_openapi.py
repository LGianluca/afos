from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from pre_eligibility_api_builders import api_registry
from pydantic import ValidationError

from app.api.shared.errors import ApiError, ApiErrorCode
from app.main import create_app

app = create_app()


def test_openapi_declares_request_outcome_and_static_errors_without_sensitive_examples():
    schema = TestClient(app).get("/openapi.json").json()
    operation = schema["paths"]["/v1/pre-eligibility/dossiers"]["post"]
    assert operation["summary"]
    assert operation["description"]
    assert operation["requestBody"]["required"] is True
    request_reference = operation["requestBody"]["content"]["application/json"]["schema"]
    assert request_reference == {"$ref": "#/components/schemas/PreEligibilityApiRequest"}
    request_schema = schema["components"]["schemas"]["PreEligibilityApiRequest"]
    assert request_schema["additionalProperties"] is False
    assert set(request_schema["required"]) == {"snapshot"}
    assert "executable_rule_pack" not in request_schema["properties"]
    snapshot_schema = schema["components"]["schemas"]["PreEligibilityCaseSnapshot"]
    assert {"measure_id", "measure_version"}.issubset(snapshot_schema["required"])
    assert snapshot_schema["properties"]["measure_version"]["maxLength"] == 100
    assert set(operation["responses"]) >= {"200", "400", "413", "415", "500", "503"}
    serialized = json.dumps(operation).lower()
    for status in ("completed", "not_found", "blocked"):
        assert status in serialized
    for forbidden in ("customer", "private-offer", "secret", "ocr"):
        assert forbidden not in serialized


def test_every_local_openapi_reference_resolves_as_a_json_pointer():
    schema = TestClient(app).get("/openapi.json").json()

    def resolve(pointer: str):
        assert pointer.startswith("#/")
        current = schema
        for raw_token in pointer[2:].split("/"):
            token = raw_token.replace("~1", "/").replace("~0", "~")
            assert isinstance(current, dict) and token in current, pointer
            current = current[token]

    def visit(value):
        if isinstance(value, dict):
            reference = value.get("$ref")
            if isinstance(reference, str) and reference.startswith("#"):
                resolve(reference)
            for nested in value.values():
                visit(nested)
        elif isinstance(value, list):
            for nested in value:
                visit(nested)

    visit(schema)


def test_openapi_keeps_both_capabilities_and_declares_static_unavailability() -> None:
    unconfigured = create_app().openapi()
    configured = create_app(registry=api_registry()).openapi()
    assert unconfigured == configured
    assert unconfigured == create_app().openapi()
    paths = unconfigured["paths"]
    legacy = paths["/v1/pre-eligibility/dossiers"]["post"]
    governed = paths["/v2/pre-eligibility/dossiers"]["post"]
    assert legacy["deprecated"] is True
    assert governed.get("deprecated") is not True
    for operation in (legacy, governed):
        assert {"500", "503"}.issubset(operation["responses"])
        unavailable = operation["responses"]["503"]
        assert unavailable["content"]["application/json"]["schema"] == {
            "$ref": "#/components/schemas/ApiError"
        }
    error_codes = unconfigured["components"]["schemas"]["ApiErrorCode"]["enum"]
    assert error_codes.count("SERVICE_UNAVAILABLE") == 1


def test_service_unavailable_error_model_remains_strict_frozen_and_extra_forbid() -> None:
    assert ApiError.model_config["strict"] is True
    assert ApiError.model_config["frozen"] is True
    assert ApiError.model_config["extra"] == "forbid"
    expected = ApiError(
        code=ApiErrorCode.SERVICE_UNAVAILABLE,
        message="pre-eligibility service is unavailable",
    )
    assert expected.model_dump_json() == (
        '{"schema_version":"afos.api-error/v0","code":"SERVICE_UNAVAILABLE",'
        '"message":"pre-eligibility service is unavailable"}'
    )
    with pytest.raises(ValidationError):
        ApiError.model_validate(
            {
                **expected.model_dump(mode="python"),
                "sensitive_detail": "C:/private/customer.json",
            }
        )


def test_authentication_v1_openapi_is_explicit_and_does_not_contaminate_v2() -> None:
    schema = create_app().openapi()
    auth_operations = {
        "/v1/auth/register": ("post", "registerAuthenticationV1"),
        "/v1/auth/login": ("post", "loginAuthenticationV1"),
        "/v1/auth/logout": ("post", "logoutAuthenticationV1"),
        "/v1/auth/me": ("get", "readCurrentAuthenticationV1"),
    }
    for path, (method, operation_id) in auth_operations.items():
        operation = schema["paths"][path][method]
        assert operation["operationId"] == operation_id
        assert {"500", "503"}.issubset(operation["responses"])
    register = schema["paths"]["/v1/auth/register"]["post"]
    login = schema["paths"]["/v1/auth/login"]["post"]
    logout = schema["paths"]["/v1/auth/logout"]["post"]
    assert register["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/RegistrationRequest"
    }
    assert set(register["responses"]) == {"201", "400", "409", "500", "503"}
    assert login["responses"]["200"]["headers"]["Set-Cookie"]["schema"] == {"type": "string"}
    assert "content" not in logout["responses"]["204"]
    assert set(schema["components"]["schemas"]["UserRead"]["properties"]) == {
        "user_id",
        "email",
        "display_name",
        "status",
        "created_at",
        "updated_at",
    }
    assert "/ready" not in schema["paths"]
