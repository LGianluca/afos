import json

import pytest
from fastapi.testclient import TestClient
from test_pre_eligibility_governance import governed_inputs
from test_release_registry_governance import registry as governed_registry

from afos_api.main import create_app


def test_v2_endpoint_is_governed_and_v1_is_deprecated(tmp_path) -> None:
    case, _ = governed_inputs(tmp_path)
    registry_path = tmp_path / "registry"
    registry_path.mkdir()
    app = create_app(governed_registry=governed_registry(registry_path))
    client = TestClient(app)
    response = client.post(
        "/v2/pre-eligibility/dossiers",
        json={
            "schema_version": "afos.pre-eligibility-api-request/v1",
            "snapshot": case.model_dump(mode="json"),
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "COMPLETED"
    assert payload["minimum_assurance_level"] == "HUMAN_CONFIRMED"
    assert payload["dossier"]["assurance_level"] == "HUMAN_CONFIRMED"
    assert "HUMAN_CONFIRMED" in payload["markdown"]
    schema = app.openapi()
    assert schema["paths"]["/v1/pre-eligibility/dossiers"]["post"]["deprecated"] is True
    assert schema["paths"]["/v2/pre-eligibility/dossiers"]["post"].get("deprecated") is not True


def test_v2_has_no_legacy_registry_fallback() -> None:
    client = TestClient(create_app())
    response = client.post(
        "/v2/pre-eligibility/dossiers",
        json={"schema_version": "afos.pre-eligibility-api-request/v1", "snapshot": {}},
    )
    assert response.status_code == 400


def test_v2_absent_provider_is_sanitized_without_legacy_fallback(tmp_path) -> None:
    case, _ = governed_inputs(tmp_path)
    response = TestClient(create_app()).post(
        "/v2/pre-eligibility/dossiers",
        json={
            "schema_version": "afos.pre-eligibility-api-request/v1",
            "snapshot": case.model_dump(mode="json"),
        },
    )
    assert response.status_code == 500
    assert response.json() == {
        "schema_version": "afos.api-error/v0",
        "code": "INTERNAL_ERROR",
        "message": "pre-eligibility request processing did not complete",
    }


@pytest.mark.parametrize(
    "body",
    [
        b"\xef\xbb\xbf{}",
        b'{"schema_version":"afos.pre-eligibility-api-request/v1","schema_version":"afos.pre-eligibility-api-request/v1"}',
        b'{"schema_version":"afos.pre-eligibility-api-request/v1","snapshot":NaN}',
        b'{"schema_version":"afos.pre-eligibility-api-request/v1"} trailing',
        b'{"schema_version":"afos.pre-eligibility-api-request/v1","snapshot":Infinity}',
    ],
)
def test_v2_rejects_hostile_restricted_json(body) -> None:
    response = TestClient(create_app()).post(
        "/v2/pre-eligibility/dossiers",
        content=body,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_JSON"


def test_v2_rejects_client_controlled_pack_and_legacy_envelope(tmp_path) -> None:
    case, _ = governed_inputs(tmp_path)
    payload = {
        "schema_version": "afos.pre-eligibility-api-request/v1",
        "snapshot": case.model_dump(mode="json"),
        "registry": {},
    }
    response = TestClient(create_app()).post(
        "/v2/pre-eligibility/dossiers", json=payload
    )
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"
    payload.pop("registry")
    payload["schema_version"] = "afos.pre-eligibility-api-request/v0"
    response = TestClient(create_app()).post(
        "/v2/pre-eligibility/dossiers", json=payload
    )
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"


def test_v2_limit_and_all_local_openapi_refs(tmp_path) -> None:
    oversized = b"{" + b" " * 1_048_576
    response = TestClient(create_app()).post(
        "/v2/pre-eligibility/dossiers",
        content=oversized,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413

    schema = create_app().openapi()

    def walk(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "$ref" and isinstance(item, str) and item.startswith("#/"):
                    target = schema
                    for segment in item[2:].split("/"):
                        target = target[segment.replace("~1", "/").replace("~0", "~")]
                else:
                    walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(schema)
    governed = json.dumps(schema["components"]["schemas"])
    assert "governance_profile" in governed
    assert "assurance_level" in governed
