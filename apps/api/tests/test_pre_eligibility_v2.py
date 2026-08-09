import asyncio
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_pre_eligibility_governance import governed_inputs
from test_release_registry_governance import registry as governed_registry

from app.api.v2.pre_eligibility import (
    StaticGovernedRegistryProvider,
    create_pre_eligibility_v2_router,
)
from app.main import create_app


def configured_v2_app(tmp_path):
    registry_root = tmp_path / "registry"
    registry_root.mkdir()
    return create_app(governed_registry=governed_registry(registry_root))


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
    assert response.status_code == 503


def test_v2_absent_provider_is_sanitized_without_legacy_fallback(tmp_path) -> None:
    case, _ = governed_inputs(tmp_path)
    response = TestClient(create_app()).post(
        "/v2/pre-eligibility/dossiers",
        json={
            "schema_version": "afos.pre-eligibility-api-request/v1",
            "snapshot": case.model_dump(mode="json"),
        },
    )
    assert response.status_code == 503
    assert response.json() == {
        "schema_version": "afos.api-error/v0",
        "code": "SERVICE_UNAVAILABLE",
        "message": "pre-eligibility service is unavailable",
    }
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_v2_present_provider_never_uses_truthiness_and_failure_remains_500(
    tmp_path,
) -> None:
    case_root = tmp_path / "case"
    case_root.mkdir()
    case, _ = governed_inputs(case_root)
    marker = "C:/private/governed-provider-bool-marker.json"

    class ExplosiveBoolProvider:
        def __bool__(self):
            raise AssertionError("provider truthiness must not be evaluated")

        def __len__(self):
            raise AssertionError("provider length must not be evaluated")

        def __call__(self):
            raise RuntimeError(marker)

    application = FastAPI()
    application.include_router(create_pre_eligibility_v2_router(ExplosiveBoolProvider()))
    response = TestClient(application).post(
        "/v2/pre-eligibility/dossiers",
        json={
            "schema_version": "afos.pre-eligibility-api-request/v1",
            "snapshot": case.model_dump(mode="json"),
        },
    )
    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL_ERROR"
    assert marker not in response.text
    assert marker not in str(response.headers)


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"not-json-private-marker",
        b"{" + b" " * 1_048_576,
        b"\xef\xbb\xbf{}",
        b'{"outer":{"duplicate":1,"duplicate":2}}',
        b'{"value":NaN}',
        b'{"value":Infinity}',
        b"{} trailing",
    ],
    ids=(
        "empty",
        "invalid",
        "oversized",
        "bom",
        "deep-duplicate",
        "nan",
        "infinity",
        "trailing",
    ),
)
def test_v2_absent_provider_returns_503_before_body_processing(body, monkeypatch) -> None:
    import app.api.v2.pre_eligibility as route

    calls = []

    def downstream(*_args, **_kwargs):
        calls.append("downstream")
        raise AssertionError("request processing must not start")

    monkeypatch.setattr(route, "_has_supported_content_type", downstream)
    monkeypatch.setattr(route, "_bounded_body", downstream)
    monkeypatch.setattr(route, "load_server_controlled_governed_registry", downstream)
    monkeypatch.setattr(route, "execute_governed_pre_eligibility_workflow", downstream)
    response = TestClient(create_app()).post(
        "/v2/pre-eligibility/dossiers",
        content=body,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"
    assert "not-json-private-marker" not in response.text
    assert calls == []


def test_v2_absent_provider_precedes_headers_and_request_protocols(monkeypatch) -> None:
    import app.api.v2.pre_eligibility as route

    marker = "private-governed-request-protocol-marker"

    class ExplosiveBoundary:
        def __getattribute__(self, _name):
            raise AssertionError(marker)

    def downstream(*_args, **_kwargs):
        raise AssertionError(marker)

    monkeypatch.setattr(route, "_has_supported_content_type", downstream)
    monkeypatch.setattr(route, "_bounded_body", downstream)
    monkeypatch.setattr(
        route.GovernedPreEligibilityApiRequest, "model_validate_json", downstream
    )
    monkeypatch.setattr(route.GovernedPreEligibilityOutcome, "model_validate_json", downstream)
    monkeypatch.setattr(route, "load_server_controlled_governed_registry", downstream)
    monkeypatch.setattr(route, "execute_governed_pre_eligibility_workflow", downstream)
    first = asyncio.run(route._create(ExplosiveBoundary(), ExplosiveBoundary(), None))
    second = asyncio.run(route._create(ExplosiveBoundary(), ExplosiveBoundary(), None))
    assert first.status_code == second.status_code == 503
    assert first.body == second.body
    assert first.media_type == "application/json"
    assert marker.encode() not in first.body


def test_v2_absent_provider_precedes_transport_variants() -> None:
    client = TestClient(create_app())
    url = "/v2/pre-eligibility/dossiers"
    responses = (
        client.post(url, content=b"", headers={"content-type": "text/plain"}),
        client.post(
            url,
            content=b"{}",
            headers={"content-type": "application/json", "content-length": "invalid"},
        ),
        client.post(
            url,
            content=iter((b'{"chunked":', b"true}")),
            headers={"content-type": "application/json"},
        ),
    )
    assert all(response.status_code == 503 for response in responses)
    assert len({response.content for response in responses}) == 1


def test_v2_hostile_configured_provider_remains_static_500(tmp_path, monkeypatch) -> None:
    registry_root = tmp_path / "registry"
    registry_root.mkdir()
    application = create_app(governed_registry=governed_registry(registry_root))
    case_root = tmp_path / "case"
    case_root.mkdir()
    case, _ = governed_inputs(case_root)
    marker = "C:/private/governed-registry.json"

    def explode(_self):
        raise RuntimeError(marker)

    monkeypatch.setattr(StaticGovernedRegistryProvider, "__call__", explode)
    response = TestClient(application).post(
        "/v2/pre-eligibility/dossiers",
        json={
            "schema_version": "afos.pre-eligibility-api-request/v1",
            "snapshot": case.model_dump(mode="json"),
        },
    )
    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL_ERROR"
    assert response.json().get("dossier") is None
    assert marker not in response.text
    assert marker not in str(response.headers)


def test_v2_sensitive_resolver_workflow_and_serializer_failures_are_sanitized(
    tmp_path, monkeypatch
) -> None:
    import app.api.v2.pre_eligibility as route
    import app.workflows.governed_pre_eligibility as workflow

    registry_root = tmp_path / "registry"
    registry_root.mkdir()
    application = create_app(governed_registry=governed_registry(registry_root))
    case_root = tmp_path / "case"
    case_root.mkdir()
    case, _ = governed_inputs(case_root)
    client = TestClient(application)
    request = {
        "schema_version": "afos.pre-eligibility-api-request/v1",
        "snapshot": case.model_dump(mode="json"),
    }
    marker = "C:/private/governed-downstream-marker.json"

    def explode(*_args, **_kwargs):
        raise RuntimeError(marker)

    original_resolver = workflow.resolve_executable_rule_pack_v1
    original_workflow = route.execute_governed_pre_eligibility_workflow
    monkeypatch.setattr(workflow, "resolve_executable_rule_pack_v1", explode)
    resolution_blocked = client.post("/v2/pre-eligibility/dossiers", json=request)
    assert resolution_blocked.status_code == 200
    assert resolution_blocked.json()["status"] == "BLOCKED"
    assert resolution_blocked.json()["dossier"] is None
    assert marker not in resolution_blocked.text
    assert marker not in str(resolution_blocked.headers)

    monkeypatch.setattr(workflow, "resolve_executable_rule_pack_v1", original_resolver)
    monkeypatch.setattr(route, "execute_governed_pre_eligibility_workflow", explode)
    workflow_failed = client.post("/v2/pre-eligibility/dossiers", json=request)
    assert workflow_failed.status_code == 500
    assert workflow_failed.json()["code"] == "INTERNAL_ERROR"
    assert marker not in workflow_failed.text
    assert marker not in str(workflow_failed.headers)

    monkeypatch.setattr(
        route, "execute_governed_pre_eligibility_workflow", original_workflow
    )
    monkeypatch.setattr(route.GovernedPreEligibilityOutcome, "model_validate_json", explode)
    serialization_failed = client.post("/v2/pre-eligibility/dossiers", json=request)
    assert serialization_failed.status_code == 500
    assert serialization_failed.json()["code"] == "INTERNAL_ERROR"
    assert serialization_failed.json().get("dossier") is None
    assert marker not in serialization_failed.text
    assert marker not in str(serialization_failed.headers)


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
def test_v2_rejects_hostile_restricted_json(body, tmp_path) -> None:
    response = TestClient(configured_v2_app(tmp_path)).post(
        "/v2/pre-eligibility/dossiers",
        content=body,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_JSON"


def test_v2_rejects_client_controlled_pack_and_legacy_envelope(tmp_path) -> None:
    case, _ = governed_inputs(tmp_path)
    registry_root = tmp_path / "registry"
    registry_root.mkdir()
    client = TestClient(create_app(governed_registry=governed_registry(registry_root)))
    payload = {
        "schema_version": "afos.pre-eligibility-api-request/v1",
        "snapshot": case.model_dump(mode="json"),
        "registry": {},
    }
    response = client.post("/v2/pre-eligibility/dossiers", json=payload)
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"
    payload.pop("registry")
    payload["schema_version"] = "afos.pre-eligibility-api-request/v0"
    response = client.post("/v2/pre-eligibility/dossiers", json=payload)
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"


def test_v2_limit_and_all_local_openapi_refs(tmp_path) -> None:
    oversized = b"{" + b" " * 1_048_576
    response = TestClient(configured_v2_app(tmp_path)).post(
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
