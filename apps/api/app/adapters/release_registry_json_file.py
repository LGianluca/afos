from __future__ import annotations

import errno
import json
import math
import os
import stat
from collections.abc import Iterable
from enum import StrEnum
from pathlib import Path

from app.models.release_registry import RulePackReleaseRegistryV0
from app.rule_packs.release_registry_governance import (
    RulePackReleaseRegistryV1,
    load_server_controlled_governed_registry,
)
from app.services.pre_eligibility import load_server_controlled_legacy_registry

MAX_REGISTRY_FILE_BYTES = 8 * 1024 * 1024


class RegistryAdapterErrorCode(StrEnum):
    CONFIGURATION_MISSING = "CONFIGURATION_MISSING"
    PATH_INVALID = "PATH_INVALID"
    FILE_UNAVAILABLE = "FILE_UNAVAILABLE"
    FILE_UNSAFE = "FILE_UNSAFE"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    UTF8_INVALID = "UTF8_INVALID"
    UTF8_BOM_FORBIDDEN = "UTF8_BOM_FORBIDDEN"
    JSON_INVALID = "JSON_INVALID"
    REGISTRY_INCOHERENT = "REGISTRY_INCOHERENT"


REGISTRY_ADAPTER_ERROR_MESSAGES = {
    RegistryAdapterErrorCode.CONFIGURATION_MISSING: (
        "server-controlled registry configuration is missing"
    ),
    RegistryAdapterErrorCode.PATH_INVALID: ("server-controlled registry path is invalid"),
    RegistryAdapterErrorCode.FILE_UNAVAILABLE: ("server-controlled registry file is unavailable"),
    RegistryAdapterErrorCode.FILE_UNSAFE: ("server-controlled registry file is unsafe"),
    RegistryAdapterErrorCode.FILE_TOO_LARGE: (
        "server-controlled registry file exceeds the size limit"
    ),
    RegistryAdapterErrorCode.UTF8_INVALID: ("server-controlled registry file is not valid UTF-8"),
    RegistryAdapterErrorCode.UTF8_BOM_FORBIDDEN: (
        "server-controlled registry file must not contain a UTF-8 BOM"
    ),
    RegistryAdapterErrorCode.JSON_INVALID: (
        "server-controlled registry file is not valid restricted JSON"
    ),
    RegistryAdapterErrorCode.REGISTRY_INCOHERENT: ("server-controlled registry is incoherent"),
}


class RegistryAdapterError(RuntimeError):
    def __init__(self, code: RegistryAdapterErrorCode) -> None:
        self.code = code
        self.safe_message = REGISTRY_ADAPTER_ERROR_MESSAGES[code]
        super().__init__(self.safe_message)


class _DuplicateKeyError(ValueError):
    pass


def _unique_object(pairs: Iterable[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKeyError
        result[key] = value
    return result


def _reject_constant(_value: str) -> object:
    raise ValueError("non-finite number")


def _metadata_is_link_or_reparse(metadata: os.stat_result) -> bool:
    if stat.S_ISLNK(metadata.st_mode):
        return True
    attributes = getattr(metadata, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return bool(attributes & reparse_flag)


def _stable_identity(metadata: os.stat_result) -> tuple[int, int]:
    device = getattr(metadata, "st_dev", None)
    inode = getattr(metadata, "st_ino", None)
    if type(device) is not int or type(inode) is not int or inode == 0:
        raise RegistryAdapterError(RegistryAdapterErrorCode.FILE_UNSAFE)
    return device, inode


def _validate_path(path: Path) -> os.stat_result:
    try:
        raw_path = os.fspath(path)
        if not isinstance(path, Path) or not raw_path or "\x00" in raw_path:
            raise RegistryAdapterError(RegistryAdapterErrorCode.PATH_INVALID)
        if not path.is_absolute():
            raise RegistryAdapterError(RegistryAdapterErrorCode.PATH_INVALID)
        current = path
        target_metadata: os.stat_result | None = None
        while True:
            if not os.path.lexists(current):
                raise RegistryAdapterError(RegistryAdapterErrorCode.FILE_UNAVAILABLE)
            metadata = current.lstat()
            if current == path:
                target_metadata = metadata
            if _metadata_is_link_or_reparse(metadata):
                raise RegistryAdapterError(RegistryAdapterErrorCode.FILE_UNSAFE)
            if current == current.parent:
                break
            current = current.parent
        if (
            target_metadata is None
            or not stat.S_ISREG(target_metadata.st_mode)
            or getattr(target_metadata, "st_nlink", 1) != 1
        ):
            raise RegistryAdapterError(RegistryAdapterErrorCode.FILE_UNSAFE)
        _stable_identity(target_metadata)
        return target_metadata
    except RegistryAdapterError:
        raise
    except (OSError, TypeError, ValueError):
        raise RegistryAdapterError(RegistryAdapterErrorCode.FILE_UNAVAILABLE) from None


def _read_verified_file(path: Path, initial_metadata: os.stat_result) -> bytes:
    flags = os.O_RDONLY
    flags |= getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_CLOEXEC", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as error:
        code = (
            RegistryAdapterErrorCode.FILE_UNSAFE
            if error.errno == errno.ELOOP
            else RegistryAdapterErrorCode.FILE_UNAVAILABLE
        )
        raise RegistryAdapterError(code) from None
    except (TypeError, ValueError):
        raise RegistryAdapterError(RegistryAdapterErrorCode.FILE_UNAVAILABLE) from None

    try:
        try:
            opened_metadata = os.fstat(descriptor)
            current_metadata = path.lstat()
            identities = (
                _stable_identity(initial_metadata),
                _stable_identity(opened_metadata),
                _stable_identity(current_metadata),
            )
            if (
                not stat.S_ISREG(opened_metadata.st_mode)
                or not stat.S_ISREG(current_metadata.st_mode)
                or _metadata_is_link_or_reparse(opened_metadata)
                or _metadata_is_link_or_reparse(current_metadata)
                or getattr(opened_metadata, "st_nlink", 1) != 1
                or getattr(current_metadata, "st_nlink", 1) != 1
                or len(set(identities)) != 1
            ):
                raise RegistryAdapterError(RegistryAdapterErrorCode.FILE_UNSAFE)
        except RegistryAdapterError:
            raise
        except Exception:
            raise RegistryAdapterError(RegistryAdapterErrorCode.FILE_UNSAFE) from None

        content = bytearray()
        try:
            while len(content) <= MAX_REGISTRY_FILE_BYTES:
                remaining = MAX_REGISTRY_FILE_BYTES + 1 - len(content)
                chunk = os.read(descriptor, min(65_536, remaining))
                if not chunk:
                    break
                content.extend(chunk)
        except Exception:
            raise RegistryAdapterError(RegistryAdapterErrorCode.FILE_UNAVAILABLE) from None
        return bytes(content)
    finally:
        try:
            os.close(descriptor)
        except OSError:
            pass


def _reject_non_finite_numbers(parsed: object) -> None:
    pending = [parsed]
    visited = 0
    while pending:
        value = pending.pop()
        visited += 1
        if visited > MAX_REGISTRY_FILE_BYTES:
            raise RegistryAdapterError(RegistryAdapterErrorCode.JSON_INVALID)
        if type(value) is float and not math.isfinite(value):
            raise RegistryAdapterError(RegistryAdapterErrorCode.JSON_INVALID)
        if type(value) is dict:
            pending.extend(value.values())
        elif type(value) is list:
            pending.extend(value)


def _parse_restricted_registry_json(content: bytes) -> tuple[str, dict[str, object]]:
    """Parse already verified bytes through the canonical restricted JSON boundary."""
    if type(content) is not bytes:
        raise RegistryAdapterError(RegistryAdapterErrorCode.JSON_INVALID)
    if len(content) > MAX_REGISTRY_FILE_BYTES:
        raise RegistryAdapterError(RegistryAdapterErrorCode.FILE_TOO_LARGE)
    if content.startswith(b"\xef\xbb\xbf"):
        raise RegistryAdapterError(RegistryAdapterErrorCode.UTF8_BOM_FORBIDDEN)
    try:
        text = content.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise RegistryAdapterError(RegistryAdapterErrorCode.UTF8_INVALID) from None
    if not text:
        raise RegistryAdapterError(RegistryAdapterErrorCode.JSON_INVALID)
    try:
        parsed = json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except (json.JSONDecodeError, RecursionError, TypeError, UnicodeError, ValueError):
        raise RegistryAdapterError(RegistryAdapterErrorCode.JSON_INVALID) from None
    except Exception:
        raise RegistryAdapterError(RegistryAdapterErrorCode.JSON_INVALID) from None
    if type(parsed) is not dict:
        raise RegistryAdapterError(RegistryAdapterErrorCode.JSON_INVALID)
    _reject_non_finite_numbers(parsed)
    return text, parsed


def _read_restricted_registry_json(path: Path) -> tuple[str, dict[str, object]]:
    """Read and parse once; callers discriminate schema before model validation."""
    initial_metadata = _validate_path(path)
    content = _read_verified_file(path, initial_metadata)
    return _parse_restricted_registry_json(content)


def _require_schema(parsed: dict[str, object], expected: str) -> None:
    if type(parsed.get("schema_version")) is not str or parsed["schema_version"] != expected:
        raise RegistryAdapterError(RegistryAdapterErrorCode.REGISTRY_INCOHERENT)


def load_release_registry_json_file(path: Path) -> RulePackReleaseRegistryV0:
    """Load only an explicitly declared immutable v0 registry snapshot."""
    text, parsed = _read_restricted_registry_json(path)
    _require_schema(parsed, "afos.rule-pack-release-registry/v0")
    try:
        registry = RulePackReleaseRegistryV0.model_validate_json(text, strict=True)
        return load_server_controlled_legacy_registry(lambda: registry)
    except Exception:
        raise RegistryAdapterError(RegistryAdapterErrorCode.REGISTRY_INCOHERENT) from None


def load_governed_release_registry_json_snapshot(
    path: Path,
) -> tuple[RulePackReleaseRegistryV1, bytes]:
    """Load one governed v1 snapshot and retain its verified source bytes."""
    text, parsed = _read_restricted_registry_json(path)
    _require_schema(parsed, "afos.rule-pack-release-registry/v1")
    try:
        registry = RulePackReleaseRegistryV1.model_validate_json(text, strict=True)
        validated = load_server_controlled_governed_registry(registry)
        return validated, text.encode("utf-8", errors="strict")
    except Exception:
        raise RegistryAdapterError(RegistryAdapterErrorCode.REGISTRY_INCOHERENT) from None


def load_governed_release_registry_json_bytes(content: bytes) -> RulePackReleaseRegistryV1:
    """Validate governed registry bytes already read through a trusted file descriptor."""
    text, parsed = _parse_restricted_registry_json(content)
    _require_schema(parsed, "afos.rule-pack-release-registry/v1")
    try:
        registry = RulePackReleaseRegistryV1.model_validate_json(text, strict=True)
        return load_server_controlled_governed_registry(registry)
    except Exception:
        raise RegistryAdapterError(RegistryAdapterErrorCode.REGISTRY_INCOHERENT) from None


def load_governed_release_registry_json_file(path: Path) -> RulePackReleaseRegistryV1:
    """Load only an explicitly declared immutable governed v1 registry snapshot."""
    registry, _content = load_governed_release_registry_json_snapshot(path)
    return registry
