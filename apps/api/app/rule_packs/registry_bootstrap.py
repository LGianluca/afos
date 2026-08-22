from __future__ import annotations

import errno
import hmac
import os
import stat
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from app.adapters.release_registry_json_file import (
    MAX_REGISTRY_FILE_BYTES,
    RegistryAdapterError,
    load_governed_release_registry_json_bytes,
)
from app.rule_packs import piemonte_governed_registry_artifacts_cli as artifacts
from app.rule_packs.release_registry_governance import (
    RulePackReleaseRegistryEntryV1,
    RulePackReleaseRegistryV1,
    load_server_controlled_governed_registry,
)

MAX_OUTPUT_BYTES = min(artifacts.MAX_STDOUT_BYTES, MAX_REGISTRY_FILE_BYTES)
MAX_REGISTRY_DIRECTORY_BYTES = 8 * 1024 * 1024
TEMPORARY_SUFFIX = ".afos-bootstrap.tmp"

EXPECTED_APPROVAL_RECORD_SHA256 = "8da52e5d470d74ea5555caf286eae588d2e18de6a14ce37e67beb68a994c046a"
EXPECTED_RELEASE_SHA256 = "4ed2dd26ef2013c55bbdffb6b17f55fd41cf93c3d241b85286ddfd56381d93ba"
EXPECTED_EXECUTABLE_RULE_PACK_SHA256 = (
    "b36bdd93b1b456e717754134c7b07da5949074e596d9477c72ce16e0eaf92667"
)
EXPECTED_TREE_SHA256 = "405be35574101e6dcb3fe821efc461c2305f57c953148d047841e564896c3b93"
EXPECTED_REGISTRY_ENTRY_ID = "IT.PIE.VDPMI2026.0.2.1.REGISTRY-ENTRY.001"
EXPECTED_REGISTRY_ENTRY_SHA256 = "7d0fb6f14971c708d7f3863b3012c3f0fbb8dc506f3f8fb9930ff933dd959bba"
EXPECTED_REGISTRY_ID = "AFOS.GOVERNED-RULE-PACK-REGISTRY.001"
EXPECTED_REGISTRY_SHA256 = "cb393c9a86826d7c100992c835a1fde0740494e22a9de8f2bcbcda4c81cdd97e"
EXPECTED_ACTIVATION_STATUS = "ACTIVE"
EXPECTED_ACTIVE_FROM = "2026-08-03"
EXPECTED_ACTIVE_TO = "2026-12-31"

REGISTRY_ARTIFACTS = (
    "00-approval-outcome.json",
    "01-rule-pack-release.json",
    "02-executable-rule-pack.json",
    "03-publication-release-outcome.json",
    "04-registry-entry.json",
    "05-registry-snapshot.json",
)
REGISTRY_NAMES = (*REGISTRY_ARTIFACTS, "SHA256SUMS.txt")


class RegistryBootstrapErrorCode(StrEnum):
    INPUT_INVALID = "INPUT_INVALID"
    REGISTRY_NOT_PRODUCIBLE = "REGISTRY_NOT_PRODUCIBLE"
    OUTPUT_PATH_INVALID = "OUTPUT_PATH_INVALID"
    OUTPUT_UNSAFE = "OUTPUT_UNSAFE"
    OUTPUT_CONFLICT = "OUTPUT_CONFLICT"
    PUBLICATION_FAILED = "PUBLICATION_FAILED"


_MESSAGES = {
    RegistryBootstrapErrorCode.INPUT_INVALID: "authoritative registry inputs are invalid",
    RegistryBootstrapErrorCode.REGISTRY_NOT_PRODUCIBLE: (
        "authoritative registry is not producible"
    ),
    RegistryBootstrapErrorCode.OUTPUT_PATH_INVALID: "registry output path is invalid",
    RegistryBootstrapErrorCode.OUTPUT_UNSAFE: "registry output location is unsafe",
    RegistryBootstrapErrorCode.OUTPUT_CONFLICT: (
        "registry output already contains a different snapshot"
    ),
    RegistryBootstrapErrorCode.PUBLICATION_FAILED: "registry snapshot publication failed",
}


class RegistryBootstrapError(RuntimeError):
    def __init__(self, code: RegistryBootstrapErrorCode) -> None:
        self.code = code
        self.safe_message = _MESSAGES[code]
        super().__init__(self.safe_message)


class RegistryBootstrapDisposition(StrEnum):
    INSTALLED = "INSTALLED"
    ALREADY_IDENTICAL = "ALREADY_IDENTICAL"


@dataclass(frozen=True, slots=True)
class RegistryBootstrapRequest:
    approval_directory: Path
    release_directory: Path
    registry_directory: Path
    rule_pack_directory: Path
    output_path: Path | None


@dataclass(frozen=True, slots=True)
class RegistryBootstrapResult:
    disposition: RegistryBootstrapDisposition
    registry_id: str
    registry_sha256: str
    registry_entry_id: str
    registry_entry_sha256: str
    release_id: str
    release_sha256: str
    executable_rule_pack_sha256: str
    byte_length: int


def build_authoritative_registry_snapshot(
    request: RegistryBootstrapRequest,
) -> tuple[RulePackReleaseRegistryV1, bytes]:
    """Replay approval, release, Rule Pack, and immutable registry-001 boundaries."""
    try:
        _validate_request_shape(request)
        approval_root = request.approval_directory
        release_root = request.release_directory
        registry_root = request.registry_directory
        pack_root = request.rule_pack_directory
        approval_identity = artifacts._directory_identity(approval_root)
        release_identity = artifacts._directory_identity(release_root)
        registry_identity = artifacts._directory_identity(registry_root)
        pack_identity = artifacts._directory_identity(pack_root)

        approval_files, approval_seals = artifacts._read_directory(
            approval_root,
            artifacts.APPROVAL_NAMES,
            artifacts=artifacts.APPROVAL_ARTIFACTS,
            cumulative_limit=artifacts.MAX_APPROVAL_DIRECTORY_BYTES,
        )
        chain = artifacts._parse_approval(approval_files)
        pack_seals = artifacts._replay_rule_pack(pack_root, chain)
        approval_record = artifacts._replay_approval(chain, approval_files)
        if not hmac.compare_digest(
            approval_record.approval_record_sha256, EXPECTED_APPROVAL_RECORD_SHA256
        ):
            raise artifacts._InputError("approval anchor mismatch")
        artifacts._require_directory_identity(approval_root, approval_identity)

        release_files, release_seals = artifacts._read_directory(
            release_root,
            artifacts.RELEASE_NAMES,
            artifacts=artifacts.RELEASE_ARTIFACTS,
            cumulative_limit=artifacts.MAX_RELEASE_DIRECTORY_BYTES,
        )
        release, executable_pack = artifacts._replay_release(
            chain, approval_record, approval_files, release_files
        )
        if (
            not hmac.compare_digest(release.release_sha256, EXPECTED_RELEASE_SHA256)
            or not hmac.compare_digest(
                executable_pack.executable_rule_pack_sha256,
                EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
            )
            or not hmac.compare_digest(artifacts.EXPECTED_TREE_SHA256, EXPECTED_TREE_SHA256)
        ):
            raise artifacts._InputError("release anchor mismatch")
        artifacts._require_directory_identity(release_root, release_identity)

        registry_files, registry_seals = artifacts._read_directory(
            registry_root,
            REGISTRY_NAMES,
            artifacts=REGISTRY_ARTIFACTS,
            cumulative_limit=MAX_REGISTRY_DIRECTORY_BYTES,
        )
        _require_registry_chain_copies(approval_files, release_files, registry_files)
        entry = artifacts._model(
            RulePackReleaseRegistryEntryV1,
            registry_files[REGISTRY_ARTIFACTS[4]],
            "afos.rule-pack-release-registry-entry/v1",
        )
        registry = artifacts._model(
            RulePackReleaseRegistryV1,
            registry_files[REGISTRY_ARTIFACTS[5]],
            "afos.rule-pack-release-registry/v1",
        )
        registry = load_server_controlled_governed_registry(registry)
        encoded = registry_files[REGISTRY_ARTIFACTS[5]]
        _require_authoritative_anchors(entry, registry, approval_record, release, executable_pack)
        if registry.entries != (entry,) or artifacts._canonical_json(registry) != encoded:
            raise artifacts._InputError("registry snapshot mismatch")
        if len(encoded) > MAX_OUTPUT_BYTES:
            raise artifacts._InputError("registry exceeds output limit")

        artifacts._require_directory_identity(approval_root, approval_identity)
        artifacts._require_directory_identity(release_root, release_identity)
        artifacts._require_directory_identity(registry_root, registry_identity)
        artifacts._require_directory_identity(pack_root, pack_identity)
        artifacts._require_file_seals(approval_root, approval_seals)
        artifacts._require_file_seals(release_root, release_seals)
        artifacts._require_file_seals(registry_root, registry_seals)
        artifacts._require_file_seals(pack_root, pack_seals)
        return registry, encoded
    except artifacts._NotProducible:
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.REGISTRY_NOT_PRODUCIBLE) from None
    except RegistryBootstrapError:
        raise
    except Exception:
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.INPUT_INVALID) from None


def _require_registry_chain_copies(
    approval_files: dict[str, bytes],
    release_files: dict[str, bytes],
    registry_files: dict[str, bytes],
) -> None:
    if (
        registry_files[REGISTRY_ARTIFACTS[0]] != approval_files[artifacts.APPROVAL_ARTIFACTS[10]]
        or registry_files[REGISTRY_ARTIFACTS[0]] != release_files[artifacts.RELEASE_ARTIFACTS[0]]
        or any(
            registry_files[REGISTRY_ARTIFACTS[index]]
            != release_files[artifacts.RELEASE_ARTIFACTS[index]]
            for index in range(1, 4)
        )
    ):
        raise artifacts._InputError("registry chain copy mismatch")


def _require_authoritative_anchors(
    entry: RulePackReleaseRegistryEntryV1,
    registry: RulePackReleaseRegistryV1,
    approval_record: object,
    release: object,
    executable_pack: object,
) -> None:
    if (
        getattr(approval_record, "approval_record_sha256", None) != EXPECTED_APPROVAL_RECORD_SHA256
        or getattr(release, "release_sha256", None) != EXPECTED_RELEASE_SHA256
        or getattr(executable_pack, "executable_rule_pack_sha256", None)
        != EXPECTED_EXECUTABLE_RULE_PACK_SHA256
        or entry.registry_entry_id != EXPECTED_REGISTRY_ENTRY_ID
        or entry.registry_entry_sha256 != EXPECTED_REGISTRY_ENTRY_SHA256
        or registry.registry_id != EXPECTED_REGISTRY_ID
        or registry.registry_sha256 != EXPECTED_REGISTRY_SHA256
        or entry.activation_status.value != EXPECTED_ACTIVATION_STATUS
        or entry.active_from.isoformat() != EXPECTED_ACTIVE_FROM
        or entry.active_to.isoformat() != EXPECTED_ACTIVE_TO
        or entry.approval_record != approval_record
        or entry.rule_pack_release != release
        or entry.executable_rule_pack != executable_pack
    ):
        raise artifacts._InputError("authoritative registry anchor mismatch")


def bootstrap_authoritative_registry(
    request: RegistryBootstrapRequest,
) -> RegistryBootstrapResult:
    if request.output_path is None:
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_PATH_INVALID)
    registry, encoded = build_authoritative_registry_snapshot(request)
    disposition = install_registry_snapshot(request.output_path, encoded)
    entry = registry.entries[0]
    return RegistryBootstrapResult(
        disposition=disposition,
        registry_id=registry.registry_id,
        registry_sha256=registry.registry_sha256,
        registry_entry_id=entry.registry_entry_id,
        registry_entry_sha256=entry.registry_entry_sha256,
        release_id=entry.release_id,
        release_sha256=entry.release_sha256,
        executable_rule_pack_sha256=entry.executable_rule_pack_sha256,
        byte_length=len(encoded),
    )


def install_registry_snapshot(destination: Path, encoded: bytes) -> RegistryBootstrapDisposition:
    """Install canonical bytes through a stable directory descriptor without overwrite."""
    _validate_output_arguments(destination, encoded)
    _require_secure_publication_primitives()
    parent = destination.parent
    parent_identity = _validate_controlled_directory(parent)
    parent_descriptor = _open_parent_directory(parent, parent_identity)
    temporary_name = destination.name + TEMPORARY_SUFFIX
    created_identity: tuple[int, int] | None = None
    published_identity: tuple[int, int] | None = None
    descriptor: int | None = None
    cleanup_error = False
    try:
        _assert_parent_identity(parent, parent_descriptor, parent_identity)
        _remove_stale_temporary(parent_descriptor, temporary_name)
        if _entry_exists(parent_descriptor, destination.name):
            return _compare_existing_at(parent_descriptor, destination.name, encoded)

        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW
        descriptor = os.open(temporary_name, flags, 0o600, dir_fd=parent_descriptor)
        created_identity = artifacts._identity(os.fstat(descriptor))
        written = 0
        while written < len(encoded):
            count = os.write(descriptor, encoded[written:])
            if type(count) is not int or count <= 0:
                raise OSError(errno.EIO, "short registry write")
            written += count
        os.fsync(descriptor)
        _verify_temporary(
            parent_descriptor, temporary_name, descriptor, created_identity, len(encoded)
        )
        _assert_parent_identity(parent, parent_descriptor, parent_identity)
        try:
            os.link(
                temporary_name,
                destination.name,
                src_dir_fd=parent_descriptor,
                dst_dir_fd=parent_descriptor,
                follow_symlinks=False,
            )
        except FileExistsError:
            return _compare_existing_at(parent_descriptor, destination.name, encoded)
        published_identity = created_identity
        _verify_published_link(
            parent_descriptor, temporary_name, destination.name, descriptor, created_identity
        )
        _assert_parent_identity(parent, parent_descriptor, parent_identity)
        os.fsync(parent_descriptor)
        os.unlink(temporary_name, dir_fd=parent_descriptor)
        created_identity = None
        os.fsync(parent_descriptor)
        _verify_final_destination(parent_descriptor, destination.name, published_identity)
        _assert_parent_identity(parent, parent_descriptor, parent_identity)
        published_identity = None
        return RegistryBootstrapDisposition.INSTALLED
    except RegistryBootstrapError:
        raise
    except Exception:
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.PUBLICATION_FAILED) from None
    finally:
        if descriptor is not None:
            try:
                os.close(descriptor)
            except OSError:
                cleanup_error = True
        if published_identity is not None:
            try:
                _remove_created_entry(parent_descriptor, destination.name, published_identity)
                os.fsync(parent_descriptor)
            except Exception:
                cleanup_error = True
        if created_identity is not None:
            try:
                _remove_created_entry(parent_descriptor, temporary_name, created_identity)
                os.fsync(parent_descriptor)
            except Exception:
                cleanup_error = True
        try:
            os.close(parent_descriptor)
        except OSError:
            cleanup_error = True
        if cleanup_error:
            raise RegistryBootstrapError(RegistryBootstrapErrorCode.PUBLICATION_FAILED) from None


def _validate_request_shape(request: object) -> None:
    if type(request) is not RegistryBootstrapRequest:
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.INPUT_INVALID)
    for path in (
        request.approval_directory,
        request.release_directory,
        request.registry_directory,
        request.rule_pack_directory,
    ):
        if not isinstance(path, Path) or not path.is_absolute() or _contains_parent_reference(path):
            raise RegistryBootstrapError(RegistryBootstrapErrorCode.INPUT_INVALID)
    if request.output_path is not None and (
        not isinstance(request.output_path, Path)
        or not request.output_path.is_absolute()
        or _contains_parent_reference(request.output_path)
    ):
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_PATH_INVALID)


def _contains_parent_reference(path: Path) -> bool:
    return any(part == ".." for part in path.parts)


def _validate_output_arguments(destination: object, encoded: object) -> None:
    if (
        not isinstance(destination, Path)
        or not destination.is_absolute()
        or _contains_parent_reference(destination)
        or destination.name in ("", ".", "..")
        or type(encoded) is not bytes
        or not encoded
        or len(encoded) > MAX_OUTPUT_BYTES
    ):
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_PATH_INVALID)
    try:
        registry = load_governed_release_registry_json_bytes(encoded)
        if artifacts._canonical_json(registry) != encoded:
            raise ValueError
    except Exception:
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.INPUT_INVALID) from None


def _validate_controlled_directory(path: Path) -> tuple[int, int]:
    try:
        current = path
        target = path.lstat()
        while True:
            metadata = current.lstat()
            if artifacts._is_link_or_reparse(metadata):
                raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)
            if current == current.parent:
                break
            current = current.parent
        if not stat.S_ISDIR(target.st_mode):
            raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)
        return artifacts._identity(target)
    except RegistryBootstrapError:
        raise
    except Exception:
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE) from None


def _require_secure_publication_primitives() -> None:
    required_dir_fd = (os.open, os.stat, os.link, os.unlink)
    if (
        any(function not in os.supports_dir_fd for function in required_dir_fd)
        or os.stat not in os.supports_follow_symlinks
        or os.link not in os.supports_follow_symlinks
        or not getattr(os, "O_DIRECTORY", 0)
        or not getattr(os, "O_NOFOLLOW", 0)
        or not getattr(os, "O_CLOEXEC", 0)
    ):
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)


def _open_parent_directory(path: Path, identity: tuple[int, int]) -> int:
    try:
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
        descriptor = os.open(path, flags)
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISDIR(metadata.st_mode)
            or artifacts._is_link_or_reparse(metadata)
            or artifacts._identity(metadata) != identity
        ):
            os.close(descriptor)
            raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)
        return descriptor
    except RegistryBootstrapError:
        raise
    except Exception:
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE) from None


def _assert_parent_identity(path: Path, descriptor: int, identity: tuple[int, int]) -> None:
    try:
        path_metadata = path.lstat()
        descriptor_metadata = os.fstat(descriptor)
        if (
            artifacts._identity(path_metadata) != identity
            or artifacts._identity(descriptor_metadata) != identity
            or not stat.S_ISDIR(path_metadata.st_mode)
            or not stat.S_ISDIR(descriptor_metadata.st_mode)
            or artifacts._is_link_or_reparse(path_metadata)
            or artifacts._is_link_or_reparse(descriptor_metadata)
        ):
            raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)
    except RegistryBootstrapError:
        raise
    except Exception:
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE) from None


def _entry_metadata(descriptor: int, name: str) -> os.stat_result:
    return os.stat(name, dir_fd=descriptor, follow_symlinks=False)


def _entry_exists(descriptor: int, name: str) -> bool:
    try:
        _entry_metadata(descriptor, name)
        return True
    except FileNotFoundError:
        return False


def _remove_stale_temporary(descriptor: int, name: str) -> None:
    try:
        metadata = _entry_metadata(descriptor, name)
    except FileNotFoundError:
        return
    try:
        if (
            not stat.S_ISREG(metadata.st_mode)
            or artifacts._is_link_or_reparse(metadata)
            or getattr(metadata, "st_nlink", 1) != 1
        ):
            raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)
        flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW
        opened = os.open(name, flags, dir_fd=descriptor)
        try:
            opened_metadata = os.fstat(opened)
            current = _entry_metadata(descriptor, name)
            if (
                artifacts._identity(opened_metadata) != artifacts._identity(metadata)
                or artifacts._identity(current) != artifacts._identity(metadata)
                or getattr(opened_metadata, "st_nlink", 1) != 1
                or getattr(current, "st_nlink", 1) != 1
            ):
                raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)
            os.unlink(name, dir_fd=descriptor)
        finally:
            os.close(opened)
        if _entry_exists(descriptor, name):
            raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)
    except RegistryBootstrapError:
        raise
    except Exception:
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE) from None


def _verify_temporary(
    parent_descriptor: int,
    name: str,
    descriptor: int,
    identity: tuple[int, int],
    expected_size: int,
) -> None:
    opened = os.fstat(descriptor)
    current = _entry_metadata(parent_descriptor, name)
    if (
        not stat.S_ISREG(opened.st_mode)
        or not stat.S_ISREG(current.st_mode)
        or artifacts._is_link_or_reparse(opened)
        or artifacts._is_link_or_reparse(current)
        or getattr(opened, "st_nlink", 1) != 1
        or getattr(current, "st_nlink", 1) != 1
        or opened.st_size != expected_size
        or current.st_size != expected_size
        or artifacts._identity(opened) != identity
        or artifacts._identity(current) != identity
    ):
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)


def _verify_published_link(
    parent_descriptor: int,
    temporary_name: str,
    destination_name: str,
    descriptor: int,
    identity: tuple[int, int],
) -> None:
    metadata = (
        os.fstat(descriptor),
        _entry_metadata(parent_descriptor, temporary_name),
        _entry_metadata(parent_descriptor, destination_name),
    )
    if any(
        not stat.S_ISREG(item.st_mode)
        or artifacts._is_link_or_reparse(item)
        or getattr(item, "st_nlink", 0) != 2
        or artifacts._identity(item) != identity
        for item in metadata
    ):
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)


def _verify_final_destination(parent_descriptor: int, name: str, identity: tuple[int, int]) -> None:
    metadata = _entry_metadata(parent_descriptor, name)
    if (
        not stat.S_ISREG(metadata.st_mode)
        or artifacts._is_link_or_reparse(metadata)
        or getattr(metadata, "st_nlink", 1) != 1
        or artifacts._identity(metadata) != identity
    ):
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)


def _read_existing_at(parent_descriptor: int, name: str) -> bytes:
    try:
        initial = _entry_metadata(parent_descriptor, name)
        if (
            not stat.S_ISREG(initial.st_mode)
            or artifacts._is_link_or_reparse(initial)
            or getattr(initial, "st_nlink", 1) != 1
        ):
            raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)
        flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW
        descriptor = os.open(name, flags, dir_fd=parent_descriptor)
        try:
            opened = os.fstat(descriptor)
            current = _entry_metadata(parent_descriptor, name)
            identity = artifacts._identity(initial)
            if (
                artifacts._identity(opened) != identity
                or artifacts._identity(current) != identity
                or getattr(opened, "st_nlink", 1) != 1
                or getattr(current, "st_nlink", 1) != 1
            ):
                raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)
            content = bytearray()
            while len(content) <= MAX_REGISTRY_FILE_BYTES:
                chunk = os.read(
                    descriptor,
                    min(65_536, MAX_REGISTRY_FILE_BYTES + 1 - len(content)),
                )
                if not chunk:
                    break
                content.extend(chunk)
            final = _entry_metadata(parent_descriptor, name)
            if artifacts._identity(final) != identity or getattr(final, "st_nlink", 1) != 1:
                raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE)
            return bytes(content)
        finally:
            os.close(descriptor)
    except RegistryBootstrapError:
        raise
    except Exception:
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE) from None


def _compare_existing_at(
    parent_descriptor: int, name: str, encoded: bytes
) -> RegistryBootstrapDisposition:
    existing = _read_existing_at(parent_descriptor, name)
    try:
        load_governed_release_registry_json_bytes(existing)
    except RegistryAdapterError:
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_UNSAFE) from None
    if len(existing) == len(encoded) and hmac.compare_digest(existing, encoded):
        return RegistryBootstrapDisposition.ALREADY_IDENTICAL
    raise RegistryBootstrapError(RegistryBootstrapErrorCode.OUTPUT_CONFLICT)


def _remove_created_entry(parent_descriptor: int, name: str, identity: tuple[int, int]) -> None:
    try:
        metadata = _entry_metadata(parent_descriptor, name)
    except FileNotFoundError:
        return
    if (
        not stat.S_ISREG(metadata.st_mode)
        or artifacts._is_link_or_reparse(metadata)
        or artifacts._identity(metadata) != identity
    ):
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.PUBLICATION_FAILED)
    os.unlink(name, dir_fd=parent_descriptor)
    if _entry_exists(parent_descriptor, name):
        raise RegistryBootstrapError(RegistryBootstrapErrorCode.PUBLICATION_FAILED)
