from __future__ import annotations

import hmac

from afos_api.rule_packs.release_hashes import (
    executable_rule_catalog_sha256,
    executable_rule_pack_sha256,
    executable_rule_sha256,
    rule_pack_release_sha256,
)
from afos_api.rule_packs.release_models import (
    ExecutableRuleEntry,
    ExecutableRulePack,
    RuleLifecycleTransition,
    RulePackRelease,
)
from afos_api.rule_packs.release_registry_hashes import (
    rule_pack_release_not_found_record_sha256,
    rule_pack_release_registry_entry_sha256,
    rule_pack_release_registry_sha256,
    rule_pack_release_resolution_record_sha256,
)
from afos_api.rule_packs.release_registry_models import (
    BLOCKING_MESSAGES,
    MAX_REGISTRY_ENTRIES,
    MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES,
    NOT_FOUND_MESSAGES,
    RulePackReleaseActivationStatus,
    RulePackReleaseNotFoundReasonCode,
    RulePackReleaseNotFoundRecordV0,
    RulePackReleaseRegistryEntryV0,
    RulePackReleaseRegistryV0,
    RulePackReleaseResolutionBlockingFinding,
    RulePackReleaseResolutionBlockingReasonCode,
    RulePackReleaseResolutionOutcome,
    RulePackReleaseResolutionRecordV0,
    RulePackReleaseResolutionRequestV0,
    RulePackReleaseResolutionStatus,
)
from afos_api.rules.models import EvaluationContext


def resolve_executable_rule_pack(
    registry: RulePackReleaseRegistryV0,
    request: RulePackReleaseResolutionRequestV0,
) -> RulePackReleaseResolutionOutcome:
    """Resolve exactly one active release without side effects or fallback selection."""
    preflight_failure = _registry_preflight_failure(registry)
    if preflight_failure is not None:
        return _blocked(preflight_failure)
    validated_registry = _revalidate_registry(registry)
    if validated_registry is None:
        return _blocked(
            RulePackReleaseResolutionBlockingReasonCode.INPUT_REGISTRY_INCOHERENT
        )
    validated_request = _revalidate_request(request)
    if validated_request is None:
        return _blocked(
            RulePackReleaseResolutionBlockingReasonCode.INPUT_REQUEST_INCOHERENT
        )
    as_of = validated_request.evaluation_context.as_of
    applicable = tuple(
        entry
        for entry in validated_registry.entries
        if entry.activation_status is RulePackReleaseActivationStatus.ACTIVE
        and entry.measure_id == validated_request.measure_id
        and entry.measure_version == validated_request.measure_version
        and entry.active_from <= as_of <= entry.active_to
    )
    if len(applicable) > 1:
        return _blocked(
            RulePackReleaseResolutionBlockingReasonCode.AMBIGUOUS_ACTIVE_RELEASE
        )
    if _has_active_overlap(validated_registry):
        return _blocked(
            RulePackReleaseResolutionBlockingReasonCode.ACTIVE_RELEASE_INTERVAL_OVERLAP
        )
    if not applicable:
        return _not_found(validated_registry, validated_request)

    entry = applicable[0]
    try:
        values = {
            "schema_version": "afos.rule-pack-release-resolution-record/v0",
            "registry_id": validated_registry.registry_id,
            "registry_sha256": validated_registry.registry_sha256,
            "registry_entry_id": entry.registry_entry_id,
            "registry_entry_sha256": entry.registry_entry_sha256,
            "measure_id": validated_request.measure_id,
            "measure_version": validated_request.measure_version,
            "evaluation_id": validated_request.evaluation_context.evaluation_id,
            "as_of": as_of,
            "release_id": entry.release_id,
            "release_sha256": entry.release_sha256,
            "pack_id": entry.pack_id,
            "pack_version": entry.pack_version,
            "draft_pack_semantic_sha256": entry.draft_pack_semantic_sha256,
            "executable_rule_pack_sha256": entry.executable_rule_pack_sha256,
        }
        record = RulePackReleaseResolutionRecordV0(
            **values,
            resolution_sha256=rule_pack_release_resolution_record_sha256(**values),
        )
        record = RulePackReleaseResolutionRecordV0.model_validate_json(
            RulePackReleaseResolutionRecordV0.model_dump_json(record)
        )
        pack = ExecutableRulePack.model_validate_json(
            ExecutableRulePack.model_dump_json(entry.executable_rule_pack)
        )
        return RulePackReleaseResolutionOutcome(
            status=RulePackReleaseResolutionStatus.RESOLVED,
            executable_rule_pack=pack,
            resolution_record=record,
            not_found_record=None,
            blocking_findings=(),
        )
    except Exception:
        return _blocked(
            RulePackReleaseResolutionBlockingReasonCode.RESOLUTION_BUILD_FAILED
        )


def _registry_preflight_failure(
    registry: RulePackReleaseRegistryV0,
) -> RulePackReleaseResolutionBlockingReasonCode | None:
    try:
        if type(registry) is not RulePackReleaseRegistryV0:
            raise TypeError("unsupported registry")
        entries = registry.entries
        if type(entries) is not tuple:
            raise TypeError("unsupported registry entries")
        if len(entries) > MAX_REGISTRY_ENTRIES:
            return (
                RulePackReleaseResolutionBlockingReasonCode.REGISTRY_ENTRY_LIMIT_EXCEEDED
            )
        total = 0
        for entry in entries:
            if type(entry) is not RulePackReleaseRegistryEntryV0:
                raise TypeError("unsupported registry entry")
            release = entry.rule_pack_release
            pack = entry.executable_rule_pack
            if type(release) is not RulePackRelease or type(pack) is not ExecutableRulePack:
                raise TypeError("unsupported release artifacts")
            transitions = release.transitions
            executable_entries = pack.entries
            if (
                type(transitions) is not tuple
                or type(executable_entries) is not tuple
            ):
                raise TypeError("unsupported release artifact containers")
            transition_count = len(transitions)
            executable_entry_count = len(executable_entries)
            if transition_count != executable_entry_count:
                raise ValueError("release and pack rule counts do not match")
            total += executable_entry_count
            if total > MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES:
                return (
                    RulePackReleaseResolutionBlockingReasonCode.REGISTRY_RULE_LIMIT_EXCEEDED
                )
            if any(type(item) is not RuleLifecycleTransition for item in transitions):
                raise TypeError("unsupported release transitions")
            if any(type(item) is not ExecutableRuleEntry for item in executable_entries):
                raise TypeError("unsupported executable entries")
        return None
    except Exception:
        return RulePackReleaseResolutionBlockingReasonCode.INPUT_REGISTRY_INCOHERENT


def _revalidate_registry(
    registry: RulePackReleaseRegistryV0,
) -> RulePackReleaseRegistryV0 | None:
    try:
        validated = RulePackReleaseRegistryV0.model_validate_json(
            RulePackReleaseRegistryV0.model_dump_json(registry)
        )
        if not _registry_integrity_matches(validated):
            raise ValueError("registry integrity mismatch")
        return validated
    except Exception:
        return None


def _revalidate_request(
    request: RulePackReleaseResolutionRequestV0,
) -> RulePackReleaseResolutionRequestV0 | None:
    try:
        if type(request) is not RulePackReleaseResolutionRequestV0:
            raise TypeError("unsupported request")
        if type(request.evaluation_context) is not EvaluationContext:
            raise TypeError("unsupported evaluation context")
        return RulePackReleaseResolutionRequestV0.model_validate_json(
            RulePackReleaseResolutionRequestV0.model_dump_json(request)
        )
    except Exception:
        return None


def _registry_integrity_matches(registry: RulePackReleaseRegistryV0) -> bool:
    if not hmac.compare_digest(
        rule_pack_release_registry_sha256(registry), registry.registry_sha256
    ):
        return False
    for entry in registry.entries:
        release = entry.rule_pack_release
        pack = entry.executable_rule_pack
        keys = tuple((item.rule_id, item.rule_version) for item in pack.entries)
        if (
            keys != tuple(sorted(keys))
            or len(keys) != len(set(keys))
            or len({item.rule_id for item in pack.entries}) != len(pack.entries)
            or not hmac.compare_digest(
                rule_pack_release_registry_entry_sha256(entry),
                entry.registry_entry_sha256,
            )
            or not hmac.compare_digest(
                executable_rule_catalog_sha256(pack.entries),
                pack.executable_catalog_sha256,
            )
            or not hmac.compare_digest(
                rule_pack_release_sha256(release), release.release_sha256
            )
            or not hmac.compare_digest(
                executable_rule_pack_sha256(pack), pack.executable_rule_pack_sha256
            )
            or any(
                not hmac.compare_digest(
                    executable_rule_sha256(item), item.executable_rule_sha256
                )
                for item in pack.entries
            )
        ):
            return False
    return True


def _has_active_overlap(registry: RulePackReleaseRegistryV0) -> bool:
    active = tuple(
        entry
        for entry in registry.entries
        if entry.activation_status is RulePackReleaseActivationStatus.ACTIVE
    )
    return any(
        left.measure_id == right.measure_id
        and left.measure_version == right.measure_version
        and left.active_from <= right.active_to
        and right.active_from <= left.active_to
        for index, left in enumerate(active)
        for right in active[index + 1 :]
    )


def _blocked(
    code: RulePackReleaseResolutionBlockingReasonCode,
) -> RulePackReleaseResolutionOutcome:
    finding = RulePackReleaseResolutionBlockingFinding(
        reason_code=code,
        message=BLOCKING_MESSAGES[code],
    )
    return RulePackReleaseResolutionOutcome(
        status=RulePackReleaseResolutionStatus.BLOCKED,
        executable_rule_pack=None,
        resolution_record=None,
        not_found_record=None,
        blocking_findings=(finding,),
    )


def _not_found(
    registry: RulePackReleaseRegistryV0,
    request: RulePackReleaseResolutionRequestV0,
) -> RulePackReleaseResolutionOutcome:
    try:
        code = RulePackReleaseNotFoundReasonCode.NO_APPLICABLE_ACTIVE_RELEASE
        values = {
            "schema_version": "afos.rule-pack-release-not-found-record/v0",
            "registry_id": registry.registry_id,
            "registry_sha256": registry.registry_sha256,
            "measure_id": request.measure_id,
            "measure_version": request.measure_version,
            "evaluation_id": request.evaluation_context.evaluation_id,
            "as_of": request.evaluation_context.as_of,
            "reason_code": code,
            "message": NOT_FOUND_MESSAGES[code],
        }
        record = RulePackReleaseNotFoundRecordV0(
            **values,
            not_found_sha256=rule_pack_release_not_found_record_sha256(**values),
        )
        record = RulePackReleaseNotFoundRecordV0.model_validate_json(
            RulePackReleaseNotFoundRecordV0.model_dump_json(record)
        )
        return RulePackReleaseResolutionOutcome(
            status=RulePackReleaseResolutionStatus.NOT_FOUND,
            executable_rule_pack=None,
            resolution_record=None,
            not_found_record=record,
            blocking_findings=(),
        )
    except Exception:
        return _blocked(
            RulePackReleaseResolutionBlockingReasonCode.RESOLUTION_BUILD_FAILED
        )
