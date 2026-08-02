from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from pre_eligibility_api_builders import api_json, maximal_api_envelope

from afos_api.main import app
from afos_api.routes.pre_eligibility import MAX_API_REQUEST_BYTES

client = TestClient(app)
URL = "/v1/pre-eligibility/dossiers"


def post_raw(body: bytes | str, **headers):
    return client.post(URL, content=body, headers={"content-type": "application/json", **headers})


@pytest.mark.parametrize(
    ("value", "state"),
    [("IT-21", "ELIGIBLE"), ("IT-99", "NOT_ELIGIBLE"), (None, "NOT_DETERMINABLE")],
)
def test_valid_request_completes_for_all_states_with_security_headers(value, state):
    first = post_raw(api_json(value=value))
    second = post_raw(api_json(value=value))
    assert first.status_code == 200
    assert first.json()["status"] == "COMPLETED"
    assert first.json()["dossier"]["eligibility_state"] == state
    assert first.content == second.content
    assert first.headers["cache-control"] == "no-store"
    assert first.headers["x-content-type-options"] == "nosniff"
    assert first.headers["content-type"].startswith("application/json")


def test_structurally_valid_workflow_block_is_http_200(monkeypatch):
    import afos_api.application.pre_eligibility as workflow

    monkeypatch.setattr(workflow, "evaluate_pre_eligibility_case", lambda *_args: object())
    response = post_raw(api_json())
    assert response.status_code == 200
    assert response.json()["status"] == "BLOCKED"
    assert response.json()["evaluation"] is None


def test_application_service_exception_is_static_internal_error(monkeypatch):
    import afos_api.routes.pre_eligibility as route

    marker = "C:/customer/private-service-input.pdf"

    def explode(*_args):
        raise RuntimeError(marker)

    monkeypatch.setattr(route, "execute_pre_eligibility_workflow", explode)
    response = post_raw(api_json())
    assert response.status_code == 500
    assert response.json() == {
        "schema_version": "afos.api-error/v0",
        "code": "INTERNAL_ERROR",
        "message": "pre-eligibility request processing did not complete",
    }
    assert marker not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_application_service_foreign_subclass_and_constructed_outputs_are_500(monkeypatch):
    import afos_api.routes.pre_eligibility as route
    from afos_api.application.pre_eligibility import execute_pre_eligibility_workflow
    from afos_api.application.pre_eligibility_models import PreEligibilityWorkflowOutcome

    envelope = maximal_api_envelope()
    valid = execute_pre_eligibility_workflow(
        envelope.snapshot, envelope.executable_rule_pack
    )

    class OutcomeSubclass(PreEligibilityWorkflowOutcome):
        pass

    subclass = OutcomeSubclass.model_validate_json(valid.model_dump_json())
    constructed = PreEligibilityWorkflowOutcome.model_construct(
        **{**valid.__dict__, "markdown": "formally valid but unbound\n"}
    )
    for hostile in (object(), subclass, constructed):
        monkeypatch.setattr(
            route, "execute_pre_eligibility_workflow", lambda *_args, value=hostile: value
        )
        response = post_raw(api_json())
        assert response.status_code == 500
        assert response.json()["code"] == "INTERNAL_ERROR"
        assert response.json().get("evaluation") is None


@pytest.mark.parametrize("content_type", [None, "text/plain", "application/json; charset=latin1"])
def test_missing_or_wrong_content_type_is_415(content_type):
    headers = {} if content_type is None else {"content-type": content_type}
    response = client.post(URL, content=api_json(), headers=headers)
    assert response.status_code == 415
    assert response.json()["code"] == "UNSUPPORTED_MEDIA_TYPE"
    assert response.headers["cache-control"] == "no-store"


def test_utf8_charset_is_accepted():
    response = client.post(
        URL,
        content=api_json(),
        headers={"content-type": "application/json; charset=UTF-8"},
    )
    assert response.status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"\xff",
        b"\xef\xbb\xbf{}",
        b"{",
        b"{} trailing",
        b"[]",
        b'"root"',
        b"null",
        b'{"a":1,"a":2}',
        b'{"a":{"b":1,"b":2}}',
        b'{"a":NaN}',
        b'{"a":Infinity}',
        b'{"a":-Infinity}',
    ],
)
def test_restricted_json_rejects_invalid_forms(body):
    response = post_raw(body)
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_JSON"


@pytest.mark.parametrize(
    "change",
    [
        {"extra": "secret-marker"},
        {"schema_version": "wrong"},
        {"snapshot": None},
        {"executable_rule_pack": None},
    ],
)
def test_invalid_contract_is_static_and_sanitized(change):
    payload = json.loads(api_json())
    payload.update(change)
    response = post_raw(json.dumps(payload))
    assert response.status_code == 400
    assert response.json() == {
        "schema_version": "afos.api-error/v0",
        "code": "INVALID_REQUEST",
        "message": "request does not match the API contract",
    }
    assert "secret-marker" not in response.text


@pytest.mark.parametrize("missing", ["snapshot", "executable_rule_pack"])
def test_missing_required_artifact_is_invalid_request(missing):
    payload = json.loads(api_json())
    payload.pop(missing)
    response = post_raw(json.dumps(payload))
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"


@pytest.mark.parametrize("missing", ["measure_id", "measure_version"])
def test_legacy_snapshot_without_measure_binding_is_invalid_request(missing):
    payload = json.loads(api_json())
    payload["snapshot"].pop(missing)
    response = post_raw(json.dumps(payload))
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"


def test_content_length_invalid_and_over_limit():
    for value, status in (("-1", 400), ("nope", 400), (str(MAX_API_REQUEST_BYTES + 1), 413)):
        response = post_raw(api_json(), **{"content-length": value})
        assert response.status_code == status


def test_exact_body_limit_is_accepted_and_plus_one_is_rejected():
    base = api_json().encode()
    exact = base + b" " * (MAX_API_REQUEST_BYTES - len(base))
    assert post_raw(exact).status_code == 200
    response = post_raw(exact + b" ", **{"content-length": "1"})
    assert response.status_code == 413
    assert response.json()["code"] == "REQUEST_TOO_LARGE"
    assert response.headers["cache-control"] == "no-store"


def test_maximum_v0_artifacts_fit_and_are_accepted_without_padding():
    envelope = maximal_api_envelope()
    body = envelope.model_dump_json().encode("utf-8")
    assert len(body) <= MAX_API_REQUEST_BYTES
    response = post_raw(body)
    assert response.status_code == 200
    assert response.json()["status"] == "COMPLETED"
    assert response.json()["dossier"]["total_rules"] == 100
    assert len(response.json()["dossier"]["available_evidence_ids"]) == 1000


def test_health_is_unchanged():
    assert client.get("/health").json() == {
        "status": "ok",
        "service": "afos-api",
        "version": "0.1.0",
    }
