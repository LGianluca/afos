from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pre_eligibility_api_builders import api_json, api_registry
from release_registry_builders import registry
from test_pre_eligibility_governance import governed_inputs
from test_release_registry_governance import registry as governed_registry

from app.adapters.release_registry_json_file import (
    RegistryAdapterError,
    RegistryAdapterErrorCode,
)
from app.api.v1.registry_provider import StaticRegistryProvider
from app.main import (
    GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE,
    REGISTRY_PATH_ENVIRONMENT_VARIABLE,
    create_app,
    create_configured_app,
)

URL = "/v1/pre-eligibility/dossiers"
V2_URL = "/v2/pre-eligibility/dossiers"
JSON_HEADERS = {"content-type": "application/json"}
HEALTH_PAYLOAD = {
    "status": "ok",
    "service": "afos-api",
    "version": "0.1.0",
}


class CountingEnvironment(Mapping[str, str]):
    def __init__(self, values: Mapping[str, str]) -> None:
        self._values = dict(values)
        self.reads = {
            REGISTRY_PATH_ENVIRONMENT_VARIABLE: 0,
            GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE: 0,
        }

    def __getitem__(self, key: str) -> str:
        self.reads[key] += 1
        return self._values[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)


def write_registry(path: Path, value=None) -> Path:
    selected = api_registry() if value is None else value
    path.write_text(selected.model_dump_json(), encoding="utf-8")
    return path


def write_governed_registry(path: Path, value) -> Path:
    path.write_text(value.model_dump_json(), encoding="utf-8")
    return path


def post(client: TestClient, body: str | None = None):
    return client.post(URL, content=body or api_json(), headers=JSON_HEADERS)


def test_health_is_unchanged_with_and_without_registry() -> None:
    for application in (create_app(), create_app(registry=api_registry())):
        response = TestClient(application).get("/health")
        assert response.status_code == 200
        assert response.json() == HEALTH_PAYLOAD


def test_create_app_does_not_read_registry_environment_or_store_provider_in_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class HostileRegistryEnvironment(dict):
        def get(self, key, default=None):
            if key in {
                REGISTRY_PATH_ENVIRONMENT_VARIABLE,
                GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE,
            }:
                raise AssertionError("create_app must not read registry environment")
            return super().get(key, default)

    monkeypatch.setattr(os, "environ", HostileRegistryEnvironment(os.environ))
    application = create_app()
    assert application.state._state == {}
    route_paths = {
        path
        for route in application.routes
        if isinstance((path := getattr(route, "path", None)), str)
    }
    assert route_paths >= {
        "/health",
        "/openapi.json",
        URL,
        V2_URL,
    }
    assert set(application.openapi()["paths"]) >= {"/health", URL, V2_URL}


def test_unconfigured_app_returns_static_503_for_dossier() -> None:
    response = post(TestClient(create_app()))
    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"


@pytest.mark.parametrize(
    ("environ", "code"),
    [
        ({}, RegistryAdapterErrorCode.CONFIGURATION_MISSING),
        ({REGISTRY_PATH_ENVIRONMENT_VARIABLE: ""}, RegistryAdapterErrorCode.PATH_INVALID),
        (
            {REGISTRY_PATH_ENVIRONMENT_VARIABLE: "relative.json"},
            RegistryAdapterErrorCode.PATH_INVALID,
        ),
    ],
)
def test_configured_bootstrap_fails_closed(environ, code) -> None:
    with pytest.raises(RegistryAdapterError) as raised:
        create_configured_app(environ)
    assert raised.value.code is code


def test_environment_is_read_once_without_mutating_process_environment(
    tmp_path: Path,
) -> None:
    path = write_registry(tmp_path / "registry.json")
    supplied = CountingEnvironment({REGISTRY_PATH_ENVIRONMENT_VARIABLE: str(path)})
    before = dict(os.environ)
    application = create_configured_app(supplied)
    assert supplied.reads == {
        REGISTRY_PATH_ENVIRONMENT_VARIABLE: 1,
        GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE: 1,
    }
    assert dict(os.environ) == before
    assert post(TestClient(application)).status_code == 200


def test_configured_bootstrap_supports_each_registry_independently_and_together(
    tmp_path: Path,
) -> None:
    legacy_path = write_registry(tmp_path / "legacy.json")
    governed_root = tmp_path / "governed-root"
    governed_root.mkdir()
    governed = governed_registry(governed_root)
    governed_path = write_governed_registry(tmp_path / "governed.json", governed)
    case_root = tmp_path / "case"
    case_root.mkdir()
    case, _ = governed_inputs(case_root)
    v2_body = {
        "schema_version": "afos.pre-eligibility-api-request/v1",
        "snapshot": case.model_dump(mode="json"),
    }

    only_legacy = TestClient(
        create_configured_app({REGISTRY_PATH_ENVIRONMENT_VARIABLE: str(legacy_path)})
    )
    assert post(only_legacy).status_code == 200
    assert only_legacy.post(V2_URL, json=v2_body).status_code == 503

    only_governed = TestClient(
        create_configured_app(
            {GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE: str(governed_path)}
        )
    )
    assert post(only_governed).status_code == 503
    governed_response = only_governed.post(V2_URL, json=v2_body)
    assert governed_response.status_code == 200
    assert governed_response.json()["status"] == "COMPLETED"
    assert governed_response.json()["dossier"]["assurance_level"] == "HUMAN_CONFIRMED"

    both = TestClient(
        create_configured_app(
            {
                GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE: str(governed_path),
                REGISTRY_PATH_ENVIRONMENT_VARIABLE: str(legacy_path),
            }
        )
    )
    assert post(both).status_code == 200
    assert both.post(V2_URL, json=v2_body).status_code == 200


def test_configured_bootstrap_is_independent_of_environment_iteration_order(
    tmp_path: Path,
) -> None:
    legacy_path = write_registry(tmp_path / "legacy.json")
    governed_root = tmp_path / "governed-root"
    governed_root.mkdir()
    governed_path = write_governed_registry(
        tmp_path / "governed.json", governed_registry(governed_root)
    )
    forward = {
        REGISTRY_PATH_ENVIRONMENT_VARIABLE: str(legacy_path),
        GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE: str(governed_path),
    }
    reverse = dict(reversed(tuple(forward.items())))
    assert create_configured_app(forward).openapi() == create_configured_app(reverse).openapi()


def test_each_configured_path_fails_closed_even_when_the_other_is_valid(
    tmp_path: Path,
) -> None:
    legacy_path = write_registry(tmp_path / "legacy.json")
    governed_root = tmp_path / "governed-root"
    governed_root.mkdir()
    governed_path = write_governed_registry(
        tmp_path / "governed.json", governed_registry(governed_root)
    )
    missing = tmp_path / "missing.json"
    for environ in (
        {
            REGISTRY_PATH_ENVIRONMENT_VARIABLE: str(legacy_path),
            GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE: str(missing),
        },
        {
            REGISTRY_PATH_ENVIRONMENT_VARIABLE: str(missing),
            GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE: str(governed_path),
        },
    ):
        with pytest.raises(RegistryAdapterError) as raised:
            create_configured_app(environ)
        assert raised.value.code is RegistryAdapterErrorCode.FILE_UNAVAILABLE


def test_configured_bootstrap_rejects_cross_version_registries(tmp_path: Path) -> None:
    legacy_path = write_registry(tmp_path / "legacy.json")
    governed_root = tmp_path / "governed-root"
    governed_root.mkdir()
    governed_path = write_governed_registry(
        tmp_path / "governed.json", governed_registry(governed_root)
    )
    for variable, path in (
        (REGISTRY_PATH_ENVIRONMENT_VARIABLE, governed_path),
        (GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE, legacy_path),
    ):
        with pytest.raises(RegistryAdapterError) as raised:
            create_configured_app({variable: str(path)})
        assert raised.value.code is RegistryAdapterErrorCode.REGISTRY_INCOHERENT


@pytest.mark.parametrize(
    "configured_path", ["", " \t\r\n", "relative.json", "bad\x00path"]
)
@pytest.mark.parametrize(
    "variable",
    [REGISTRY_PATH_ENVIRONMENT_VARIABLE, GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE],
)
def test_each_environment_path_rejects_invalid_text(variable, configured_path) -> None:
    with pytest.raises(RegistryAdapterError) as raised:
        create_configured_app({variable: configured_path})
    assert raised.value.code is RegistryAdapterErrorCode.PATH_INVALID


def test_only_relevant_loaders_run_and_first_loader_failure_stops_bootstrap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.main as composition

    legacy = api_registry()
    calls: list[str] = []

    def load_legacy(_path):
        calls.append("v0")
        return legacy

    def reject_governed(_path):
        calls.append("v1")
        raise AssertionError("governed loader must not run")

    monkeypatch.setattr(composition, "load_release_registry_json_file", load_legacy)
    monkeypatch.setattr(
        composition, "load_governed_release_registry_json_file", reject_governed
    )
    create_configured_app({REGISTRY_PATH_ENVIRONMENT_VARIABLE: "C:/legacy.json"})
    assert calls == ["v0"]

    calls.clear()
    governed_root = tmp_path / "governed-root"
    governed_root.mkdir()
    governed = governed_registry(governed_root)

    def reject_legacy(_path):
        calls.append("v0")
        raise AssertionError("legacy loader must not run")

    def load_governed(_path):
        calls.append("v1")
        return governed

    monkeypatch.setattr(composition, "load_release_registry_json_file", reject_legacy)
    monkeypatch.setattr(
        composition, "load_governed_release_registry_json_file", load_governed
    )
    create_configured_app(
        {GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE: "C:/governed.json"}
    )
    assert calls == ["v1"]

    calls.clear()

    def fail_legacy(_path):
        calls.append("v0")
        raise RegistryAdapterError(RegistryAdapterErrorCode.REGISTRY_INCOHERENT)

    monkeypatch.setattr(composition, "load_release_registry_json_file", fail_legacy)
    with pytest.raises(RegistryAdapterError):
        create_configured_app(
            {
                REGISTRY_PATH_ENVIRONMENT_VARIABLE: "C:/legacy.json",
                GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE: "C:/governed.json",
            }
        )
    assert calls == ["v0"]


def test_foreign_loader_failures_are_sanitized_and_no_partial_app_is_created(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.main as composition

    marker = "C:/private/customer-registry-loader.json"
    calls: list[str] = []

    def create_partial_app(*_args, **_kwargs):
        calls.append("create_app")
        raise AssertionError("partial snapshots must not reach create_app")

    def explode_legacy(_path):
        calls.append("v0")
        raise RuntimeError(marker)

    monkeypatch.setattr(composition, "create_app", create_partial_app)
    monkeypatch.setattr(composition, "load_release_registry_json_file", explode_legacy)
    with pytest.raises(RegistryAdapterError) as raised:
        create_configured_app({REGISTRY_PATH_ENVIRONMENT_VARIABLE: "C:/legacy.json"})
    assert raised.value.code is RegistryAdapterErrorCode.REGISTRY_INCOHERENT
    assert marker not in str(raised.value)
    assert calls == ["v0"]

    calls.clear()

    def load_legacy(_path):
        calls.append("v0")
        return api_registry()

    def explode_governed(_path):
        calls.append("v1")
        raise RuntimeError(marker)

    monkeypatch.setattr(composition, "load_release_registry_json_file", load_legacy)
    monkeypatch.setattr(
        composition, "load_governed_release_registry_json_file", explode_governed
    )
    with pytest.raises(RegistryAdapterError) as raised:
        create_configured_app(
            {
                REGISTRY_PATH_ENVIRONMENT_VARIABLE: "C:/legacy.json",
                GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE: "C:/governed.json",
            }
        )
    assert raised.value.code is RegistryAdapterErrorCode.REGISTRY_INCOHERENT
    assert marker not in str(raised.value)
    assert calls == ["v0", "v1"]


def test_mutated_static_loader_error_is_rebuilt_from_its_exact_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.main as composition

    marker = "C:/private/mutated-adapter-error.json"

    def explode(_path):
        error = RegistryAdapterError(RegistryAdapterErrorCode.FILE_UNAVAILABLE)
        error.args = (marker,)
        raise error

    monkeypatch.setattr(composition, "load_release_registry_json_file", explode)
    with pytest.raises(RegistryAdapterError) as raised:
        create_configured_app({REGISTRY_PATH_ENVIRONMENT_VARIABLE: "C:/legacy.json"})
    assert raised.value.code is RegistryAdapterErrorCode.FILE_UNAVAILABLE
    assert str(raised.value) == "server-controlled registry file is unavailable"
    assert marker not in str(raised.value)
    assert raised.value.__cause__ is None


def test_hostile_environment_mapping_is_sanitized() -> None:
    marker = "C:/private/customer-registry.json"

    class HostileEnvironment(dict):
        def get(self, _key, _default=None):
            raise RuntimeError(marker)

    with pytest.raises(RegistryAdapterError) as raised:
        create_configured_app(HostileEnvironment())
    assert raised.value.code is RegistryAdapterErrorCode.PATH_INVALID
    assert marker not in str(raised.value)


@pytest.mark.parametrize("configured_path", [object(), 42])
@pytest.mark.parametrize(
    "variable",
    [REGISTRY_PATH_ENVIRONMENT_VARIABLE, GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE],
)
def test_non_string_environment_value_is_path_invalid(
    variable: str, configured_path: object
) -> None:
    with pytest.raises(RegistryAdapterError) as raised:
        create_configured_app(
            {variable: configured_path}  # type: ignore[dict-item]
        )
    assert raised.value.code is RegistryAdapterErrorCode.PATH_INVALID


@pytest.mark.parametrize(
    "variable",
    [REGISTRY_PATH_ENVIRONMENT_VARIABLE, GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE],
)
def test_hostile_string_subclass_is_rejected_without_invoking_protocol(variable: str) -> None:
    marker = "C:/private/subclass-registry.json"

    class HostileString(str):
        def strip(self, *_args, **_kwargs):
            raise RuntimeError(marker)

    with pytest.raises(RegistryAdapterError) as raised:
        create_configured_app({variable: HostileString("registry.json")})
    assert raised.value.code is RegistryAdapterErrorCode.PATH_INVALID
    assert marker not in str(raised.value)


def test_file_is_read_once_and_changes_after_bootstrap_have_no_effect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_registry(tmp_path / "registry.json")
    original_open = os.open
    opens = 0

    def counted_open(target, flags):
        nonlocal opens
        opens += 1
        return original_open(target, flags)

    monkeypatch.setattr(os, "open", counted_open)
    application = create_configured_app(
        {REGISTRY_PATH_ENVIRONMENT_VARIABLE: str(path)}
    )
    assert opens == 1
    path.write_bytes(b"not a registry")
    client = TestClient(application)
    first = post(client)
    second = post(client)
    assert first.status_code == second.status_code == 200
    assert first.content == second.content
    assert opens == 1


def test_two_apps_use_distinct_registries_and_openapi_caches() -> None:
    first_registry = registry(registry_id="registry-first")
    second_registry = registry(registry_id="registry-second")
    first_app = create_app(registry=first_registry)
    second_app = create_app(registry=second_registry)
    first = post(TestClient(first_app)).json()
    second = post(TestClient(second_app)).json()
    assert first["resolution_record"]["registry_sha256"] == first_registry.registry_sha256
    assert second["resolution_record"]["registry_sha256"] == second_registry.registry_sha256
    assert first_registry.registry_sha256 != second_registry.registry_sha256

    first_schema = first_app.openapi()
    second_schema = second_app.openapi()
    assert first_schema is first_app.openapi_schema
    assert second_schema is second_app.openapi_schema
    assert first_schema is not second_schema
    first_schema["x-test-marker"] = True
    assert "x-test-marker" not in second_schema


def test_static_provider_returns_one_frozen_snapshot() -> None:
    provider = StaticRegistryProvider(api_registry())
    assert provider() is provider()
    with pytest.raises(FrozenInstanceError):
        provider.registry = api_registry()
