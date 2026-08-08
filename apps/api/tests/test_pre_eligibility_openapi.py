from __future__ import annotations

import json

from fastapi.testclient import TestClient

from afos_api.main import create_app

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
    assert set(operation["responses"]) >= {"200", "400", "413", "415", "500"}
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
