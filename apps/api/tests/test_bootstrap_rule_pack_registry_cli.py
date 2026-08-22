from __future__ import annotations

import json
from pathlib import Path

import pytest

import app.cli.bootstrap_rule_pack_registry as cli
from app.rule_packs.registry_bootstrap import (
    RegistryBootstrapDisposition,
    RegistryBootstrapError,
    RegistryBootstrapErrorCode,
    RegistryBootstrapResult,
)


def _arguments(tmp_path: Path) -> tuple[str, ...]:
    return (
        "--approval-dir",
        str(tmp_path / "approval"),
        "--release-dir",
        str(tmp_path / "release"),
        "--registry-dir",
        str(tmp_path / "registry-authority"),
        "--pack-root",
        str(tmp_path / "pack"),
        "--output",
        str(tmp_path / "registry.json"),
    )


def _result(disposition: RegistryBootstrapDisposition) -> RegistryBootstrapResult:
    return RegistryBootstrapResult(
        disposition=disposition,
        registry_id="registry-001",
        registry_sha256="1" * 64,
        registry_entry_id="entry-001",
        registry_entry_sha256="2" * 64,
        release_id="release-001",
        release_sha256="3" * 64,
        executable_rule_pack_sha256="4" * 64,
        byte_length=123,
    )


def test_help_is_available_without_bootstrap(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(("--help",)) == 0
    captured = capsys.readouterr()
    assert "--approval-dir" in captured.out
    assert "--registry-dir" in captured.out
    assert "--registry-id" not in captured.out
    assert "--activation-status" not in captured.out
    assert captured.err == ""


@pytest.mark.parametrize(
    "disposition",
    [RegistryBootstrapDisposition.INSTALLED, RegistryBootstrapDisposition.ALREADY_IDENTICAL],
)
def test_success_is_deterministic_and_sanitized(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    disposition: RegistryBootstrapDisposition,
) -> None:
    monkeypatch.setattr(
        cli, "bootstrap_authoritative_registry", lambda _request: _result(disposition)
    )
    assert cli.main(_arguments(tmp_path)) == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["status"] == "OK"
    assert payload["disposition"] == disposition
    assert str(tmp_path) not in captured.out
    assert captured.err == ""


def test_invalid_or_conflicting_inputs_have_static_error_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    marker = str(tmp_path / "private-customer-path")

    def fail(_request):
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_CONFLICT)

    monkeypatch.setattr(cli, "bootstrap_authoritative_registry", fail)
    assert cli.main(_arguments(tmp_path)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.ERROR_OUTPUT + "\n"
    assert marker not in captured.err
    assert cli.main(("--unknown", marker)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == cli.ERROR_OUTPUT + "\n"
