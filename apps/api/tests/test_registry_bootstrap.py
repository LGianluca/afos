from __future__ import annotations

import hashlib
import json
import os
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
import test_piemonte_governed_registry_artifacts_cli as registry_fixture

import app.rule_packs.piemonte_governed_registry_artifacts_cli as artifacts
import app.rule_packs.registry_bootstrap as bootstrap
from app.models.release_registry import RulePackReleaseActivationStatus
from app.rule_packs.registry_bootstrap import (
    RegistryBootstrapDisposition,
    RegistryBootstrapError,
    RegistryBootstrapErrorCode,
    RegistryBootstrapRequest,
    bootstrap_authoritative_registry,
    build_authoritative_registry_snapshot,
    install_registry_snapshot,
)
from app.rule_packs.release_registry_governance import (
    RulePackReleaseRegistryEntryV1,
    RulePackReleaseRegistryV1,
    registry_entry_v1_record_sha256,
    registry_v1_record_sha256,
)


def _canonical(value: object) -> bytes:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json", warnings="error")
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode("utf-8")


def _manifest(root: Path, names: tuple[str, ...]) -> None:
    content = "".join(
        f"{hashlib.sha256((root / name).read_bytes()).hexdigest()}  {name}\n" for name in names
    )
    (root / "SHA256SUMS.txt").write_text(content, encoding="ascii", newline="\n")


def _registry_directory(
    root: Path,
    approval: Path,
    release: Path,
    approval_record,
    outcome,
) -> tuple[RulePackReleaseRegistryV1, bytes]:
    rule_pack_release = outcome.rule_pack_release
    executable_pack = outcome.executable_rule_pack
    assert approval_record is not None
    assert rule_pack_release is not None
    assert executable_pack is not None
    entry_values = {
        "schema_version": "afos.rule-pack-release-registry-entry/v1",
        "registry_entry_id": registry_fixture.TEST_ENTRY_ID,
        "measure_id": executable_pack.measure_id,
        "measure_version": executable_pack.measure_version,
        "pack_id": executable_pack.pack_id,
        "pack_version": executable_pack.pack_version,
        "release_id": executable_pack.release_id,
        "release_sha256": executable_pack.release_sha256,
        "draft_pack_semantic_sha256": executable_pack.draft_pack_semantic_sha256,
        "executable_rule_pack_sha256": executable_pack.executable_rule_pack_sha256,
        "approval_record_id": approval_record.approval_record_id,
        "approval_record_sha256": approval_record.approval_record_sha256,
        "governance_profile": executable_pack.governance_profile,
        "assurance_level": executable_pack.assurance_level,
        "approval_status": executable_pack.approval_status,
        "activation_status": RulePackReleaseActivationStatus.ACTIVE,
        "active_from": date(2026, 8, 3),
        "active_to": date(2026, 12, 31),
        "approval_record": approval_record,
        "rule_pack_release": rule_pack_release,
        "executable_rule_pack": executable_pack,
    }
    entry = RulePackReleaseRegistryEntryV1(
        **entry_values,
        registry_entry_sha256=registry_entry_v1_record_sha256(**entry_values),
    )
    registry_values = {
        "schema_version": "afos.rule-pack-release-registry/v1",
        "registry_id": registry_fixture.TEST_REGISTRY_ID,
        "entries": (entry,),
    }
    registry = RulePackReleaseRegistryV1(
        **registry_values,
        registry_sha256=registry_v1_record_sha256(**registry_values),
    )
    root.mkdir()
    copies = (
        (approval / artifacts.APPROVAL_ARTIFACTS[10]).read_bytes(),
        *((release / name).read_bytes() for name in artifacts.RELEASE_ARTIFACTS[1:4]),
        _canonical(entry),
        _canonical(registry),
    )
    for name, content in zip(bootstrap.REGISTRY_ARTIFACTS, copies, strict=True):
        (root / name).write_bytes(content)
    _manifest(root, bootstrap.REGISTRY_ARTIFACTS)
    return registry, copies[-1]


@pytest.fixture
def authoritative_request(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    approval = tmp_path / "approval-TEST"
    chain = registry_fixture.release_fixture._approval_directory(approval)
    release = tmp_path / "release-TEST"
    outcome = registry_fixture._release_directory(release, approval, chain)
    approval_record = chain["approval"].approval_record
    assert approval_record is not None
    registry_root = tmp_path / "registry-TEST"
    registry, encoded = _registry_directory(
        registry_root, approval, release, approval_record, outcome
    )
    entry = registry.entries[0]
    rule_pack_release = outcome.rule_pack_release
    executable_pack = outcome.executable_rule_pack
    assert approval_record is not None
    assert rule_pack_release is not None
    assert executable_pack is not None
    monkeypatch.setattr(artifacts, "EXPECTED_RELEASE_ID", registry_fixture.TEST_RELEASE_ID)
    monkeypatch.setattr(artifacts, "EXPECTED_RELEASE_SHA256", rule_pack_release.release_sha256)
    monkeypatch.setattr(
        artifacts,
        "EXPECTED_EXECUTABLE_RULE_PACK_SHA256",
        executable_pack.executable_rule_pack_sha256,
    )
    monkeypatch.setattr(
        bootstrap, "EXPECTED_APPROVAL_RECORD_SHA256", approval_record.approval_record_sha256
    )
    monkeypatch.setattr(bootstrap, "EXPECTED_RELEASE_SHA256", rule_pack_release.release_sha256)
    monkeypatch.setattr(
        bootstrap,
        "EXPECTED_EXECUTABLE_RULE_PACK_SHA256",
        executable_pack.executable_rule_pack_sha256,
    )
    monkeypatch.setattr(bootstrap, "EXPECTED_REGISTRY_ENTRY_ID", entry.registry_entry_id)
    monkeypatch.setattr(bootstrap, "EXPECTED_REGISTRY_ENTRY_SHA256", entry.registry_entry_sha256)
    monkeypatch.setattr(bootstrap, "EXPECTED_REGISTRY_ID", registry.registry_id)
    monkeypatch.setattr(bootstrap, "EXPECTED_REGISTRY_SHA256", registry.registry_sha256)
    return (
        RegistryBootstrapRequest(
            approval_directory=approval,
            release_directory=release,
            registry_directory=registry_root,
            rule_pack_directory=registry_fixture.PACK_ROOT,
            output_path=tmp_path / "output" / "authoritative.json",
        ),
        registry,
        encoded,
    )


def _secure_publication_supported() -> bool:
    try:
        bootstrap._require_secure_publication_primitives()
        return True
    except RegistryBootstrapError:
        return False


secure_publication = pytest.mark.skipif(
    not _secure_publication_supported(), reason="secure dir-fd publication is unavailable"
)


@pytest.mark.skipif(
    _secure_publication_supported(), reason="runtime provides secure publication primitives"
)
def test_runtime_without_required_dir_fd_primitives_fails_closed(authoritative_request) -> None:
    request, _registry, encoded = authoritative_request
    assert request.output_path is not None
    request.output_path.parent.mkdir()
    with pytest.raises(RegistryBootstrapError) as raised:
        install_registry_snapshot(request.output_path, encoded)
    assert raised.value.code is RegistryBootstrapErrorCode.OUTPUT_UNSAFE
    assert not request.output_path.exists()


def test_authoritative_anchors_are_exactly_pinned() -> None:
    assert bootstrap.EXPECTED_APPROVAL_RECORD_SHA256 == (
        "8da52e5d470d74ea5555caf286eae588d2e18de6a14ce37e67beb68a994c046a"
    )
    assert bootstrap.EXPECTED_RELEASE_SHA256 == (
        "4ed2dd26ef2013c55bbdffb6b17f55fd41cf93c3d241b85286ddfd56381d93ba"
    )
    assert bootstrap.EXPECTED_EXECUTABLE_RULE_PACK_SHA256 == (
        "b36bdd93b1b456e717754134c7b07da5949074e596d9477c72ce16e0eaf92667"
    )
    assert bootstrap.EXPECTED_TREE_SHA256 == (
        "405be35574101e6dcb3fe821efc461c2305f57c953148d047841e564896c3b93"
    )
    assert bootstrap.EXPECTED_REGISTRY_ENTRY_ID == ("IT.PIE.VDPMI2026.0.2.1.REGISTRY-ENTRY.001")
    assert bootstrap.EXPECTED_REGISTRY_ENTRY_SHA256 == (
        "7d0fb6f14971c708d7f3863b3012c3f0fbb8dc506f3f8fb9930ff933dd959bba"
    )
    assert bootstrap.EXPECTED_REGISTRY_ID == "AFOS.GOVERNED-RULE-PACK-REGISTRY.001"
    assert bootstrap.EXPECTED_REGISTRY_SHA256 == (
        "cb393c9a86826d7c100992c835a1fde0740494e22a9de8f2bcbcda4c81cdd97e"
    )
    assert (
        bootstrap.EXPECTED_ACTIVATION_STATUS,
        bootstrap.EXPECTED_ACTIVE_FROM,
        bootstrap.EXPECTED_ACTIVE_TO,
    ) == ("ACTIVE", "2026-08-03", "2026-12-31")


def test_build_replays_complete_chain_and_returns_registry_bytes(authoritative_request) -> None:
    request, expected_registry, expected_bytes = authoritative_request
    first, first_bytes = build_authoritative_registry_snapshot(request)
    second, second_bytes = build_authoritative_registry_snapshot(request)
    assert first == second == expected_registry
    assert first_bytes == second_bytes == expected_bytes
    authoritative_bytes = request.registry_directory.joinpath(
        "05-registry-snapshot.json"
    ).read_bytes()
    assert first_bytes == authoritative_bytes


@pytest.mark.parametrize(
    "anchor",
    [
        "EXPECTED_APPROVAL_RECORD_SHA256",
        "EXPECTED_RELEASE_SHA256",
        "EXPECTED_EXECUTABLE_RULE_PACK_SHA256",
        "EXPECTED_TREE_SHA256",
        "EXPECTED_REGISTRY_ENTRY_ID",
        "EXPECTED_REGISTRY_ENTRY_SHA256",
        "EXPECTED_REGISTRY_ID",
        "EXPECTED_REGISTRY_SHA256",
        "EXPECTED_ACTIVATION_STATUS",
        "EXPECTED_ACTIVE_FROM",
        "EXPECTED_ACTIVE_TO",
    ],
)
def test_every_authoritative_anchor_mismatch_fails_closed(
    authoritative_request, monkeypatch: pytest.MonkeyPatch, anchor: str
) -> None:
    request, _registry, _encoded = authoritative_request
    monkeypatch.setattr(bootstrap, anchor, "MISMATCH")
    with pytest.raises(RegistryBootstrapError) as raised:
        build_authoritative_registry_snapshot(request)
    assert raised.value.code is RegistryBootstrapErrorCode.INPUT_INVALID
    assert "MISMATCH" not in str(raised.value)


def test_internally_valid_alternative_registry_is_rejected(authoritative_request) -> None:
    request, registry, _encoded = authoritative_request
    values = {
        "schema_version": registry.schema_version,
        "registry_id": "IT.PIE.VDPMI2026.0.2.1.ALTERNATIVE",
        "entries": registry.entries,
    }
    alternative = RulePackReleaseRegistryV1(
        **values, registry_sha256=registry_v1_record_sha256(**values)
    )
    request.registry_directory.joinpath("05-registry-snapshot.json").write_bytes(
        _canonical(alternative)
    )
    _manifest(request.registry_directory, bootstrap.REGISTRY_ARTIFACTS)
    with pytest.raises(RegistryBootstrapError) as raised:
        build_authoritative_registry_snapshot(request)
    assert raised.value.code is RegistryBootstrapErrorCode.INPUT_INVALID


@secure_publication
def test_identical_rerun_is_byte_preserving(authoritative_request) -> None:
    request, _registry, expected = authoritative_request
    assert request.output_path is not None
    request.output_path.parent.mkdir()
    first = bootstrap_authoritative_registry(request)
    initial = request.output_path.stat()
    second = bootstrap_authoritative_registry(request)
    assert first.disposition is RegistryBootstrapDisposition.INSTALLED
    assert second.disposition is RegistryBootstrapDisposition.ALREADY_IDENTICAL
    assert request.output_path.read_bytes() == expected
    assert request.output_path.stat().st_mtime_ns == initial.st_mtime_ns


def test_absolute_parent_traversal_is_rejected_before_publication(authoritative_request) -> None:
    request, _registry, encoded = authoritative_request
    assert request.output_path is not None
    traversal = request.output_path.parent / "child" / ".." / "registry.json"
    with pytest.raises(RegistryBootstrapError) as raised:
        install_registry_snapshot(traversal, encoded)
    assert raised.value.code is RegistryBootstrapErrorCode.OUTPUT_PATH_INVALID


@secure_publication
def test_parent_substitution_fails_closed_and_cleans_temporary(
    authoritative_request, monkeypatch: pytest.MonkeyPatch
) -> None:
    request, _registry, encoded = authoritative_request
    assert request.output_path is not None
    request.output_path.parent.mkdir()
    temporary = request.output_path.with_name(request.output_path.name + bootstrap.TEMPORARY_SUFFIX)
    original = bootstrap._assert_parent_identity
    calls = 0

    def substitute(path, descriptor, identity):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)
        return original(path, descriptor, identity)

    monkeypatch.setattr(bootstrap, "_assert_parent_identity", substitute)
    with pytest.raises(RegistryBootstrapError) as raised:
        install_registry_snapshot(request.output_path, encoded)
    assert raised.value.code is RegistryBootstrapErrorCode.OUTPUT_UNSAFE
    assert not request.output_path.exists()
    assert not temporary.exists()


@secure_publication
@pytest.mark.parametrize("kind", ["symlink", "non_regular", "hard_linked", "reparse"])
def test_unsafe_stale_temporary_is_rejected_without_cleanup_of_untrusted_object(
    authoritative_request, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    request, _registry, encoded = authoritative_request
    assert request.output_path is not None
    request.output_path.parent.mkdir()
    temporary = request.output_path.with_name(request.output_path.name + bootstrap.TEMPORARY_SUFFIX)
    external = request.output_path.parent / "external"
    if kind == "symlink":
        external.write_bytes(b"external")
        temporary.symlink_to(external)
    elif kind == "non_regular":
        temporary.mkdir()
    else:
        temporary.write_bytes(b"temporary")
        if kind == "hard_linked":
            os.link(temporary, external)
        else:
            original = artifacts._is_link_or_reparse
            identity = artifacts._identity(temporary.lstat())
            monkeypatch.setattr(
                artifacts,
                "_is_link_or_reparse",
                lambda metadata: original(metadata) or artifacts._identity(metadata) == identity,
            )
    with pytest.raises(RegistryBootstrapError) as raised:
        install_registry_snapshot(request.output_path, encoded)
    assert raised.value.code is RegistryBootstrapErrorCode.OUTPUT_UNSAFE
    assert not request.output_path.exists()
    assert temporary.exists() or temporary.is_symlink()


@secure_publication
def test_failure_after_temporary_creation_cleans_it(
    authoritative_request, monkeypatch: pytest.MonkeyPatch
) -> None:
    request, _registry, encoded = authoritative_request
    assert request.output_path is not None
    request.output_path.parent.mkdir()
    temporary = request.output_path.with_name(request.output_path.name + bootstrap.TEMPORARY_SUFFIX)
    monkeypatch.setattr(
        bootstrap,
        "_verify_temporary",
        lambda *_args: (_ for _ in ()).throw(
            RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)
        ),
    )
    with pytest.raises(RegistryBootstrapError):
        install_registry_snapshot(request.output_path, encoded)
    assert not request.output_path.exists()
    assert not temporary.exists()


def test_missing_or_mismatched_inputs_are_sanitized(authoritative_request) -> None:
    request, _registry, _encoded = authoritative_request
    missing = replace(request, registry_directory=request.registry_directory / "private-missing")
    with pytest.raises(RegistryBootstrapError) as raised:
        build_authoritative_registry_snapshot(missing)
    assert raised.value.code is RegistryBootstrapErrorCode.INPUT_INVALID
    assert "private-missing" not in str(raised.value)
