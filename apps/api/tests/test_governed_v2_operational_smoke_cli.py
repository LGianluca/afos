from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest
from test_pre_eligibility_governance import governed_inputs
from test_release_registry_governance import registry as governed_registry

import app.governed_v2_operational_smoke_cli as cli
from app.models.case_intake import CasePreparationStatus
from app.schemas.pre_eligibility import API_ERROR_MESSAGES, ApiError, ApiErrorCode
from app.schemas.system import HealthResponse
from app.workflows.governed_pre_eligibility import (
    execute_governed_pre_eligibility_workflow,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
PIEMONTE_PACK_ROOT = (
    REPOSITORY_ROOT / "rule-packs/it/piemonte/voucher-digitalizzazione-pmi-2026"
)
SENSITIVE_MARKER = "C:/private/registry-001/secret-response-marker"


def argv(*changes: str) -> tuple[str, ...]:
    values = {
        "--pack-root": str(PIEMONTE_PACK_ROOT),
        "--base-url": "http://127.0.0.1:8000",
        "--case-id": "case-smoke-001",
        "--applicant-id": "applicant-smoke-001",
        "--project-id": "project-smoke-001",
        "--as-of": "2026-11-01",
        "--prepared-at": "2026-11-01T10:00:00Z",
        "--prepared-by": "operator-smoke-001",
        "--timeout-seconds": "5",
    }
    for flag, value in zip(changes[::2], changes[1::2], strict=True):
        values[flag] = value
    return tuple(item for pair in values.items() for item in pair)


def response(status: int, value: object) -> cli._HttpResponse:
    if hasattr(value, "model_dump_json"):
        body = value.model_dump_json(warnings="error").encode()
    else:
        body = json.dumps(value, separators=(",", ":"), allow_nan=False).encode()
    return cli._HttpResponse(status=status, body=body)


def api_error(status: int, code: ApiErrorCode) -> cli._HttpResponse:
    return response(status, ApiError(code=code, message=API_ERROR_MESSAGES[code]))


def positive_artifacts(tmp_path):
    case_root = tmp_path / "case"
    case_root.mkdir()
    snapshot, _ = governed_inputs(case_root)
    registry_root = tmp_path / "registry"
    registry_root.mkdir()
    governed = governed_registry(registry_root)
    outcome = execute_governed_pre_eligibility_workflow(snapshot, governed)
    assert outcome.status.value == "COMPLETED"
    return snapshot, outcome


class _BinaryStdout:
    def __init__(self, buffer):
        self.buffer = buffer


def test_positive_path_has_exact_order_count_and_deterministic_output(
    tmp_path, monkeypatch
) -> None:
    snapshot, outcome = positive_artifacts(tmp_path)
    replies = iter(
        (
            response(200, HealthResponse(status="ok", service="afos-api", version="0.1.0")),
            api_error(503, ApiErrorCode.SERVICE_UNAVAILABLE),
            api_error(400, ApiErrorCode.INVALID_REQUEST),
            response(200, outcome),
        )
    )
    calls = []

    def fake_request(args, method, path, body=None):
        del args
        calls.append((method, path, body))
        return next(replies)

    output = io.BytesIO()
    monkeypatch.setattr(cli, "_prepare_case", lambda _args: snapshot)
    monkeypatch.setattr(cli, "_request", fake_request)
    monkeypatch.setattr(sys, "stdout", _BinaryStdout(output))

    assert cli.main(argv()) == 0
    assert [(method, path) for method, path, _ in calls] == [
        ("GET", "/health"),
        ("POST", "/v1/pre-eligibility/dossiers"),
        ("POST", "/v2/pre-eligibility/dossiers"),
        ("POST", "/v2/pre-eligibility/dossiers"),
    ]
    assert json.loads(calls[1][2]) == {}
    assert json.loads(calls[2][2])["snapshot"] == {}
    valid = json.loads(calls[3][2])
    assert valid["snapshot"]["case_id"] == snapshot.case_id
    expected = (
        b"AFOS_GOVERNED_V2_SMOKE PASS health=OK v1=UNAVAILABLE "
        b"v2_validation=OK case=READY missing_fact_paths=0 "
        b"workflow=COMPLETED assurance=HUMAN_CONFIRMED\n"
    )
    assert output.getvalue() == expected
    assert len(output.getvalue()) <= cli.MAX_STDOUT_BYTES


def test_real_versioned_piemonte_pack_prepares_generically_with_twelve_missing_paths() -> None:
    args = cli._arguments(argv())
    snapshot = cli._prepare_case(args)
    assert len(snapshot.missing_fact_paths) == 12
    assert snapshot.present_fact_paths == ()
    assert snapshot.facts.facts == ()
    assert snapshot.document_catalog == ()


def test_production_source_has_no_piemonte_or_operational_identity_hardcodes() -> None:
    source = Path(cli.__file__).read_text(encoding="utf-8")
    forbidden = (
        "Piemonte",
        "PIE.",
        "VDPMI",
        "voucher-digitalizzazione",
        "registry-001",
        "release-001",
        "missing_fact_paths=12",
    )
    assert all(marker not in source for marker in forbidden)


@pytest.mark.parametrize(
    "invalid",
    [
        (),
        ("--pack-root",),
        argv() + ("positional",),
        argv() + ("--unknown", "value"),
        argv()[:-2] + ("--case-id", "duplicate"),
        tuple("x" for _ in range(cli.MAX_ARGV_ITEMS)),
        argv("--timeout-seconds", "0"),
        argv("--timeout-seconds", "31"),
        argv("--timeout-seconds", "01"),
        argv("--pack-root", "relative/path"),
        argv("--case-id", "x" * (cli.MAX_IDENTIFIER_CHARS + 1)),
        argv("--prepared-at", "2026-11-01T10:00:00+00:00"),
        argv("--as-of", "2026-1-1"),
    ],
)
def test_invalid_argv_fails_before_filesystem_or_http(invalid, monkeypatch, capsys) -> None:
    calls = []
    monkeypatch.setattr(cli, "validate_draft_rule_pack", lambda *_: calls.append("filesystem"))
    monkeypatch.setattr(cli, "_request", lambda *_args, **_kwargs: calls.append("http"))
    assert cli.main(invalid) == 1
    assert calls == []
    assert capsys.readouterr() == (
        "",
        "AFOS_GOVERNED_V2_SMOKE ERROR ARGUMENTS\n",
    )


@pytest.mark.parametrize(
    "url",
    [
        "",
        "localhost:8000",
        "http://localhost:8000",
        "http://example.test:8000",
        "https://127.0.0.1:8000",
        "file:///tmp/socket",
        "http://user@127.0.0.1:8000",
        "http://127.0.0.1:8000/",
        "http://127.0.0.1:8000/base",
        "http://127.0.0.1:8000?query=1",
        "http://127.0.0.1:8000#fragment",
        "http://127.0.0.1",
        "http://127.0.0.1:0",
        "http://127.0.0.1:65536",
        "http://127.0.0.1:08000",
        "http://127.0.0.1%2f:8000",
        "http://127.0.0.1\\@example.test:8000",
        " http://127.0.0.1:8000",
        "http://127.0.0.1:8000\n",
        "HTTP://127.0.0.1:8000",
        "http://[::ffff:127.0.0.1]:8000",
        "http://[::1%25zone]:8000",
    ],
)
def test_hostile_urls_are_rejected(url) -> None:
    with pytest.raises(cli._LocalFailure) as captured:
        cli._origin(url)
    assert captured.value.reason == "ARGUMENTS"


@pytest.mark.parametrize(
    ("url", "host", "port"),
    [
        ("http://127.0.0.1:1", "127.0.0.1", 1),
        ("http://127.0.0.1:65535", "127.0.0.1", 65535),
        ("http://[::1]:8000", "::1", 8000),
    ],
)
def test_only_canonical_loopback_origins_are_accepted(url, host, port) -> None:
    assert cli._origin(url) == cli._Origin(host=host, port=port)


class _FakeHttpResponse:
    def __init__(self, status=200, body=b"{}", headers=None, read_error=None):
        self.status = status
        self._body = body
        self._headers = (
            [("Content-Type", "application/json")] if headers is None else headers
        )
        self._read_error = read_error

    def getheaders(self):
        return self._headers

    def read(self, amount):
        assert amount == cli.MAX_RESPONSE_BYTES + 1
        if self._read_error is not None:
            raise self._read_error
        return self._body


class _FakeConnection:
    instances = []
    next_response = _FakeHttpResponse()
    request_error = None

    def __init__(self, host, port, timeout):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.closed = False
        self.request_call = None
        self.__class__.instances.append(self)

    def request(self, method, path, body=None, headers=None):
        self.request_call = (method, path, body, headers)
        if self.__class__.request_error is not None:
            raise self.__class__.request_error

    def getresponse(self):
        return self.__class__.next_response

    def close(self):
        self.closed = True


@pytest.fixture(autouse=True)
def reset_fake_connection():
    _FakeConnection.instances = []
    _FakeConnection.next_response = _FakeHttpResponse()
    _FakeConnection.request_error = None


def request_args() -> cli._Arguments:
    return cli._arguments(argv())


@pytest.mark.parametrize(
    ("error", "reason"),
    [(ConnectionRefusedError(), "TRANSPORT"), (TimeoutError(), "TIMEOUT")],
)
def test_transport_failures_are_static_and_close_connection(error, reason, monkeypatch) -> None:
    _FakeConnection.request_error = error
    monkeypatch.setattr(cli.http.client, "HTTPConnection", _FakeConnection)
    with pytest.raises(cli._LocalFailure) as captured:
        cli._request(request_args(), "GET", "/health")
    assert captured.value.reason == reason
    assert _FakeConnection.instances[0].closed is True


@pytest.mark.parametrize(
    "path", ["/health", "/v1/pre-eligibility/dossiers", "/v2/pre-eligibility/dossiers"]
)
def test_redirects_are_rejected_without_following(path, monkeypatch) -> None:
    _FakeConnection.next_response = _FakeHttpResponse(
        status=302,
        headers=[("Content-Type", "application/json"), ("Location", SENSITIVE_MARKER)],
    )
    monkeypatch.setattr(cli.http.client, "HTTPConnection", _FakeConnection)
    with pytest.raises(cli._LocalFailure) as captured:
        cli._request(request_args(), "GET", path)
    assert captured.value.reason == "RESPONSE_SECURITY"
    assert len(_FakeConnection.instances) == 1
    assert _FakeConnection.instances[0].closed is True


@pytest.mark.parametrize(
    "headers",
    [
        [],
        [("Content-Type", "text/plain")],
        [("Content-Type", "application/json; charset=latin-1")],
        [("Content-Type", "application/json; charset=utf-8; x=y")],
        [("Content-Type", "application/json"), ("Content-Type", "application/json")],
        [("Content-Type", "application/json"), ("Content-Length", "-1")],
        [("Content-Type", "application/json"), ("Content-Length", "invalid")],
        [
            ("Content-Type", "application/json"),
            ("Content-Length", str(cli.MAX_RESPONSE_BYTES + 1)),
        ],
        [
            ("Content-Type", "application/json"),
            ("Content-Length", "2"),
            ("Content-Length", "2"),
        ],
        [
            ("Content-Type", "application/json"),
            ("Content-Length", "2"),
            ("Transfer-Encoding", "chunked"),
        ],
        [("Content-Type", "application/json"), ("Transfer-Encoding", "gzip")],
        [
            ("Content-Type", "application/json"),
            ("Transfer-Encoding", "chunked"),
            ("Transfer-Encoding", "chunked"),
        ],
    ],
)
def test_response_header_security(headers, monkeypatch) -> None:
    _FakeConnection.next_response = _FakeHttpResponse(headers=headers)
    monkeypatch.setattr(cli.http.client, "HTTPConnection", _FakeConnection)
    with pytest.raises(cli._LocalFailure) as captured:
        cli._request(request_args(), "GET", "/health")
    assert captured.value.reason == "RESPONSE_SECURITY"
    assert _FakeConnection.instances[0].closed is True


def test_absent_content_length_and_dechunked_body_are_accepted(monkeypatch) -> None:
    _FakeConnection.next_response = _FakeHttpResponse(
        body=b'{"status":"ok"}',
        headers=[("Content-Type", "application/json"), ("Transfer-Encoding", "chunked")],
    )
    monkeypatch.setattr(cli.http.client, "HTTPConnection", _FakeConnection)
    result = cli._request(request_args(), "GET", "/health")
    assert result.body == b'{"status":"ok"}'
    assert _FakeConnection.instances[0].closed is True


@pytest.mark.parametrize(
    "body",
    [
        b"\xff",
        b"\xef\xbb\xbf{}",
        b'{"outer":{"key":1,"key":2}}',
        b'{"value":NaN}',
        b'{"value":Infinity}',
        b"{} trailing",
        b"[]",
    ],
)
def test_restricted_json_rejects_hostile_bodies(body) -> None:
    with pytest.raises(cli._LocalFailure) as captured:
        cli._restricted_json(body)
    assert captured.value.reason == "RESPONSE_SECURITY"


def test_restricted_json_depth_and_node_limits(monkeypatch) -> None:
    monkeypatch.setattr(cli, "MAX_JSON_DEPTH", 2)
    with pytest.raises(cli._LocalFailure):
        cli._restricted_json(b'{"a":{"b":{"c":1}}}')
    monkeypatch.setattr(cli, "MAX_JSON_DEPTH", 100)
    monkeypatch.setattr(cli, "MAX_JSON_NODES", 2)
    with pytest.raises(cli._LocalFailure):
        cli._restricted_json(b'{"a":1,"b":2}')


def test_response_body_and_declared_length_must_be_bounded_and_coherent(monkeypatch) -> None:
    monkeypatch.setattr(cli.http.client, "HTTPConnection", _FakeConnection)
    _FakeConnection.next_response = _FakeHttpResponse(body=b"x" * (cli.MAX_RESPONSE_BYTES + 1))
    with pytest.raises(cli._LocalFailure):
        cli._request(request_args(), "GET", "/health")
    _FakeConnection.next_response = _FakeHttpResponse(
        body=b"{}",
        headers=[("Content-Type", "application/json"), ("Content-Length", "3")],
    )
    with pytest.raises(cli._LocalFailure):
        cli._request(request_args(), "GET", "/health")


@pytest.mark.parametrize(
    ("index", "replacement"),
    [
        (0, response(503, {"status": "ok", "service": "afos-api", "version": "0.1.0"})),
        (0, response(200, {"status": "bad", "service": "afos-api", "version": "0.1.0"})),
        (1, api_error(200, ApiErrorCode.SERVICE_UNAVAILABLE)),
        (1, api_error(503, ApiErrorCode.INTERNAL_ERROR)),
        (2, api_error(404, ApiErrorCode.INVALID_REQUEST)),
        (2, api_error(400, ApiErrorCode.INTERNAL_ERROR)),
    ],
)
def test_endpoint_contract_failures_return_two_without_stdout(
    index, replacement, tmp_path, monkeypatch, capsys
) -> None:
    snapshot, outcome = positive_artifacts(tmp_path)
    replies = [
        response(200, HealthResponse(status="ok", service="afos-api", version="0.1.0")),
        api_error(503, ApiErrorCode.SERVICE_UNAVAILABLE),
        api_error(400, ApiErrorCode.INVALID_REQUEST),
        response(200, outcome),
    ]
    replies[index] = replacement
    iterator = iter(replies)
    monkeypatch.setattr(cli, "_prepare_case", lambda _args: snapshot)
    monkeypatch.setattr(cli, "_request", lambda *_args, **_kwargs: next(iterator))
    assert cli.main(argv()) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "AFOS_GOVERNED_V2_SMOKE ERROR AFOS_CONTRACT\n"


def test_rule_pack_and_case_failures_are_local_and_make_zero_http_calls(
    monkeypatch, capsys
) -> None:
    calls = []

    def invalid_pack(_path):
        raise OSError(SENSITIVE_MARKER)

    monkeypatch.setattr(cli, "validate_draft_rule_pack", invalid_pack)
    monkeypatch.setattr(cli, "_request", lambda *_args, **_kwargs: calls.append("http"))
    assert cli.main(argv()) == 1
    assert calls == []
    assert SENSITIVE_MARKER not in capsys.readouterr().err

    class Blocked:
        status = CasePreparationStatus.BLOCKED
        snapshot = None

    draft = type("Draft", (), {})()
    draft.manifest = type("Manifest", (), {"pack_id": "generic", "pack_version": "1.0.0"})()
    draft.report = type(
        "Report",
        (),
        {"pack_semantic_sha256": "0" * 64, "is_structurally_valid": True, "error_count": 0},
    )()
    monkeypatch.setattr(cli, "validate_draft_rule_pack", lambda _path: draft)
    monkeypatch.setattr(cli, "prepare_pre_eligibility_case", lambda *_: Blocked())
    assert cli.main(argv()) == 1
    assert calls == []


def test_valid_v2_status_and_artifact_failures_return_two(tmp_path, monkeypatch, capsys) -> None:
    snapshot, outcome = positive_artifacts(tmp_path)
    baseline = json.loads(outcome.model_dump_json())
    mutations = []
    for field in ("resolution_record", "evaluation", "dossier", "markdown"):
        payload = json.loads(json.dumps(baseline))
        payload[field] = None
        mutations.append(payload)
    for status in ("NOT_FOUND", "BLOCKED"):
        payload = json.loads(json.dumps(baseline))
        payload["status"] = status
        mutations.append(payload)
    payload = json.loads(json.dumps(baseline))
    payload["minimum_assurance_level"] = "PROVISIONAL"
    mutations.append(payload)
    payload = json.loads(json.dumps(baseline))
    payload["dossier"]["assurance_level"] = "PROVISIONAL"
    mutations.append(payload)
    payload = json.loads(json.dumps(baseline))
    payload["dossier"]["pre_eligibility_dossier_sha256"] = "0" * 64
    mutations.append(payload)
    payload = json.loads(json.dumps(baseline))
    payload["evaluation"]["case_id"] = "different-case"
    mutations.append(payload)
    payload = json.loads(json.dumps(baseline))
    payload["evaluation"]["missing_fact_paths"] = ["different.fact"]
    mutations.append(payload)
    payload = json.loads(json.dumps(baseline))
    payload["markdown"] += "\nchanged"
    mutations.append(payload)

    monkeypatch.setattr(cli, "_prepare_case", lambda _args: snapshot)
    for mutated in mutations:
        replies = iter(
            (
                response(200, HealthResponse(status="ok", service="afos-api", version="0.1.0")),
                api_error(503, ApiErrorCode.SERVICE_UNAVAILABLE),
                api_error(400, ApiErrorCode.INVALID_REQUEST),
                response(200, mutated),
            )
        )
        def next_reply(*_args, _replies=replies, **_kwargs):
            return next(_replies)

        monkeypatch.setattr(cli, "_request", next_reply)
        assert cli.main(argv()) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err == "AFOS_GOVERNED_V2_SMOKE ERROR AFOS_CONTRACT\n"


@pytest.mark.parametrize("status", [201, 400, 404, 503])
def test_valid_v2_requires_http_200(status, tmp_path) -> None:
    snapshot, outcome = positive_artifacts(tmp_path)
    with pytest.raises(cli._ContractFailure):
        cli._verify_outcome(response(status, outcome), snapshot)


def test_markdown_byte_limit_is_enforced_after_valid_model(tmp_path, monkeypatch) -> None:
    snapshot, outcome = positive_artifacts(tmp_path)
    assert outcome.markdown is not None
    monkeypatch.setattr(cli, "MAX_MARKDOWN_BYTES", 1)
    with pytest.raises(cli._ContractFailure):
        cli._verify_outcome(response(200, outcome), snapshot)


class _WriteBuffer:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def write(self, content):
        self.calls.append(content)
        if self.error is not None:
            raise self.error
        return self.result


@pytest.mark.parametrize("result", [None, 0, True])
def test_stdout_none_short_and_non_exact_integer_writes_fail(result, monkeypatch) -> None:
    buffer = _WriteBuffer(result=result)
    monkeypatch.setattr(sys, "stdout", _BinaryStdout(buffer))
    with pytest.raises(cli._LocalFailure) as captured:
        cli._write_stdout("complete\n")
    assert captured.value.reason == "OUTPUT"
    assert buffer.calls == [b"complete\n"]


def test_stdout_exception_and_size_limit_are_sanitized(monkeypatch) -> None:
    buffer = _WriteBuffer(error=OSError(SENSITIVE_MARKER))
    monkeypatch.setattr(sys, "stdout", _BinaryStdout(buffer))
    with pytest.raises(cli._LocalFailure):
        cli._write_stdout("complete\n")
    monkeypatch.setattr(cli, "MAX_STDOUT_BYTES", 1)
    with pytest.raises(cli._LocalFailure):
        cli._write_stdout("complete\n")


def test_error_labels_are_static_and_never_leak_marker(capsys) -> None:
    for reason in (*cli._ERRORS, SENSITIVE_MARKER):
        cli._write_error(reason)
    captured = capsys.readouterr()
    assert captured.out == ""
    assert SENSITIVE_MARKER not in captured.err
    assert all(line in {*cli._ERRORS.values()} for line in captured.err.splitlines())


def test_operational_module_has_no_forbidden_runtime_capabilities() -> None:
    source = Path(cli.__file__).read_text(encoding="utf-8")
    forbidden = (
        "subprocess",
        "os.environ",
        "getenv(",
        "datetime.now",
        "date.today",
        "random",
        "requests",
        "httpx",
        "uvicorn",
        "open(",
        "write_text",
        "write_bytes",
    )
    assert all(marker not in source for marker in forbidden)
