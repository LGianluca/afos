from __future__ import annotations

import codecs
import json
from enum import StrEnum

from app.models.approval_governance import (
    ApprovalRecordV1,
    AutomatedReviewEvidenceV0,
    HumanApprovalAttestationV0,
)
from app.models.release import MAX_RULES, ExecutableRuleEntry
from app.models.release_governance import (
    ExecutableRulePackV1,
    RuleLifecycleTransitionV1,
    RulePackReleaseV1,
)
from app.rule_packs.release_registry_governance import (
    MAX_REGISTRY_ENTRIES_V1,
    MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES_V1,
    RulePackReleaseRegistryEntryV2,
    RulePackReleaseRegistryV2,
)

MAX_SERIALIZED_REGISTRY_BYTES_V2 = 4 * 1024 * 1024
MAX_SERIALIZED_REGISTRY_DEPTH_V2 = 32
MAX_SERIALIZED_REGISTRY_NODES_V2 = 100_000
MAX_SERIALIZED_INTEGER_DIGITS_V2 = 100


class GovernedRegistryV2LoaderReason(StrEnum):
    SERIALIZED_REGISTRY_INVALID = "SERIALIZED_REGISTRY_INVALID"
    SERIALIZED_REGISTRY_LIMIT_EXCEEDED = "SERIALIZED_REGISTRY_LIMIT_EXCEEDED"
    UNSUPPORTED_REGISTRY_SCHEMA = "UNSUPPORTED_REGISTRY_SCHEMA"
    REGISTRY_ENTRY_LIMIT_EXCEEDED = "REGISTRY_ENTRY_LIMIT_EXCEEDED"
    REGISTRY_RULE_LIMIT_EXCEEDED = "REGISTRY_RULE_LIMIT_EXCEEDED"
    REGISTRY_GRAPH_INCOHERENT = "REGISTRY_GRAPH_INCOHERENT"


class GovernedRegistryV2LoaderError(ValueError):
    def __init__(self, code: GovernedRegistryV2LoaderReason) -> None:
        self.code = code
        super().__init__(code.value.lower().replace("_", " "))


class _DuplicateKeyError(ValueError):
    pass


def preflight_governed_registry_v2(registry: object) -> None:
    """Bound and fully revalidate one already-materialized exact v2 graph."""
    if type(registry) is not RulePackReleaseRegistryV2:
        _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)
    entries = registry.entries
    if type(entries) is not tuple:
        _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)
    if len(entries) > MAX_REGISTRY_ENTRIES_V1:
        _fail(GovernedRegistryV2LoaderReason.REGISTRY_ENTRY_LIMIT_EXCEEDED)
    total_rules = 0
    for entry in entries:
        if type(entry) is not RulePackReleaseRegistryEntryV2:
            _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)
        approval = entry.approval_record
        release = entry.rule_pack_release
        pack = entry.executable_rule_pack
        if (
            type(approval) is not ApprovalRecordV1
            or type(release) is not RulePackReleaseV1
            or type(pack) is not ExecutableRulePackV1
        ):
            _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)
        if (
            type(approval.human_attestations) is not tuple
            or type(approval.automated_review_evidence) is not tuple
            or type(release.transitions) is not tuple
            or type(pack.entries) is not tuple
        ):
            _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)
        total_rules += len(pack.entries)
        if total_rules > MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES_V1:
            _fail(GovernedRegistryV2LoaderReason.REGISTRY_RULE_LIMIT_EXCEEDED)
        if len(pack.entries) > MAX_RULES or len(release.transitions) != len(pack.entries):
            _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)
        if (
            any(
                type(item) is not HumanApprovalAttestationV0 for item in approval.human_attestations
            )
            or any(
                type(item) is not AutomatedReviewEvidenceV0
                for item in approval.automated_review_evidence
            )
            or any(type(item) is not RuleLifecycleTransitionV1 for item in release.transitions)
            or any(type(item) is not ExecutableRuleEntry for item in pack.entries)
        ):
            _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)
    try:
        rebuilt = RulePackReleaseRegistryV2.model_validate_json(
            registry.model_dump_json(warnings="error"), strict=True
        )
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)
    if type(rebuilt) is not RulePackReleaseRegistryV2 or rebuilt != registry:
        _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)


def load_governed_registry_v2_json(payload: bytes) -> RulePackReleaseRegistryV2:
    """Load one restricted standalone v2 registry document without authorization."""
    raw, text = _parse_restricted_json(payload)
    if type(raw) is not dict:
        _fail(GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_INVALID)
    if raw.get("schema_version") != "afos.rule-pack-release-registry/v2":
        _fail(GovernedRegistryV2LoaderReason.UNSUPPORTED_REGISTRY_SCHEMA)
    _raw_preflight(raw)
    try:
        registry = RulePackReleaseRegistryV2.model_validate_json(text, strict=True)
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)
    preflight_governed_registry_v2(registry)
    try:
        rebuilt = RulePackReleaseRegistryV2.model_validate_json(
            registry.model_dump_json(warnings="error"), strict=True
        )
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)
    if type(rebuilt) is not RulePackReleaseRegistryV2 or rebuilt != registry:
        _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)
    return rebuilt


def _parse_restricted_json(payload: bytes) -> tuple[object, str]:
    if type(payload) is not bytes or not payload or payload.startswith(codecs.BOM_UTF8):
        _fail(GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_INVALID)
    if len(payload) > MAX_SERIALIZED_REGISTRY_BYTES_V2:
        _fail(GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_LIMIT_EXCEEDED)
    try:
        text = payload.decode("utf-8", errors="strict")
        raw = json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_number,
            parse_float=_reject_number,
            parse_int=_bounded_integer,
        )
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except GovernedRegistryV2LoaderError:
        raise
    except Exception:
        _fail(GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_INVALID)
    _complexity(raw)
    return raw, text


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if type(key) is not str or key in result:
            raise _DuplicateKeyError
        result[key] = value
    return result


def _reject_number(_value: str) -> object:
    _fail(GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_INVALID)


def _bounded_integer(value: str) -> int:
    if len(value.removeprefix("-")) > MAX_SERIALIZED_INTEGER_DIGITS_V2:
        _fail(GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_LIMIT_EXCEEDED)
    return int(value)


def _complexity(value: object) -> None:
    nodes = 0
    stack = [(value, 1)]
    while stack:
        current, depth = stack.pop()
        nodes += 1
        if nodes > MAX_SERIALIZED_REGISTRY_NODES_V2 or depth > MAX_SERIALIZED_REGISTRY_DEPTH_V2:
            _fail(GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_LIMIT_EXCEEDED)
        if type(current) is dict:
            stack.extend((item, depth + 1) for item in current.values())
        elif type(current) is list:
            stack.extend((item, depth + 1) for item in current)


def _raw_preflight(raw: dict[str, object]) -> None:
    entries = raw.get("entries")
    if type(entries) is not list:
        _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)
    if len(entries) > MAX_REGISTRY_ENTRIES_V1:
        _fail(GovernedRegistryV2LoaderReason.REGISTRY_ENTRY_LIMIT_EXCEEDED)
    total_rules = 0
    for entry in entries:
        if type(entry) is not dict:
            _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)
        release = entry.get("rule_pack_release")
        pack = entry.get("executable_rule_pack")
        if type(release) is not dict or type(pack) is not dict:
            _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)
        transitions = release.get("transitions")
        rules = pack.get("entries")
        if type(transitions) is not list or type(rules) is not list:
            _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)
        total_rules += len(rules)
        if total_rules > MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES_V1:
            _fail(GovernedRegistryV2LoaderReason.REGISTRY_RULE_LIMIT_EXCEEDED)
        if len(rules) > MAX_RULES or len(transitions) != len(rules):
            _fail(GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT)


def _fail(code: GovernedRegistryV2LoaderReason):
    raise GovernedRegistryV2LoaderError(code) from None
