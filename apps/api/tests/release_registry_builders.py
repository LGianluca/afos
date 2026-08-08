from __future__ import annotations

from datetime import date

from pre_eligibility_evaluation_builders import evaluation_inputs

from afos_api.rule_packs.release_hashes import (
    executable_rule_pack_record_sha256,
    rule_pack_release_record_sha256,
)
from afos_api.rule_packs.release_models import (
    ExecutableRulePack,
    RuleLifecycleTransition,
    RulePackRelease,
)
from afos_api.rule_packs.release_registry_hashes import (
    rule_pack_release_registry_entry_record_sha256,
    rule_pack_release_registry_record_sha256,
)
from afos_api.rule_packs.release_registry_models import (
    RulePackReleaseActivationStatus,
    RulePackReleaseRegistryEntryV0,
    RulePackReleaseRegistryV0,
    RulePackReleaseResolutionRequestV0,
    registry_entry_sort_key,
)
from afos_api.rules.models import EvaluationContext


def release_artifacts(
    *,
    rule_count: int = 1,
    release_id: str = "release-runtime-001",
    released_at: str = "2026-07-31T15:00:00Z",
    **updates: object,
) -> tuple[RulePackRelease, ExecutableRulePack]:
    original = evaluation_inputs(rule_count=rule_count)[1]
    pack_identity = {
        name: getattr(original, name)
        for name in ExecutableRulePack.model_fields
        if name
        not in {
            "release_sha256",
            "executable_rule_pack_sha256",
            "measure_id",
            "measure_version",
            "pack_id",
            "pack_version",
        }
    }
    identity = {
        "measure_id": updates.get("measure_id", original.measure_id),
        "measure_version": updates.get("measure_version", original.measure_version),
        "pack_id": updates.get("pack_id", original.pack_id),
        "pack_version": updates.get("pack_version", original.pack_version),
    }
    transitions = tuple(
        RuleLifecycleTransition(
            rule_id=entry.rule_id,
            rule_version=entry.rule_version,
            release_id=release_id,
            transitioned_at=released_at,
            transitioned_by="release-manager-id",
            decision_record_id="release-decision-001",
            approval_record_sha256="9" * 64,
        )
        for entry in original.entries
    )
    release_values = {
        "schema_version": "afos.rule-pack-release/v0",
        "release_contract_version": original.release_contract_version,
        "release_id": release_id,
        "released_at": released_at,
        "released_by": "release-manager-id",
        "decision_record_id": "release-decision-001",
        "candidate_id": "candidate-registry-001",
        "candidate_sha256": "1" * 64,
        "draft_pack_semantic_sha256": original.draft_pack_semantic_sha256,
        "test_run_id": "test-run-registry-001",
        "test_report_sha256": "2" * 64,
        "policy_id": "policy-registry-001",
        "policy_version": "1.0.0",
        "policy_sha256": "3" * 64,
        "policy_evaluation_id": "policy-evaluation-registry-001",
        "policy_evaluation_sha256": "4" * 64,
        "approval_record_id": "approval-registry-001",
        "approval_record_sha256": "9" * 64,
        **identity,
        "executable_catalog_sha256": original.executable_catalog_sha256,
        "transitions": transitions,
    }
    release = RulePackRelease(
        **release_values,
        release_sha256=rule_pack_release_record_sha256(**release_values),
    )
    pack_values = {
        **pack_identity,
        **identity,
        "release_id": release_id,
        "release_sha256": release.release_sha256,
    }
    pack = ExecutableRulePack(
        **pack_values,
        executable_rule_pack_sha256=executable_rule_pack_record_sha256(**pack_values),
    )
    return release, pack


def executable_pack(**updates: object) -> ExecutableRulePack:
    return release_artifacts(**updates)[1]


def registry_entry(
    *,
    registry_entry_id: str = "registry-entry-001",
    active_from: date = date(2026, 7, 31),
    active_to: date = date(2026, 12, 31),
    activation_status: RulePackReleaseActivationStatus = (
        RulePackReleaseActivationStatus.ACTIVE
    ),
    pack: ExecutableRulePack | None = None,
    release: RulePackRelease | None = None,
) -> RulePackReleaseRegistryEntryV0:
    if pack is None and release is None:
        selected_release, selected = release_artifacts()
    elif pack is not None and release is not None:
        selected = pack
        selected_release = release
    else:
        raise ValueError("pack and release must be supplied together")
    values = {
        "schema_version": "afos.rule-pack-release-registry-entry/v0",
        "registry_entry_id": registry_entry_id,
        "measure_id": selected.measure_id,
        "measure_version": selected.measure_version,
        "pack_id": selected.pack_id,
        "pack_version": selected.pack_version,
        "release_id": selected.release_id,
        "draft_pack_semantic_sha256": selected.draft_pack_semantic_sha256,
        "release_sha256": selected.release_sha256,
        "executable_rule_pack_sha256": selected.executable_rule_pack_sha256,
        "activation_status": activation_status,
        "active_from": active_from,
        "active_to": active_to,
        "rule_pack_release": selected_release,
        "executable_rule_pack": selected,
    }
    return RulePackReleaseRegistryEntryV0(
        **values,
        registry_entry_sha256=(
            rule_pack_release_registry_entry_record_sha256(**values)
        ),
    )


def registry(
    entries: tuple[RulePackReleaseRegistryEntryV0, ...] | None = None,
    *,
    registry_id: str = "rule-pack-registry-gate0",
) -> RulePackReleaseRegistryV0:
    ordered = tuple(
        sorted(entries or (registry_entry(),), key=registry_entry_sort_key)
    )
    values = {
        "schema_version": "afos.rule-pack-release-registry/v0",
        "registry_id": registry_id,
        "entries": ordered,
    }
    return RulePackReleaseRegistryV0(
        **values,
        registry_sha256=rule_pack_release_registry_record_sha256(**values),
    )


def resolution_request(
    *,
    measure_id: str | None = None,
    measure_version: str | None = None,
    as_of: date = date(2026, 7, 31),
    evaluation_id: str = "release-resolution-001",
) -> RulePackReleaseResolutionRequestV0:
    pack = executable_pack()
    return RulePackReleaseResolutionRequestV0(
        measure_id=measure_id or pack.measure_id,
        measure_version=measure_version or pack.measure_version,
        evaluation_context=EvaluationContext(
            evaluation_id=evaluation_id, as_of=as_of
        ),
    )
