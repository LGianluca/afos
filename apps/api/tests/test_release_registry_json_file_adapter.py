from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest
from release_registry_builders import registry

from app.adapters import release_registry_json_file as adapter
from app.adapters.release_registry_json_file import (
    MAX_REGISTRY_FILE_BYTES,
    REGISTRY_ADAPTER_ERROR_MESSAGES,
    RegistryAdapterError,
    RegistryAdapterErrorCode,
    load_release_registry_json_file,
)


def write_registry(path: Path, content: bytes | None = None) -> Path:
    payload = registry().model_dump_json().encode("utf-8") if content is None else content
    path.write_bytes(payload)
    return path


def assert_error(path: Path, expected: RegistryAdapterErrorCode) -> RegistryAdapterError:
    with pytest.raises(RegistryAdapterError) as raised:
        load_release_registry_json_file(path)
    assert raised.value.code is expected
    assert str(raised.value) == REGISTRY_ADAPTER_ERROR_MESSAGES[expected]
    return raised.value


def test_loads_valid_registry_and_static_round_trip(tmp_path: Path) -> None:
    expected = registry()
    path = write_registry(tmp_path / "registry.json", expected.model_dump_json().encode())
    loaded = load_release_registry_json_file(path)
    assert loaded == expected
    assert loaded is not expected


def test_reads_file_exactly_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write_registry(tmp_path / "registry.json")
    original = os.open
    calls = 0

    def counted_open(target, flags):
        nonlocal calls
        calls += 1
        return original(target, flags)

    monkeypatch.setattr(adapter.os, "open", counted_open)
    load_release_registry_json_file(path)
    assert calls == 1


def test_rejects_path_replaced_between_validation_and_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_registry(tmp_path / "registry.json")
    replacement = write_registry(tmp_path / "replacement.json")
    original = os.open

    def replacing_open(target, flags):
        path.unlink()
        replacement.replace(path)
        return original(target, flags)

    monkeypatch.setattr(adapter.os, "open", replacing_open)
    assert_error(path, RegistryAdapterErrorCode.FILE_UNSAFE)


def _changed_metadata(metadata, **updates):
    values = {
        "st_mode": metadata.st_mode,
        "st_dev": metadata.st_dev,
        "st_ino": metadata.st_ino,
        "st_file_attributes": getattr(metadata, "st_file_attributes", 0),
        **updates,
    }
    return SimpleNamespace(**values)


def test_rejects_descriptor_that_is_not_regular(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_registry(tmp_path / "registry.json")
    original = os.fstat
    monkeypatch.setattr(
        adapter.os,
        "fstat",
        lambda descriptor: _changed_metadata(original(descriptor), st_mode=stat.S_IFDIR),
    )
    assert_error(path, RegistryAdapterErrorCode.FILE_UNSAFE)


def test_rejects_lstat_and_fstat_identity_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_registry(tmp_path / "registry.json")
    original = os.fstat
    monkeypatch.setattr(
        adapter.os,
        "fstat",
        lambda descriptor: _changed_metadata(
            original(descriptor), st_ino=original(descriptor).st_ino + 1
        ),
    )
    assert_error(path, RegistryAdapterErrorCode.FILE_UNSAFE)


def test_rejects_reparse_point_detected_after_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_registry(tmp_path / "registry.json")
    original = Path.lstat
    target_calls = 0

    def staged_lstat(self: Path):
        nonlocal target_calls
        metadata = original(self)
        if self == path:
            target_calls += 1
            if target_calls == 2:
                return _changed_metadata(metadata, st_file_attributes=0x400)
        return metadata

    monkeypatch.setattr(Path, "lstat", staged_lstat)
    assert_error(path, RegistryAdapterErrorCode.FILE_UNSAFE)


def test_exact_file_limit_is_accepted_and_plus_one_is_rejected(tmp_path: Path) -> None:
    payload = registry().model_dump_json().encode("utf-8")
    exact = payload + b" " * (MAX_REGISTRY_FILE_BYTES - len(payload))
    assert load_release_registry_json_file(write_registry(tmp_path / "exact.json", exact))
    too_large = exact + b" "
    assert_error(
        write_registry(tmp_path / "too-large.json", too_large),
        RegistryAdapterErrorCode.FILE_TOO_LARGE,
    )


def test_rejects_missing_file_directory_and_relative_path(tmp_path: Path) -> None:
    assert_error(tmp_path / "missing.json", RegistryAdapterErrorCode.FILE_UNAVAILABLE)
    assert_error(tmp_path, RegistryAdapterErrorCode.FILE_UNSAFE)
    assert_error(Path("relative.json"), RegistryAdapterErrorCode.PATH_INVALID)


def test_rejects_symlink_portably(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = write_registry(tmp_path / "target.json")
    link = tmp_path / "registry-link.json"
    try:
        link.symlink_to(target)
    except OSError:
        write_registry(link)
        monkeypatch.setattr(
            adapter,
            "_metadata_is_link_or_reparse",
            lambda _metadata: True,
        )
    assert_error(link, RegistryAdapterErrorCode.FILE_UNSAFE)


def test_rejects_simulated_junction_or_reparse_point(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_registry(tmp_path / "registry.json")
    monkeypatch.setattr(
        adapter,
        "_metadata_is_link_or_reparse",
        lambda _metadata: True,
    )
    assert_error(path, RegistryAdapterErrorCode.FILE_UNSAFE)


def test_rejects_multiply_linked_registry_file(tmp_path: Path) -> None:
    path = write_registry(tmp_path / "registry.json")
    alias = tmp_path / "registry-alias.json"
    try:
        os.link(path, alias)
    except OSError:
        pytest.skip("hard links are unavailable")
    assert_error(path, RegistryAdapterErrorCode.FILE_UNSAFE)


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"\xff", RegistryAdapterErrorCode.UTF8_INVALID),
        (b"\xef\xbb\xbf{}", RegistryAdapterErrorCode.UTF8_BOM_FORBIDDEN),
        (b"", RegistryAdapterErrorCode.JSON_INVALID),
        (b"{", RegistryAdapterErrorCode.JSON_INVALID),
        (b"{} trailing", RegistryAdapterErrorCode.JSON_INVALID),
        (b"[]", RegistryAdapterErrorCode.JSON_INVALID),
        (b'"value"', RegistryAdapterErrorCode.JSON_INVALID),
        (b"null", RegistryAdapterErrorCode.JSON_INVALID),
        (b'{"a":1,"a":2}', RegistryAdapterErrorCode.JSON_INVALID),
        (b'{"a":{"b":1,"b":2}}', RegistryAdapterErrorCode.JSON_INVALID),
        (b'{"a":NaN}', RegistryAdapterErrorCode.JSON_INVALID),
        (b'{"a":Infinity}', RegistryAdapterErrorCode.JSON_INVALID),
        (b'{"a":-Infinity}', RegistryAdapterErrorCode.JSON_INVALID),
        (b'{"a":1e999}', RegistryAdapterErrorCode.JSON_INVALID),
        (b'{"a":-1e999}', RegistryAdapterErrorCode.JSON_INVALID),
    ],
)
def test_rejects_invalid_encoding_and_restricted_json(
    tmp_path: Path, content: bytes, code: RegistryAdapterErrorCode
) -> None:
    assert_error(write_registry(tmp_path / "registry.json", content), code)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda value: value.update(schema_version="wrong"),
        lambda value: value.update(extra="forbidden"),
        lambda value: value.update(registry_sha256="0" * 64),
        lambda value: value["entries"][0].update(measure_id="IT.PIE.OTHER"),
        lambda value: value["entries"][0]["rule_pack_release"].update(release_id="other-release"),
        lambda value: value["entries"][0]["executable_rule_pack"].update(
            release_id="other-release"
        ),
    ],
)
def test_rejects_incoherent_registry_contracts(tmp_path: Path, mutate) -> None:
    value = json.loads(registry().model_dump_json())
    mutate(value)
    assert_error(
        write_registry(tmp_path / "registry.json", json.dumps(value).encode()),
        RegistryAdapterErrorCode.REGISTRY_INCOHERENT,
    )


def test_errors_are_static_and_do_not_leak_path(tmp_path: Path) -> None:
    marker = "private-customer-registry-secret.json"
    error = assert_error(tmp_path / marker, RegistryAdapterErrorCode.FILE_UNAVAILABLE)
    assert marker not in str(error)


def test_path_with_nul_is_sanitized() -> None:
    error = assert_error(
        Path("C:\\private\x00registry.json"), RegistryAdapterErrorCode.PATH_INVALID
    )
    assert "private" not in str(error)
