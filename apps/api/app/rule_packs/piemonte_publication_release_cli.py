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
from collections.abc import Iterable
from pathlib import Path
from threading import Lock

import afos_api.rule_packs.piemonte_publication_readiness as readiness_workflow
from afos_api.rule_packs import (
    inspect_rule_pack_root,
    load_declared_candidate_documents,
    parse_editorial_yaml,
    validate_draft_rule_pack,
)
from afos_api.rule_packs.approval_governance_models import (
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
from afos_api.rule_packs.approval_models import ApprovalDecision
from afos_api.rule_packs.candidate_models import (
    CandidatePreparationOutcome,
    CandidatePreparationStatus,
    PublicationCandidate,
)
from afos_api.rule_packs.loader import LoadedEditorialDocument
from afos_api.rule_packs.piemonte_publication_approval import (
    build_piemonte_automated_review_evidence,
    build_piemonte_final_review_packet,
    build_piemonte_human_approval_attestation,
    evaluate_piemonte_publication_approval,
    render_piemonte_human_verification_markdown,
)
from afos_api.rule_packs.piemonte_publication_approval_models import FinalReviewPacketV0
from afos_api.rule_packs.publication_policy_models import (
    PublicationPolicyDecision,
    PublicationPolicyEvaluation,
    PublicationPolicyOutcome,
    PublicationPolicyOutcomeStatus,
    PublicationPolicyV0,
)
from afos_api.rule_packs.publication_readiness_models import (
    PublicationReadinessBundleV0,
    PublicationReadinessOutcome,
    PublicationReadinessStatus,
)
from afos_api.rule_packs.release_governance import build_publication_release_v1
from afos_api.rule_packs.release_governance_models import PublicationReleaseOutcomeV1
from afos_api.rule_packs.release_models import PublicationReleaseOutcomeStatus
from afos_api.rule_packs.runner_models import (
    TestRunOutcome,
    TestRunOutcomeStatus,
    TestRunReport,
    TestRunReportStatus,
)
from afos_api.rule_packs.test_models import EditorialRuleTestSuiteV0, validate_utc_timestamp

MAX_ARGV_ITEMS = 16
MAX_PATH_CHARS = 1024
MAX_JSON_BYTES = 1024 * 1024
MAX_MARKDOWN_BYTES = 64 * 1024
MAX_CHECKSUM_BYTES = 16 * 1024
MAX_APPROVAL_DIRECTORY_BYTES = 4 * 1024 * 1024
MAX_DIRECTORY_ENTRIES = 12
MAX_STDOUT_BYTES = 1024 * 1024

STATIC_ERROR = "piemonte publication release input error"
STATIC_NOT_RELEASED = "piemonte publication release not released"

EXPECTED_RELEASE_ID = "IT.PIE.VDPMI2026.0.2.1.RELEASE.001"
EXPECTED_RELEASED_BY = "YEPA_RESEARCH_GIANLUCA_LAMMINO"
EXPECTED_DECISION_RECORD_ID = "IT.PIE.VDPMI2026.0.2.1.PUBLICATION-RELEASE-DECISION.001"
EXPECTED_PACK_ID = "IT.PIE.VDPMI2026"
EXPECTED_PACK_VERSION = "0.2.1"
EXPECTED_MEASURE_VERSION = "V7_17.07.2026"
EXPECTED_TREE_SHA256 = "405be35574101e6dcb3fe821efc461c2305f57c953148d047841e564896c3b93"

ARTIFACT_NAMES = (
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
DIRECTORY_NAMES = (*ARTIFACT_NAMES, "SHA256SUMS.txt")
SCHEMAS = {
    ARTIFACT_NAMES[1]: "afos.publication-candidate/v0",
    ARTIFACT_NAMES[2]: "afos.test-run-report/v0",
    ARTIFACT_NAMES[3]: "afos.publication-policy/v0",
    ARTIFACT_NAMES[4]: "afos.publication-policy-evaluation/v0",
    ARTIFACT_NAMES[5]: "afos.publication-readiness-bundle/v0",
    ARTIFACT_NAMES[6]: "afos.final-review-packet/v0",
    ARTIFACT_NAMES[7]: "afos.automated-review-evidence/v0",
    ARTIFACT_NAMES[9]: "afos.human-approval-attestation/v0",
    ARTIFACT_NAMES[10]: "afos.approval-governance-outcome/v1",
}
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
CHECKSUM_RE = re.compile(rb"^([0-9a-f]{64})  ([A-Za-z0-9][A-Za-z0-9._-]*)$")
_CAPTURE_LOCK = Lock()


class _InputError(ValueError):
    pass


class _ApplicationBlocked(ValueError):
    pass


class _StaticArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise _InputError("invalid command line")


def _parser() -> argparse.ArgumentParser:
    parser = _StaticArgumentParser(
        prog="python -m afos_api.rule_packs.piemonte_publication_release_cli",
        add_help=False,
    )
    parser.add_argument("--approval-dir", required=True)
    parser.add_argument("--pack-root", required=True)
    parser.add_argument("--release-id", required=True)
    parser.add_argument("--released-at", required=True)
    parser.add_argument("--released-by", required=True)
    parser.add_argument("--decision-record-id", required=True)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _parser().parse_args(_bounded_argv(argv))
        approval_root, pack_root = _validate_arguments(args)
        files = _read_approval_directory(approval_root)
        chain = _parse_chain(files)
        _replay_rule_pack(pack_root, chain)
        approval_record = _replay_approval(chain, files[ARTIFACT_NAMES[8]])
        if args.released_at < approval_record.recorded_at:
            raise _InputError("release timestamp precedes approval")
        outcome = build_publication_release_v1(
            chain["candidate"],
            chain["test_report"],
            chain["policy"],
            chain["policy_evaluation"],
            approval_record,
            release_id=args.release_id,
            released_at=args.released_at,
            released_by=args.released_by,
            decision_record_id=args.decision_record_id,
        )
        outcome = _exact_round_trip(PublicationReleaseOutcomeV1, outcome)
        encoded = _canonical_json(outcome)
        released = outcome.status is PublicationReleaseOutcomeStatus.RELEASED
        if released:
            if (
                outcome.rule_pack_release is None
                or outcome.executable_rule_pack is None
                or outcome.release_violations
                or outcome.blocking_findings
                or len(outcome.rule_pack_release.transitions) != 12
                or len(outcome.executable_rule_pack.entries) != 12
            ):
                raise _InputError("released outcome is incomplete")
        _write_stdout(encoded)
        if not released:
            _write_error(STATIC_NOT_RELEASED)
            return 2
        return 0
    except _ApplicationBlocked:
        _write_error(STATIC_NOT_RELEASED)
        return 2
    except Exception:
        _write_error(STATIC_ERROR)
        return 1


def _bounded_argv(argv: tuple[str, ...] | None) -> tuple[str, ...]:
    supplied: object = sys.argv[1:] if argv is None else argv
    expected_type = list if argv is None else tuple
    if type(supplied) is not expected_type or len(supplied) > MAX_ARGV_ITEMS:
        raise _InputError("argument vector is invalid")
    if any(type(item) is not str or len(item) > MAX_PATH_CHARS for item in supplied):
        raise _InputError("argument token is invalid")
    return tuple(supplied)


def _validate_arguments(args: argparse.Namespace) -> tuple[Path, Path]:
    for value in (args.approval_dir, args.pack_root):
        if (
            type(value) is not str
            or not 1 <= len(value) <= MAX_PATH_CHARS
            or any(ord(character) < 32 or ord(character) == 127 for character in value)
        ):
            raise _InputError("path is invalid")
    metadata = (args.release_id, args.released_by, args.decision_record_id)
    if any(type(value) is not str or IDENTIFIER_RE.fullmatch(value) is None for value in metadata):
        raise _InputError("release metadata is invalid")
    if metadata != (
        EXPECTED_RELEASE_ID,
        EXPECTED_RELEASED_BY,
        EXPECTED_DECISION_RECORD_ID,
    ):
        raise _InputError("release metadata does not match the governed decision")
    if type(args.released_at) is not str or len(args.released_at) != 20:
        raise _InputError("release timestamp is invalid")
    try:
        validate_utc_timestamp(args.released_at)
    except Exception:
        raise _InputError("release timestamp is invalid") from None
    roots = (Path(args.approval_dir), Path(args.pack_root))
    if any(not root.is_absolute() for root in roots):
        raise _InputError("paths must be absolute")
    return roots


def _is_link_or_reparse(metadata: os.stat_result) -> bool:
    attributes = getattr(metadata, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return stat.S_ISLNK(metadata.st_mode) or bool(attributes & reparse_flag)


def _identity(metadata: os.stat_result) -> tuple[int, int]:
    device = getattr(metadata, "st_dev", None)
    inode = getattr(metadata, "st_ino", None)
    if type(device) is not int or type(inode) is not int or inode == 0:
        raise _InputError("filesystem identity is unavailable")
    return device, inode


def _validate_ancestors(path: Path, *, directory: bool) -> os.stat_result:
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
            raise _InputError("filesystem object has an invalid type")
        if not directory and getattr(target, "st_nlink", 1) != 1:
            raise _InputError("hard-linked approval files are forbidden")
        _identity(target)
        return target
    except _InputError:
        raise
    except Exception:
        raise _InputError("filesystem object is unavailable") from None


def _read_file_once(path: Path, initial: os.stat_result, limit: int) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise _InputError("filesystem object is unsafe") from None
        raise _InputError("filesystem object is unavailable") from None
    except Exception:
        raise _InputError("filesystem object is unavailable") from None
    try:
        try:
            opened_before = os.fstat(descriptor)
            if (
                not stat.S_ISREG(opened_before.st_mode)
                or _is_link_or_reparse(opened_before)
                or getattr(opened_before, "st_nlink", 1) != 1
                or _identity(initial) != _identity(opened_before)
            ):
                raise _InputError("filesystem identity changed")
            content = bytearray()
            while len(content) <= limit:
                chunk = os.read(descriptor, min(65_536, limit + 1 - len(content)))
                if type(chunk) is not bytes:
                    raise _InputError("filesystem read returned an invalid type")
                if not chunk:
                    break
                content.extend(chunk)
            if len(content) > limit:
                raise _InputError("file exceeds its size limit")
            opened_after = os.fstat(descriptor)
            current = path.lstat()
            if (
                not stat.S_ISREG(opened_after.st_mode)
                or not stat.S_ISREG(current.st_mode)
                or _is_link_or_reparse(opened_after)
                or _is_link_or_reparse(current)
                or getattr(opened_after, "st_nlink", 1) != 1
                or getattr(current, "st_nlink", 1) != 1
                or len(
                    {
                        _identity(initial),
                        _identity(opened_before),
                        _identity(opened_after),
                        _identity(current),
                    }
                )
                != 1
                or _content_metadata(opened_before) != _content_metadata(opened_after)
                or len(content) != opened_after.st_size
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


def _content_metadata(metadata: os.stat_result) -> tuple[int, int, int]:
    return (
        metadata.st_size,
        getattr(metadata, "st_mtime_ns", int(metadata.st_mtime * 1_000_000_000)),
        getattr(metadata, "st_ctime_ns", int(metadata.st_ctime * 1_000_000_000)),
    )


def _read_approval_directory(root: Path) -> dict[str, bytes]:
    initial = _validate_ancestors(root, directory=True)
    try:
        names: list[str] = []
        with os.scandir(root) as entries:
            for entry in entries:
                if len(names) >= MAX_DIRECTORY_ENTRIES:
                    raise _InputError("approval directory has too many entries")
                if type(entry.name) is not str:
                    raise _InputError("approval directory name is invalid")
                names.append(entry.name)
        current = root.lstat()
        if _identity(initial) != _identity(current) or _is_link_or_reparse(current):
            raise _InputError("approval directory identity changed")
    except _InputError:
        raise
    except Exception:
        raise _InputError("approval directory is unavailable") from None
    if len({name.casefold() for name in names}) != len(names):
        raise _InputError("approval directory contains duplicate names")
    if set(names) != set(DIRECTORY_NAMES) or len(names) != len(DIRECTORY_NAMES):
        raise _InputError("approval directory inventory is invalid")
    result: dict[str, bytes] = {}
    total = 0
    for name in DIRECTORY_NAMES:
        path = root / name
        metadata = _validate_ancestors(path, directory=False)
        limit = (
            MAX_CHECKSUM_BYTES
            if name == "SHA256SUMS.txt"
            else MAX_MARKDOWN_BYTES
            if name.endswith(".md")
            else MAX_JSON_BYTES
        )
        remaining = MAX_APPROVAL_DIRECTORY_BYTES - total
        if remaining < 0:
            raise _InputError("approval directory exceeds its cumulative size limit")
        result[name] = _read_file_once(path, metadata, min(limit, remaining))
        total += len(result[name])
        if total > MAX_APPROVAL_DIRECTORY_BYTES:
            raise _InputError("approval directory exceeds its cumulative size limit")
    final = root.lstat()
    if _identity(initial) != _identity(final) or _is_link_or_reparse(final):
        raise _InputError("approval directory identity changed")
    _validate_checksum_manifest(result)
    return result


def _validate_checksum_manifest(files: dict[str, bytes]) -> None:
    manifest = files["SHA256SUMS.txt"]
    if manifest.startswith(codecs.BOM_UTF8):
        raise _InputError("checksum manifest contains a BOM")
    normalized = manifest.replace(b"\r\n", b"\n")
    if b"\r" in normalized or not normalized.endswith(b"\n"):
        raise _InputError("checksum manifest line endings are invalid")
    lines = normalized[:-1].split(b"\n")
    if len(lines) != len(ARTIFACT_NAMES) or any(not line for line in lines):
        raise _InputError("checksum manifest line count is invalid")
    parsed: list[tuple[str, str]] = []
    for line in lines:
        match = CHECKSUM_RE.fullmatch(line)
        if match is None:
            raise _InputError("checksum manifest format is invalid")
        parsed.append((match.group(2).decode("ascii"), match.group(1).decode("ascii")))
    names = tuple(name for name, _digest in parsed)
    if names != ARTIFACT_NAMES or len(set(names)) != len(names):
        raise _InputError("checksum manifest inventory is invalid")
    for name, expected in parsed:
        observed = hashlib.sha256(files[name]).hexdigest()
        if not hmac.compare_digest(observed, expected):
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
    result = float(value)
    if not math.isfinite(result):
        raise _InputError("non-finite JSON number")
    return result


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
    return parsed


def _model(model_type, raw: object, expected_schema: str):
    if type(raw) is not dict or raw.get("schema_version") != expected_schema:
        raise _InputError("artifact schema is unsupported")
    try:
        value = model_type.model_validate_json(
            json.dumps(raw, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
            strict=True,
        )
        if type(value) is not model_type:
            raise TypeError
        if value.model_dump(mode="json", warnings="error") != raw:
            raise ValueError
        rebuilt = model_type.model_validate_json(value.model_dump_json(warnings="error"))
        if rebuilt != value:
            raise ValueError
        return value
    except Exception:
        raise _InputError("artifact model is incoherent") from None


def _parse_chain(files: dict[str, bytes]) -> dict[str, object]:
    raw00 = _restricted_json(files[ARTIFACT_NAMES[0]])
    keys = {"readiness", "candidate", "test_report", "policy", "policy_evaluation"}
    if set(raw00) != keys:
        raise _InputError("upstream envelope shape is invalid")
    raw = {
        name: _restricted_json(files[name]) for name in ARTIFACT_NAMES[1:8] + ARTIFACT_NAMES[9:11]
    }
    chain = {
        "candidate": _model(
            PublicationCandidate, raw[ARTIFACT_NAMES[1]], SCHEMAS[ARTIFACT_NAMES[1]]
        ),
        "test_report": _model(TestRunReport, raw[ARTIFACT_NAMES[2]], SCHEMAS[ARTIFACT_NAMES[2]]),
        "policy": _model(PublicationPolicyV0, raw[ARTIFACT_NAMES[3]], SCHEMAS[ARTIFACT_NAMES[3]]),
        "policy_evaluation": _model(
            PublicationPolicyEvaluation,
            raw[ARTIFACT_NAMES[4]],
            SCHEMAS[ARTIFACT_NAMES[4]],
        ),
        "readiness": _model(
            PublicationReadinessBundleV0,
            raw[ARTIFACT_NAMES[5]],
            SCHEMAS[ARTIFACT_NAMES[5]],
        ),
        "packet": _model(FinalReviewPacketV0, raw[ARTIFACT_NAMES[6]], SCHEMAS[ARTIFACT_NAMES[6]]),
        "evidence": _model(
            AutomatedReviewEvidenceV0,
            raw[ARTIFACT_NAMES[7]],
            SCHEMAS[ARTIFACT_NAMES[7]],
        ),
        "human": _model(
            HumanApprovalAttestationV0,
            raw[ARTIFACT_NAMES[9]],
            SCHEMAS[ARTIFACT_NAMES[9]],
        ),
        "approval_outcome": _model(
            ApprovalGovernanceOutcome,
            raw[ARTIFACT_NAMES[10]],
            SCHEMAS[ARTIFACT_NAMES[10]],
        ),
    }
    for key in keys:
        value = chain[key]
        if value.model_dump(mode="json", warnings="error") != raw00[key]:
            raise _InputError("upstream envelope projection mismatch")
    chain["upstream_raw"] = raw00
    return chain


def _replay_rule_pack(pack_root: Path, chain: dict[str, object]) -> None:
    root_initial = _validate_ancestors(pack_root, directory=True)
    try:
        draft = validate_draft_rule_pack(pack_root)
        if draft.manifest is None:
            raise _InputError("rule pack manifest is unavailable")
        documents = load_declared_candidate_documents(pack_root, draft)
        if (
            type(documents) is not tuple
            or len(documents) != 25
            or any(type(item) is not LoadedEditorialDocument for item in documents)
        ):
            raise _InputError("rule pack document catalog is invalid")
        document_map = {item.source_file: item.content for item in documents}
        suites = tuple(
            EditorialRuleTestSuiteV0.model_validate(
                parse_editorial_yaml(document_map[item.path], source_file=item.path)
            )
            for item in draft.manifest.test_vector_files
        )
        candidate = chain["candidate"]
        report = chain["test_report"]
        evaluation = chain["policy_evaluation"]
        outcome, captured = _capture_readiness(
            draft,
            documents,
            suites,
            candidate=candidate,
            report=report,
            evaluation=evaluation,
        )
        readiness = _exact_round_trip(PublicationReadinessOutcome, outcome)
        rebuilt = {
            "readiness": readiness.bundle.model_dump(mode="json", warnings="error"),
            "candidate": captured["candidate"].model_dump(mode="json", warnings="error"),
            "test_report": captured["test_report"].model_dump(mode="json", warnings="error"),
            "policy": captured["policy"].model_dump(mode="json", warnings="error"),
            "policy_evaluation": captured["policy_evaluation"].model_dump(
                mode="json", warnings="error"
            ),
        }
        if rebuilt != chain["upstream_raw"]:
            raise _InputError("rule pack replay does not match the upstream envelope")
        manifest = draft.manifest
        expected_readiness = chain["readiness"]
        if (
            manifest.pack_id != EXPECTED_PACK_ID
            or manifest.pack_version != EXPECTED_PACK_VERSION
            or manifest.measure_version != EXPECTED_MEASURE_VERSION
            or len(manifest.interpretations) != 12
            or any(item.status.value != "APPROVED" for item in manifest.interpretations)
            or len(draft.compiled_rules) != 12
            or draft.report.pack_semantic_sha256 != expected_readiness.draft_pack_semantic_sha256
            or hashlib.sha256(document_map["manifest.yaml"]).hexdigest()
            != expected_readiness.manifest_source_sha256
            or expected_readiness.status is not PublicationReadinessStatus.READY_FOR_HUMAN_REVIEW
            or expected_readiness.official_completed_case_count != 49
            or expected_readiness.official_passed_case_count != 49
            or expected_readiness.official_failed_case_count != 0
            or expected_readiness.official_blocked_case_count != 0
        ):
            raise _InputError("rule pack invariants do not match")
        inventory = inspect_rule_pack_root(pack_root)
        if type(inventory.files) is not tuple or len(inventory.files) != 26:
            raise _InputError("rule pack inventory does not match")
        tree_files: dict[str, bytes] = {}
        for name in inventory.files:
            if type(name) is not str or name in tree_files:
                raise _InputError("rule pack inventory does not match")
            path = pack_root / name
            metadata = _validate_ancestors(path, directory=False)
            tree_files[name] = _read_file_once(path, metadata, MAX_JSON_BYTES)
        if _tree_digest(tree_files) != EXPECTED_TREE_SHA256:
            raise _InputError("rule pack byte tree does not match")
        root_final = pack_root.lstat()
        if _identity(root_initial) != _identity(root_final) or _is_link_or_reparse(root_final):
            raise _InputError("rule pack directory identity changed")
    except _InputError:
        raise
    except Exception:
        raise _InputError("rule pack replay failed") from None


def _capture_readiness(draft, documents, suites, *, candidate, report, evaluation):
    with _CAPTURE_LOCK:
        captured: dict[str, object] = {}
        counts = {"candidate": 0, "runner": 0, "policy": 0, "evaluation": 0}
        originals = (
            readiness_workflow.prepare_candidate,
            readiness_workflow.run_candidate_tests,
            readiness_workflow.build_piemonte_publication_policy,
            readiness_workflow.evaluate_publication_policy,
        )

        def capture(name, model_type, function):
            def wrapper(*args, **kwargs):
                counts[name] += 1
                if counts[name] != 1:
                    raise _InputError("upstream boundary call count is invalid")
                value = _exact_round_trip(model_type, function(*args, **kwargs))
                captured[name] = value
                return value

            return wrapper

        readiness_workflow.prepare_candidate = capture(
            "candidate", CandidatePreparationOutcome, originals[0]
        )
        readiness_workflow.run_candidate_tests = capture("runner", TestRunOutcome, originals[1])
        readiness_workflow.build_piemonte_publication_policy = capture(
            "policy", PublicationPolicyV0, originals[2]
        )
        readiness_workflow.evaluate_publication_policy = capture(
            "evaluation", PublicationPolicyOutcome, originals[3]
        )
        try:
            supplied = readiness_workflow.build_piemonte_publication_readiness(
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
        finally:
            (
                readiness_workflow.prepare_candidate,
                readiness_workflow.run_candidate_tests,
                readiness_workflow.build_piemonte_publication_policy,
                readiness_workflow.evaluate_publication_policy,
            ) = originals
        if counts != {"candidate": 1, "runner": 1, "policy": 1, "evaluation": 1}:
            raise _InputError("upstream boundary call count is invalid")
        candidate_outcome = captured["candidate"]
        run_outcome = captured["runner"]
        policy_outcome = captured["evaluation"]
        if (
            candidate_outcome.report.status is not CandidatePreparationStatus.READY
            or candidate_outcome.candidate is None
            or run_outcome.status is not TestRunOutcomeStatus.COMPLETED
            or run_outcome.test_report is None
            or run_outcome.test_report.status is not TestRunReportStatus.PASSED
            or policy_outcome.status is not PublicationPolicyOutcomeStatus.COMPLETED
            or policy_outcome.evaluation is None
            or policy_outcome.evaluation.decision is not PublicationPolicyDecision.SATISFIED
        ):
            raise _ApplicationBlocked("upstream replay is not releasable")
        return supplied, {
            "candidate": candidate_outcome.candidate,
            "test_report": run_outcome.test_report,
            "policy": captured["policy"],
            "policy_evaluation": policy_outcome.evaluation,
        }


def _tree_digest(files: dict[str, bytes]) -> str:
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(files[name])
        digest.update(b"\0")
    return digest.hexdigest()


def _replay_approval(chain: dict[str, object], markdown: bytes) -> ApprovalRecordV1:
    candidate = chain["candidate"]
    report = chain["test_report"]
    policy = chain["policy"]
    evaluation = chain["policy_evaluation"]
    readiness = chain["readiness"]
    packet = chain["packet"]
    evidence = chain["evidence"]
    human = chain["human"]
    persisted = chain["approval_outcome"]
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
    if rebuilt_packet != packet:
        raise _InputError("final review packet replay mismatch")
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
    if rebuilt_evidence != evidence:
        raise _InputError("automated evidence replay mismatch")
    rendered = render_piemonte_human_verification_markdown(rebuilt_packet, rebuilt_evidence).encode(
        "utf-8", errors="strict"
    )
    if b"\r" in markdown.replace(b"\r\n", b"") or markdown.replace(b"\r\n", b"\n") != rendered:
        raise _InputError("verification rendering mismatch")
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
    if rebuilt_human != human:
        raise _InputError("human attestation replay mismatch")
    record = persisted.approval_record
    if (
        persisted.status is not ApprovalGovernanceOutcomeStatus.COMPLETED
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
        raise _ApplicationBlocked("approval outcome does not authorize release")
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
    return _exact_round_trip(ApprovalRecordV1, record)


def _exact_round_trip(model_type, value):
    if type(value) is not model_type:
        raise _InputError("boundary returned an invalid type")
    try:
        rebuilt = model_type.model_validate_json(value.model_dump_json(warnings="error"))
    except Exception:
        raise _InputError("boundary returned an incoherent value") from None
    if rebuilt != value:
        raise _InputError("boundary returned a non-normalized value")
    return rebuilt


def _canonical_json(value: PublicationReleaseOutcomeV1) -> bytes:
    try:
        encoded = (
            json.dumps(
                value.model_dump(mode="json", warnings="error"),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
            + "\n"
        ).encode("utf-8", errors="strict")
    except Exception:
        raise _InputError("release outcome serialization failed") from None
    if len(encoded) > MAX_STDOUT_BYTES:
        raise _InputError("release outcome exceeds stdout limit")
    return encoded


def _write_stdout(payload: bytes) -> None:
    try:
        written = sys.stdout.buffer.write(payload)
        if written != len(payload):
            raise OSError
        sys.stdout.buffer.flush()
    except Exception:
        raise _InputError("stdout write failed") from None


def _write_error(message: str) -> None:
    try:
        sys.stderr.write(message + "\n")
    except Exception:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
