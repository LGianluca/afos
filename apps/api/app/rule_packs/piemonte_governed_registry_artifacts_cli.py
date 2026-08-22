from __future__ import annotations

import argparse
import codecs
import errno
import hashlib
import hmac
import json
import math
import os
import re
import stat
import sys
import unicodedata
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path

from app.models.approval import ApprovalDecision
from app.models.approval_governance import (
    ActorKind,
    ApprovalGovernanceOutcome,
    ApprovalGovernanceOutcomeStatus,
    ApprovalRecordV1,
    ApprovalRecordV1Status,
    AssuranceLevel,
    AutomatedReviewEvidenceV0,
    GovernanceProfile,
    GovernanceRole,
    HumanApprovalAttestationV0,
)
from app.models.candidate import PublicationCandidate
from app.models.piemonte_publication_approval import FinalReviewPacketV0
from app.models.publication_policy import (
    PublicationPolicyEvaluation,
    PublicationPolicyV0,
)
from app.models.publication_readiness import (
    PublicationReadinessBundleV0,
    PublicationReadinessStatus,
)
from app.models.release import PublicationReleaseOutcomeStatus
from app.models.release_governance import (
    ExecutableRulePackV1,
    PublicationReleaseOutcomeV1,
    RulePackReleaseV1,
)
from app.models.release_registry import RulePackReleaseActivationStatus
from app.models.rule_pack_test import EditorialRuleTestSuiteV0
from app.models.runner import TestRunReport
from app.rule_packs import (
    inspect_rule_pack_root,
    load_declared_candidate_documents,
    parse_editorial_yaml,
    validate_draft_rule_pack,
)
from app.rule_packs.loader import LoadedEditorialDocument
from app.rule_packs.piemonte_publication_approval import (
    build_piemonte_automated_review_evidence,
    build_piemonte_final_review_packet,
    build_piemonte_human_approval_attestation,
    evaluate_piemonte_publication_approval,
    render_piemonte_human_verification_markdown,
)
from app.rule_packs.piemonte_publication_readiness import (
    build_piemonte_publication_readiness,
)
from app.rule_packs.release_governance import build_publication_release_v1
from app.rule_packs.release_governance_hashes import (
    executable_rule_pack_v1_sha256,
    rule_pack_release_v1_sha256,
)
from app.rule_packs.release_hashes import (
    executable_rule_catalog_sha256,
    executable_rule_sha256,
)
from app.rule_packs.release_registry_governance import (
    RulePackReleaseRegistryEntryV1,
    RulePackReleaseRegistryV1,
    registry_entry_v1_record_sha256,
    registry_v1_record_sha256,
)

MAX_ARGV_ITEMS = 20
MAX_PATH_CHARS = 1024
MAX_IDENTIFIER_CHARS = 100
MAX_JSON_BYTES = 1024 * 1024
MAX_MARKDOWN_BYTES = 64 * 1024
MAX_CHECKSUM_BYTES = 16 * 1024
MAX_APPROVAL_DIRECTORY_BYTES = 4 * 1024 * 1024
MAX_RELEASE_DIRECTORY_BYTES = 4 * 1024 * 1024
MAX_DIRECTORY_ENTRIES = 12
MAX_STDOUT_BYTES = 1024 * 1024
MAX_JSON_DEPTH = 100
MAX_JSON_NODES = 100_000

STATIC_ERROR = "piemonte governed registry input error"
STATIC_NOT_PRODUCIBLE = "piemonte governed registry not producible"

EXPECTED_PACK_ID = "IT.PIE.VDPMI2026"
EXPECTED_PACK_VERSION = "0.2.1"
EXPECTED_MEASURE_VERSION = "V7_17.07.2026"
EXPECTED_RELEASE_ID = "IT.PIE.VDPMI2026.0.2.1.RELEASE.001"
EXPECTED_RELEASE_SHA256 = "4ed2dd26ef2013c55bbdffb6b17f55fd41cf93c3d241b85286ddfd56381d93ba"
EXPECTED_EXECUTABLE_RULE_PACK_SHA256 = (
    "b36bdd93b1b456e717754134c7b07da5949074e596d9477c72ce16e0eaf92667"
)
EXPECTED_TREE_SHA256 = "405be35574101e6dcb3fe821efc461c2305f57c953148d047841e564896c3b93"

IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CHECKSUM_RE = re.compile(rb"^([0-9a-f]{64})  ([A-Za-z0-9][A-Za-z0-9._-]*)$")
FileSeal = tuple[str, tuple[int, int], tuple[int, int, int]]
CLI_FLAGS = (
    "--approval-dir",
    "--release-dir",
    "--pack-root",
    "--registry-entry-id",
    "--registry-id",
    "--activation-status",
    "--active-from",
    "--active-to",
)

APPROVAL_ARTIFACTS = (
    "00-upstream-envelope.json",
    "01-publication-candidate.json",
    "02-test-run-report.json",
    "03-publication-policy.json",
    "04-publication-policy-evaluation.json",
    "05-publication-readiness-bundle.json",
    "06-final-review-packet.json",
    "07-automated-review-evidence.json",
    "08-human-verification.md",
    "09-human-approval-attestation.json",
    "10-approval-outcome.json",
)
RELEASE_ARTIFACTS = (
    "00-approval-outcome.json",
    "01-rule-pack-release.json",
    "02-executable-rule-pack.json",
    "03-publication-release-outcome.json",
)
APPROVAL_NAMES = (*APPROVAL_ARTIFACTS, "SHA256SUMS.txt")
RELEASE_NAMES = (*RELEASE_ARTIFACTS, "SHA256SUMS.txt")


class _InputError(ValueError):
    pass


class _NotProducible(ValueError):
    pass


class _StaticArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise _InputError("invalid command line")


def _parser() -> argparse.ArgumentParser:
    parser = _StaticArgumentParser(
        prog="python -m app.rule_packs.piemonte_governed_registry_artifacts_cli",
        add_help=True,
    )
    parser.add_argument("--approval-dir", required=True)
    parser.add_argument("--release-dir", required=True)
    parser.add_argument("--pack-root", required=True)
    parser.add_argument("--registry-entry-id", required=True)
    parser.add_argument("--registry-id", required=True)
    parser.add_argument("--activation-status", required=True, choices=("ACTIVE", "INACTIVE"))
    parser.add_argument("--active-from", required=True)
    parser.add_argument("--active-to", required=True)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(_bounded_argv(argv))
        approval_root, release_root, pack_root, active_from, active_to = _arguments(args)
        approval_identity = _directory_identity(approval_root)
        release_identity = _directory_identity(release_root)
        pack_identity = _directory_identity(pack_root)
        approval_files, approval_seals = _read_directory(
            approval_root,
            APPROVAL_NAMES,
            artifacts=APPROVAL_ARTIFACTS,
            cumulative_limit=MAX_APPROVAL_DIRECTORY_BYTES,
        )
        approval_chain = _parse_approval(approval_files)
        pack_seals = _replay_rule_pack(pack_root, approval_chain)
        approval_record = _replay_approval(approval_chain, approval_files)
        _require_directory_identity(approval_root, approval_identity)
        release_files, release_seals = _read_directory(
            release_root,
            RELEASE_NAMES,
            artifacts=RELEASE_ARTIFACTS,
            cumulative_limit=MAX_RELEASE_DIRECTORY_BYTES,
        )
        release, executable_pack = _replay_release(
            approval_chain, approval_record, approval_files, release_files
        )
        _require_directory_identity(release_root, release_identity)
        if active_to < active_from or active_from < _release_date(release.released_at):
            raise _NotProducible("activation interval is invalid")
        entry_values = {
            "schema_version": "afos.rule-pack-release-registry-entry/v1",
            "registry_entry_id": args.registry_entry_id,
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
            "activation_status": RulePackReleaseActivationStatus(args.activation_status),
            "active_from": active_from,
            "active_to": active_to,
            "approval_record": approval_record,
            "rule_pack_release": release,
            "executable_rule_pack": executable_pack,
        }
        entry = RulePackReleaseRegistryEntryV1(
            **entry_values,
            registry_entry_sha256=registry_entry_v1_record_sha256(**entry_values),
        )
        registry_values = {
            "schema_version": "afos.rule-pack-release-registry/v1",
            "registry_id": args.registry_id,
            "entries": (entry,),
        }
        registry = RulePackReleaseRegistryV1(
            **registry_values,
            registry_sha256=registry_v1_record_sha256(**registry_values),
        )
        registry = _round_trip(RulePackReleaseRegistryV1, registry)
        if (
            type(registry.entries) is not tuple
            or registry.entries != (entry,)
            or not hmac.compare_digest(
                registry_entry_v1_record_sha256(**entry_values),
                entry.registry_entry_sha256,
            )
            or not hmac.compare_digest(
                registry_v1_record_sha256(**registry_values), registry.registry_sha256
            )
        ):
            raise _InputError("registry construction is incoherent")
        _require_directory_identity(approval_root, approval_identity)
        _require_directory_identity(release_root, release_identity)
        _require_directory_identity(pack_root, pack_identity)
        _require_file_seals(approval_root, approval_seals)
        _require_file_seals(release_root, release_seals)
        _require_file_seals(pack_root, pack_seals)
        encoded = _canonical_json(registry)
        if len(encoded) > MAX_STDOUT_BYTES:
            raise _InputError("stdout limit exceeded")
        _write_stdout(encoded)
        return 0
    except _NotProducible:
        _write_error(STATIC_NOT_PRODUCIBLE)
        return 2
    except SystemExit as error:
        return int(error.code)
    except Exception:
        _write_error(STATIC_ERROR)
        return 1


def _bounded_argv(argv: tuple[str, ...] | None) -> tuple[str, ...]:
    supplied: object = sys.argv[1:] if argv is None else argv
    expected = list if argv is None else tuple
    if type(supplied) is not expected or len(supplied) > MAX_ARGV_ITEMS:
        raise _InputError("argument vector is invalid")
    if any(type(item) is not str or len(item) > MAX_PATH_CHARS for item in supplied):
        raise _InputError("argument token is invalid")
    bounded = tuple(supplied)
    if bounded == ("--help",):
        return bounded
    if (
        len(bounded) != len(CLI_FLAGS) * 2
        or any(bounded[index] not in CLI_FLAGS for index in range(0, len(bounded), 2))
        or len({bounded[index] for index in range(0, len(bounded), 2)}) != len(CLI_FLAGS)
    ):
        raise _InputError("argument vector shape is invalid")
    return bounded


def _arguments(args: argparse.Namespace) -> tuple[Path, Path, Path, date, date]:
    paths = (args.approval_dir, args.release_dir, args.pack_root)
    if any(
        type(value) is not str
        or not 1 <= len(value) <= MAX_PATH_CHARS
        or any(ord(character) < 32 or ord(character) == 127 for character in value)
        for value in paths
    ):
        raise _InputError("path is invalid")
    identifiers = (args.registry_entry_id, args.registry_id)
    if any(
        type(value) is not str
        or len(value) > MAX_IDENTIFIER_CHARS
        or IDENTIFIER_RE.fullmatch(value) is None
        for value in identifiers
    ):
        raise _InputError("registry identifier is invalid")
    roots: list[Path] = []
    for value in paths:
        root = Path(value)
        if (
            not root.is_absolute()
            or root.drive.startswith("\\\\")
            or any(part in (".", "..") for part in root.parts)
            or any(":" in part for part in root.parts[1:])
            or os.path.normpath(value) != value
        ):
            raise _InputError("path is not canonical and absolute")
        roots.append(root)
    active_from, active_to = _date(args.active_from), _date(args.active_to)
    if active_to < active_from:
        raise _NotProducible("activation interval is inverted")
    return (*roots, active_from, active_to)


def _date(value: object) -> date:
    if type(value) is not str or DATE_RE.fullmatch(value) is None:
        raise _InputError("date is invalid")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise _InputError("date is invalid") from None
    if parsed.isoformat() != value:
        raise _InputError("date is invalid")
    return parsed


def _release_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").date()


def _is_link_or_reparse(metadata: os.stat_result) -> bool:
    attributes = getattr(metadata, "st_file_attributes", 0)
    flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return stat.S_ISLNK(metadata.st_mode) or bool(attributes & flag)


def _identity(metadata: os.stat_result) -> tuple[int, int]:
    device, inode = getattr(metadata, "st_dev", None), getattr(metadata, "st_ino", None)
    if type(device) is not int or type(inode) is not int or inode == 0:
        raise _InputError("filesystem identity is unavailable")
    return device, inode


def _content_metadata(metadata: os.stat_result) -> tuple[int, int, int]:
    return (
        metadata.st_size,
        getattr(metadata, "st_mtime_ns", int(metadata.st_mtime * 1_000_000_000)),
        getattr(metadata, "st_ctime_ns", int(metadata.st_ctime * 1_000_000_000)),
    )


def _directory_identity(path: Path) -> tuple[int, int]:
    return _identity(_validate_path(path, directory=True))


def _require_directory_identity(path: Path, expected: tuple[int, int]) -> None:
    metadata = _validate_path(path, directory=True)
    if _identity(metadata) != expected or _is_link_or_reparse(metadata):
        raise _InputError("directory identity changed")


def _require_file_seals(root: Path, seals: tuple[FileSeal, ...]) -> None:
    try:
        expected_names = tuple(sorted(name.replace("\\", "/") for name, _, _ in seals))
        if any("/" in name for name in expected_names):
            observed: list[str] = []
            for directory, child_directories, files in os.walk(root):
                directory_path = Path(directory)
                for child in child_directories:
                    metadata = (directory_path / child).lstat()
                    if not stat.S_ISDIR(metadata.st_mode) or _is_link_or_reparse(metadata):
                        raise _InputError("sealed directory changed")
                observed.extend(
                    str((directory_path / name).relative_to(root)).replace("\\", "/")
                    for name in files
                )
            names = tuple(sorted(observed))
        else:
            with os.scandir(root) as entries:
                names = tuple(sorted(entry.name for entry in entries))
        if names != expected_names:
            raise _InputError("sealed inventory changed")
        for name, expected_identity, expected_content in seals:
            metadata = (root / name).lstat()
            if (
                not stat.S_ISREG(metadata.st_mode)
                or _is_link_or_reparse(metadata)
                or getattr(metadata, "st_nlink", 1) != 1
                or _identity(metadata) != expected_identity
                or _content_metadata(metadata) != expected_content
            ):
                raise _InputError("sealed file changed")
    except _InputError:
        raise
    except Exception:
        raise _InputError("sealed file verification failed") from None


def _validate_path(path: Path, *, directory: bool) -> os.stat_result:
    try:
        current = path
        target = path.lstat()
        while True:
            metadata = current.lstat()
            if _is_link_or_reparse(metadata):
                raise _InputError("filesystem object is unsafe")
            if current == current.parent:
                break
            current = current.parent
        expected = stat.S_ISDIR if directory else stat.S_ISREG
        if not expected(target.st_mode):
            raise _InputError("filesystem object has invalid type")
        if not directory and getattr(target, "st_nlink", 1) != 1:
            raise _InputError("hard links are forbidden")
        _identity(target)
        return target
    except _InputError:
        raise
    except Exception:
        raise _InputError("filesystem object is unavailable") from None


def _read_once(path: Path, initial: os.stat_result, limit: int) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise _InputError("filesystem object is unsafe") from None
        raise _InputError("filesystem object is unavailable") from None
    try:
        before = os.fstat(descriptor)
        if (
            not stat.S_ISREG(before.st_mode)
            or _is_link_or_reparse(before)
            or getattr(before, "st_nlink", 1) != 1
            or _identity(initial) != _identity(before)
        ):
            raise _InputError("filesystem identity changed")
        content = bytearray()
        while len(content) <= limit:
            chunk = os.read(descriptor, min(65_536, limit + 1 - len(content)))
            if type(chunk) is not bytes:
                raise _InputError("filesystem read failed")
            if not chunk:
                break
            content.extend(chunk)
        if len(content) > limit:
            raise _InputError("file exceeds size limit")
        after, current = os.fstat(descriptor), path.lstat()
        identities = {_identity(initial), _identity(before), _identity(after), _identity(current)}
        if (
            len(identities) != 1
            or not stat.S_ISREG(after.st_mode)
            or not stat.S_ISREG(current.st_mode)
            or _is_link_or_reparse(after)
            or _is_link_or_reparse(current)
            or getattr(after, "st_nlink", 1) != 1
            or getattr(current, "st_nlink", 1) != 1
            or _content_metadata(before) != _content_metadata(after)
            or len(content) != after.st_size
        ):
            raise _InputError("filesystem identity changed")
        return bytes(content)
    except _InputError:
        raise
    except Exception:
        raise _InputError("filesystem read failed") from None
    finally:
        try:
            os.close(descriptor)
        except OSError:
            pass


def _read_directory(
    root: Path,
    expected_names: tuple[str, ...],
    *,
    artifacts: tuple[str, ...],
    cumulative_limit: int,
) -> tuple[dict[str, bytes], tuple[FileSeal, ...]]:
    initial = _validate_path(root, directory=True)
    try:
        names: list[str] = []
        with os.scandir(root) as entries:
            for entry in entries:
                if len(names) >= MAX_DIRECTORY_ENTRIES:
                    raise _InputError("directory has too many entries")
                if type(entry.name) is not str:
                    raise _InputError("directory name is invalid")
                names.append(entry.name)
        if _identity(initial) != _identity(root.lstat()) or _is_link_or_reparse(root.lstat()):
            raise _InputError("directory identity changed")
    except _InputError:
        raise
    except Exception:
        raise _InputError("directory is unavailable") from None
    normalized_names = {unicodedata.normalize("NFKC", name).casefold() for name in names}
    if (
        len(normalized_names) != len(names)
        or set(names) != set(expected_names)
        or len(names) != len(expected_names)
    ):
        raise _InputError("directory inventory is invalid")
    result: dict[str, bytes] = {}
    seals: list[FileSeal] = []
    total = 0
    for name in expected_names:
        metadata = _validate_path(root / name, directory=False)
        limit = (
            MAX_CHECKSUM_BYTES
            if name == "SHA256SUMS.txt"
            else MAX_MARKDOWN_BYTES
            if name.endswith(".md")
            else MAX_JSON_BYTES
        )
        remaining = cumulative_limit - total
        if remaining < 0:
            raise _InputError("directory exceeds cumulative limit")
        result[name] = _read_once(root / name, metadata, min(limit, remaining))
        seals.append((name, _identity(metadata), _content_metadata(metadata)))
        total += len(result[name])
    if total > cumulative_limit or _identity(initial) != _identity(root.lstat()):
        raise _InputError("directory changed")
    _validate_manifest(result, artifacts)
    return result, tuple(seals)


def _validate_manifest(files: dict[str, bytes], artifacts: tuple[str, ...]) -> None:
    manifest = files["SHA256SUMS.txt"]
    if manifest.startswith(codecs.BOM_UTF8):
        raise _InputError("checksum manifest contains BOM")
    if b"\r\n" in manifest:
        remainder = manifest.replace(b"\r\n", b"")
        if b"\r" in remainder or b"\n" in remainder or not manifest.endswith(b"\r\n"):
            raise _InputError("checksum line endings are mixed")
        normalized = manifest.replace(b"\r\n", b"\n")
    else:
        normalized = manifest
    if b"\r" in normalized or not normalized.endswith(b"\n"):
        raise _InputError("checksum line endings are invalid")
    lines = normalized[:-1].split(b"\n")
    parsed: list[tuple[str, str]] = []
    for line in lines:
        match = CHECKSUM_RE.fullmatch(line)
        if match is None:
            raise _InputError("checksum manifest is invalid")
        parsed.append((match.group(2).decode("ascii"), match.group(1).decode("ascii")))
    if tuple(name for name, _ in parsed) != artifacts or len(parsed) != len(artifacts):
        raise _InputError("checksum inventory is invalid")
    for name, expected in parsed:
        if not hmac.compare_digest(hashlib.sha256(files[name]).hexdigest(), expected):
            raise _InputError("artifact checksum mismatch")


def _unique_object(pairs: Iterable[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if type(key) is not str or key in result:
            raise _InputError("duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value: str) -> object:
    del value
    raise _InputError("non-finite JSON number")


def _finite_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise _InputError("non-finite JSON number")
    return parsed


def _restricted_json(content: bytes) -> dict[str, object]:
    if content.startswith(codecs.BOM_UTF8):
        raise _InputError("UTF-8 BOM is forbidden")
    try:
        parsed = json.loads(
            content.decode("utf-8", errors="strict"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
            parse_float=_finite_float,
        )
    except _InputError:
        raise
    except Exception:
        raise _InputError("restricted JSON is invalid") from None
    if type(parsed) is not dict:
        raise _InputError("JSON root must be an object")
    pending = [(parsed, 0)]
    visited = 0
    while pending:
        value, depth = pending.pop()
        visited += 1
        if visited > MAX_JSON_NODES or depth > MAX_JSON_DEPTH:
            raise _InputError("restricted JSON structure exceeds limits")
        if type(value) is dict:
            pending.extend((item, depth + 1) for item in value.values())
        elif type(value) is list:
            pending.extend((item, depth + 1) for item in value)
    return parsed


def _model(model_type, content: bytes, schema: str):
    raw = _restricted_json(content)
    if raw.get("schema_version") != schema:
        raise _InputError("artifact schema is unsupported")
    try:
        value = model_type.model_validate_json(content, strict=True)
        if type(value) is not model_type or value.model_dump(mode="json", warnings="error") != raw:
            raise TypeError
        value = _round_trip(model_type, value)
        canonical = _canonical_json(value)
        expected = canonical
        if content.endswith(b"\r\n"):
            if b"\r" in content[:-2] or b"\n" in content[:-2]:
                raise ValueError
            expected = canonical[:-1] + b"\r\n"
        if expected != content:
            raise ValueError
        return value
    except Exception:
        raise _InputError("artifact model is incoherent") from None


def _round_trip(model_type, value):
    if type(value) is not model_type:
        raise _InputError("boundary returned invalid type")
    try:
        rebuilt = model_type.model_validate_json(
            value.model_dump_json(warnings="error"), strict=True
        )
    except Exception:
        raise _InputError("boundary returned incoherent value") from None
    if rebuilt != value:
        raise _InputError("boundary returned non-normalized value")
    return rebuilt


def _parse_approval(files: dict[str, bytes]) -> dict[str, object]:
    schemas = (
        (PublicationCandidate, "afos.publication-candidate/v0"),
        (TestRunReport, "afos.test-run-report/v0"),
        (PublicationPolicyV0, "afos.publication-policy/v0"),
        (PublicationPolicyEvaluation, "afos.publication-policy-evaluation/v0"),
        (PublicationReadinessBundleV0, "afos.publication-readiness-bundle/v0"),
        (FinalReviewPacketV0, "afos.final-review-packet/v0"),
        (AutomatedReviewEvidenceV0, "afos.automated-review-evidence/v0"),
        (HumanApprovalAttestationV0, "afos.human-approval-attestation/v0"),
        (ApprovalGovernanceOutcome, "afos.approval-governance-outcome/v1"),
    )
    names = APPROVAL_ARTIFACTS[1:8] + APPROVAL_ARTIFACTS[9:11]
    values = [
        _model(kind, files[name], schema)
        for name, (kind, schema) in zip(names, schemas, strict=True)
    ]
    keys = (
        "candidate",
        "report",
        "policy",
        "evaluation",
        "readiness",
        "packet",
        "evidence",
        "human",
        "approval",
    )
    chain = dict(zip(keys, values, strict=True))
    upstream = _restricted_json(files[APPROVAL_ARTIFACTS[0]])
    projections = {
        "readiness": chain["readiness"],
        "candidate": chain["candidate"],
        "test_report": chain["report"],
        "policy": chain["policy"],
        "policy_evaluation": chain["evaluation"],
    }
    if (
        _canonical_json(upstream) != files[APPROVAL_ARTIFACTS[0]]
        or set(upstream) != set(projections)
        or any(
            value.model_dump(mode="json", warnings="error") != upstream[key]
            for key, value in projections.items()
        )
    ):
        raise _InputError("upstream envelope is incoherent")
    return chain


def _replay_rule_pack(pack_root: Path, chain: dict[str, object]) -> tuple[FileSeal, ...]:
    initial = _validate_path(pack_root, directory=True)
    try:
        draft = validate_draft_rule_pack(pack_root)
        if draft.manifest is None:
            raise _InputError("manifest is unavailable")
        documents = load_declared_candidate_documents(pack_root, draft)
        if (
            type(documents) is not tuple
            or len(documents) != 25
            or any(type(item) is not LoadedEditorialDocument for item in documents)
        ):
            raise _InputError("document catalog is invalid")
        document_map = {item.source_file: item.content for item in documents}
        suites = tuple(
            EditorialRuleTestSuiteV0.model_validate(
                parse_editorial_yaml(document_map[item.path], source_file=item.path)
            )
            for item in draft.manifest.test_vector_files
        )
        candidate, report, evaluation = chain["candidate"], chain["report"], chain["evaluation"]
        outcome = build_piemonte_publication_readiness(
            draft,
            documents,
            suites,
            candidate_id=candidate.candidate_id,
            candidate_created_at=candidate.created_at,
            candidate_created_by=candidate.created_by,
            run_id=report.run_id,
            executed_at=report.executed_at,
            executed_by=report.executed_by,
            evaluation_id=evaluation.evaluation_id,
            evaluated_at=evaluation.evaluated_at,
            evaluated_by=evaluation.evaluated_by,
        )
        if (
            outcome.bundle is None
            or outcome.bundle.status is not PublicationReadinessStatus.READY_FOR_HUMAN_REVIEW
            or outcome.bundle != chain["readiness"]
            or draft.manifest.pack_id != EXPECTED_PACK_ID
            or draft.manifest.pack_version != EXPECTED_PACK_VERSION
            or draft.manifest.measure_version != EXPECTED_MEASURE_VERSION
            or len(draft.manifest.interpretations) != 12
            or len(draft.compiled_rules) != 12
        ):
            raise _InputError("Rule Pack replay mismatch")
        inventory = inspect_rule_pack_root(pack_root)
        if type(inventory.files) is not tuple or len(inventory.files) != 26:
            raise _InputError("Rule Pack inventory mismatch")
        tree: dict[str, bytes] = {}
        seals: list[FileSeal] = []
        for name in inventory.files:
            metadata = _validate_path(pack_root / name, directory=False)
            tree[name] = _read_once(pack_root / name, metadata, MAX_JSON_BYTES)
            seals.append((name, _identity(metadata), _content_metadata(metadata)))
        if _tree_digest(tree) != EXPECTED_TREE_SHA256:
            raise _InputError("Rule Pack tree mismatch")
        final = pack_root.lstat()
        if _identity(initial) != _identity(final) or _is_link_or_reparse(final):
            raise _InputError("Rule Pack directory changed")
        return tuple(seals)
    except _InputError:
        raise
    except Exception:
        raise _InputError("Rule Pack replay failed") from None


def _tree_digest(files: dict[str, bytes]) -> str:
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(files[name])
        digest.update(b"\0")
    return digest.hexdigest()


def _replay_approval(chain: dict[str, object], files: dict[str, bytes]) -> ApprovalRecordV1:
    candidate, report, policy, evaluation = (
        chain["candidate"],
        chain["report"],
        chain["policy"],
        chain["evaluation"],
    )
    readiness, packet, evidence, human, persisted = (
        chain["readiness"],
        chain["packet"],
        chain["evidence"],
        chain["human"],
        chain["approval"],
    )
    rebuilt_packet = build_piemonte_final_review_packet(
        readiness,
        candidate,
        report,
        policy,
        evaluation,
        packet_id=packet.packet_id,
        prepared_at=packet.prepared_at,
        prepared_by=packet.prepared_by,
    )
    rebuilt_evidence = build_piemonte_automated_review_evidence(
        rebuilt_packet,
        evidence.findings,
        evidence_id=evidence.evidence_id,
        reviewer_id=evidence.reviewer_id,
        actor_kind=evidence.actor_kind,
        system_id=evidence.system_id,
        model_id=evidence.model_id,
        assessment=evidence.decision,
        generated_at=evidence.generated_at,
    )
    markdown = files[APPROVAL_ARTIFACTS[8]]
    rendered = render_piemonte_human_verification_markdown(
        rebuilt_packet, rebuilt_evidence
    ).encode()
    rebuilt_human = build_piemonte_human_approval_attestation(
        rebuilt_packet,
        rebuilt_evidence,
        attestation_id=human.attestation_id,
        actor_id=human.actor_id,
        actor_kind=human.actor_kind,
        role=human.role,
        decision=human.decision,
        attested_at=human.attested_at,
        decision_record_id=human.decision_record_id,
    )
    record = persisted.approval_record
    if (
        rebuilt_packet != packet
        or rebuilt_evidence != evidence
        or rebuilt_human != human
        or b"\r" in markdown.replace(b"\r\n", b"")
        or markdown.replace(b"\r\n", b"\n") != rendered
        or persisted.status is not ApprovalGovernanceOutcomeStatus.COMPLETED
        or record is None
        or record.status is not ApprovalRecordV1Status.APPROVED
        or record.governance_profile is not GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER
        or record.assurance_level is not AssuranceLevel.HUMAN_CONFIRMED
        or len(record.human_attestations) != 1
        or len(record.automated_review_evidence) != 1
        or record.human_attestations[0].actor_kind is not ActorKind.HUMAN
        or record.human_attestations[0].role is not GovernanceRole.ACCOUNTABLE_PUBLISHER
        or record.human_attestations[0].decision is not ApprovalDecision.APPROVE
        or record.automated_review_evidence[0].actor_kind is not ActorKind.AUTOMATED_SYSTEM
        or record.automated_review_evidence[0].decision is not ApprovalDecision.APPROVE
        or persisted.blocking_findings
    ):
        raise _InputError("approval replay mismatch")
    rebuilt = evaluate_piemonte_publication_approval(
        candidate,
        report,
        policy,
        evaluation,
        readiness,
        rebuilt_packet,
        rebuilt_evidence,
        rebuilt_human,
        approval_record_id=record.approval_record_id,
        recorded_at=record.recorded_at,
        recorded_by=record.recorded_by,
    )
    if rebuilt != persisted or rebuilt.approval_record != record:
        raise _InputError("approval governance replay mismatch")
    return _round_trip(ApprovalRecordV1, record)


def _replay_release(
    chain: dict[str, object],
    approval_record: ApprovalRecordV1,
    approval_files: dict[str, bytes],
    release_files: dict[str, bytes],
) -> tuple[RulePackReleaseV1, ExecutableRulePackV1]:
    if release_files[RELEASE_ARTIFACTS[0]] != approval_files[APPROVAL_ARTIFACTS[10]]:
        raise _InputError("approval copy mismatch")
    release = _model(
        RulePackReleaseV1,
        release_files[RELEASE_ARTIFACTS[1]],
        "afos.rule-pack-release/v1",
    )
    pack = _model(
        ExecutableRulePackV1,
        release_files[RELEASE_ARTIFACTS[2]],
        "afos.executable-rule-pack/v1",
    )
    persisted = _model(
        PublicationReleaseOutcomeV1,
        release_files[RELEASE_ARTIFACTS[3]],
        "afos.publication-release-outcome/v1",
    )
    rebuilt = build_publication_release_v1(
        chain["candidate"],
        chain["report"],
        chain["policy"],
        chain["evaluation"],
        approval_record,
        release_id=release.release_id,
        released_at=release.released_at,
        released_by=release.released_by,
        decision_record_id=release.decision_record_id,
    )
    rebuilt = _round_trip(PublicationReleaseOutcomeV1, rebuilt)
    if (
        persisted != rebuilt
        or persisted.rule_pack_release != release
        or persisted.executable_rule_pack != pack
        or _canonical_json(rebuilt) != release_files[RELEASE_ARTIFACTS[3]]
        or _canonical_json(release) != release_files[RELEASE_ARTIFACTS[1]]
        or _canonical_json(pack) != release_files[RELEASE_ARTIFACTS[2]]
        or persisted.status is not PublicationReleaseOutcomeStatus.RELEASED
        or persisted.blocking_findings
        or persisted.release_violations
        or len(release.transitions) != 12
        or len(pack.entries) != 12
        or tuple((x.rule_id, x.rule_version) for x in release.transitions)
        != tuple((x.rule_id, x.rule_version) for x in pack.entries)
        or release.release_id != EXPECTED_RELEASE_ID
        or not hmac.compare_digest(release.release_sha256, EXPECTED_RELEASE_SHA256)
        or not hmac.compare_digest(pack.release_sha256, EXPECTED_RELEASE_SHA256)
        or not hmac.compare_digest(
            pack.executable_rule_pack_sha256, EXPECTED_EXECUTABLE_RULE_PACK_SHA256
        )
        or not hmac.compare_digest(rule_pack_release_v1_sha256(release), release.release_sha256)
        or not hmac.compare_digest(
            executable_rule_pack_v1_sha256(pack), pack.executable_rule_pack_sha256
        )
        or not hmac.compare_digest(
            executable_rule_catalog_sha256(pack.entries), pack.executable_catalog_sha256
        )
        or any(
            not hmac.compare_digest(executable_rule_sha256(item), item.executable_rule_sha256)
            for item in pack.entries
        )
        or release.governance_profile is not GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER
        or release.assurance_level is not AssuranceLevel.HUMAN_CONFIRMED
        or release.approval_status is not ApprovalRecordV1Status.APPROVED
        or pack.governance_profile is not GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER
        or pack.assurance_level is not AssuranceLevel.HUMAN_CONFIRMED
        or pack.approval_status is not ApprovalRecordV1Status.APPROVED
        or release.released_at < approval_record.recorded_at
    ):
        raise _InputError("release replay mismatch")
    return release, pack


def _canonical_json(value: object) -> bytes:
    try:
        payload = (
            value.model_dump(mode="json", warnings="error")
            if hasattr(value, "model_dump")
            else value
        )
        return (
            json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
            + "\n"
        ).encode("utf-8", errors="strict")
    except Exception:
        raise _InputError("serialization failed") from None


def _write_stdout(content: bytes) -> None:
    stream = getattr(sys.stdout, "buffer", None)
    if stream is None or type(content) is not bytes:
        raise _InputError("stdout is unavailable")
    written = stream.write(content)
    if type(written) is not int or written != len(content):
        raise _InputError("stdout write failed")


def _write_error(message: str) -> None:
    try:
        sys.stderr.write(message + "\n")
    except Exception:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
