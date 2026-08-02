from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pre_eligibility_api_builders import api_json, api_registry
from release_registry_builders import registry

from afos_api.adapters.release_registry_json_file import (
    RegistryAdapterError,
    RegistryAdapterErrorCode,
)
from afos_api.main import (
    REGISTRY_PATH_ENVIRONMENT_VARIABLE,
    create_app,
    create_configured_app,
)
from afos_api.routes.registry_provider import StaticRegistryProvider

URL = "/v1/pre-eligibility/dossiers"
JSON_HEADERS = {"content-type": "application/json"}
HEALTH_PAYLOAD = {
    "status": "ok",
    "service": "afos-api",
    "version": "0.1.0",
}


class CountingEnvironment(Mapping[str, str]):
    def __init__(self, value: str) -> None:
        self._values = {REGISTRY_PATH_ENVIRONMENT_VARIABLE: value}
        self.reads = 0

    def __getitem__(self, key: str) -> str:
        self.reads += 1
        return self._values[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)


def write_registry(path: Path, value=None) -> Path:
    selected = api_registry() if value is None else value
    path.write_text(selected.model_dump_json(), encoding="utf-8")
    return path


def post(client: TestClient, body: str | None = None):
    return client.post(URL, content=body or api_json(), headers=JSON_HEADERS)


def test_health_is_unchanged_with_and_without_registry() -> None:
    for application in (create_app(), create_app(registry=api_registry())):
        response = TestClient(application).get("/health")
        assert response.status_code == 200
        assert response.json() == HEALTH_PAYLOAD


def test_unconfigured_app_returns_static_500_for_dossier() -> None:
    response = post(TestClient(create_app()))
    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL_ERROR"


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
    supplied = CountingEnvironment(str(path))
    before = dict(os.environ)
    application = create_configured_app(supplied)
    assert supplied.reads == 1
    assert dict(os.environ) == before
    assert post(TestClient(application)).status_code == 200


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
def test_non_string_environment_value_is_path_invalid(configured_path: object) -> None:
    with pytest.raises(RegistryAdapterError) as raised:
        create_configured_app(
            {REGISTRY_PATH_ENVIRONMENT_VARIABLE: configured_path}  # type: ignore[dict-item]
        )
    assert raised.value.code is RegistryAdapterErrorCode.PATH_INVALID


def test_hostile_string_subclass_is_rejected_without_invoking_protocol() -> None:
    marker = "C:/private/subclass-registry.json"

    class HostileString(str):
        def strip(self, *_args, **_kwargs):
            raise RuntimeError(marker)

    with pytest.raises(RegistryAdapterError) as raised:
        create_configured_app(
            {REGISTRY_PATH_ENVIRONMENT_VARIABLE: HostileString("registry.json")}
        )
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
