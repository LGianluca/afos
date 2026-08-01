from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from afos_api.rule_packs.canonical import canonicalize_semantic_projection
from afos_api.rule_packs.release_hashes import (
    executable_rule_pack_record_projection,
    rule_pack_release_record_projection,
)

if TYPE_CHECKING:
    from afos_api.rule_packs.release_models import ExecutableRulePack, RulePackRelease
    from afos_api.rule_packs.release_registry_models import (
        RulePackReleaseNotFoundRecordV0,
        RulePackReleaseRegistryEntryV0,
        RulePackReleaseRegistryV0,
        RulePackReleaseResolutionRecordV0,
    )

HASH_CONTRACT = "afos.sha256/v0"


def _digest(*, artifact_type: str, schema_version: str, payload: object) -> str:
    envelope = {
        "hash_contract": HASH_CONTRACT,
        "artifact_type": artifact_type,
        "schema_version": schema_version,
        "payload": payload,
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def _pack_projection(pack: ExecutableRulePack) -> dict[str, object]:
    return {
        **executable_rule_pack_record_projection(
            schema_version=pack.schema_version,
            release_contract_version=pack.release_contract_version,
            release_id=pack.release_id,
            release_sha256=pack.release_sha256,
            draft_pack_semantic_sha256=pack.draft_pack_semantic_sha256,
            pack_id=pack.pack_id,
            pack_version=pack.pack_version,
            measure_id=pack.measure_id,
            measure_version=pack.measure_version,
            executable_catalog_sha256=pack.executable_catalog_sha256,
            entries=pack.entries,
        ),
        "executable_rule_pack_sha256": pack.executable_rule_pack_sha256,
    }


def _release_projection(release: RulePackRelease) -> dict[str, object]:
    return {
        **rule_pack_release_record_projection(
            schema_version=release.schema_version,
            release_contract_version=release.release_contract_version,
            release_id=release.release_id,
            released_at=release.released_at,
            released_by=release.released_by,
            decision_record_id=release.decision_record_id,
            candidate_id=release.candidate_id,
            candidate_sha256=release.candidate_sha256,
            draft_pack_semantic_sha256=release.draft_pack_semantic_sha256,
            test_run_id=release.test_run_id,
            test_report_sha256=release.test_report_sha256,
            policy_id=release.policy_id,
            policy_version=release.policy_version,
            policy_sha256=release.policy_sha256,
            policy_evaluation_id=release.policy_evaluation_id,
            policy_evaluation_sha256=release.policy_evaluation_sha256,
            approval_record_id=release.approval_record_id,
            approval_record_sha256=release.approval_record_sha256,
            pack_id=release.pack_id,
            pack_version=release.pack_version,
            measure_id=release.measure_id,
            measure_version=release.measure_version,
            executable_catalog_sha256=release.executable_catalog_sha256,
            transitions=release.transitions,
        ),
        "release_sha256": release.release_sha256,
    }


def rule_pack_release_registry_entry_record_projection(
    **values: object,
) -> dict[str, object]:
    pack = values["executable_rule_pack"]
    return {
        "schema_version": values["schema_version"],
        "registry_entry_id": values["registry_entry_id"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "pack_id": values["pack_id"],
        "pack_version": values["pack_version"],
        "release_id": values["release_id"],
        "draft_pack_semantic_sha256": values["draft_pack_semantic_sha256"],
        "release_sha256": values["release_sha256"],
        "executable_rule_pack_sha256": values["executable_rule_pack_sha256"],
        "activation_status": values["activation_status"],
        "active_from": values["active_from"],
        "active_to": values["active_to"],
        "rule_pack_release": _release_projection(values["rule_pack_release"]),  # type: ignore[arg-type]
        "executable_rule_pack": _pack_projection(pack),  # type: ignore[arg-type]
    }


def rule_pack_release_registry_entry_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="rule-pack-release-registry-entry",
        schema_version="afos.rule-pack-release-registry-entry/v0",
        payload=rule_pack_release_registry_entry_record_projection(**values),
    )


def rule_pack_release_registry_entry_sha256(
    entry: RulePackReleaseRegistryEntryV0,
) -> str:
    return rule_pack_release_registry_entry_record_sha256(
        schema_version=entry.schema_version,
        registry_entry_id=entry.registry_entry_id,
        measure_id=entry.measure_id,
        measure_version=entry.measure_version,
        pack_id=entry.pack_id,
        pack_version=entry.pack_version,
        release_id=entry.release_id,
        draft_pack_semantic_sha256=entry.draft_pack_semantic_sha256,
        release_sha256=entry.release_sha256,
        executable_rule_pack_sha256=entry.executable_rule_pack_sha256,
        activation_status=entry.activation_status,
        active_from=entry.active_from,
        active_to=entry.active_to,
        rule_pack_release=entry.rule_pack_release,
        executable_rule_pack=entry.executable_rule_pack,
    )


def _entry_projection(entry: RulePackReleaseRegistryEntryV0) -> dict[str, object]:
    return {
        **rule_pack_release_registry_entry_record_projection(
            schema_version=entry.schema_version,
            registry_entry_id=entry.registry_entry_id,
            measure_id=entry.measure_id,
            measure_version=entry.measure_version,
            pack_id=entry.pack_id,
            pack_version=entry.pack_version,
            release_id=entry.release_id,
            draft_pack_semantic_sha256=entry.draft_pack_semantic_sha256,
            release_sha256=entry.release_sha256,
            executable_rule_pack_sha256=entry.executable_rule_pack_sha256,
            activation_status=entry.activation_status,
            active_from=entry.active_from,
            active_to=entry.active_to,
            rule_pack_release=entry.rule_pack_release,
            executable_rule_pack=entry.executable_rule_pack,
        ),
        "registry_entry_sha256": entry.registry_entry_sha256,
    }


def rule_pack_release_registry_record_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "registry_id": values["registry_id"],
        "entries": tuple(
            _entry_projection(entry)
            for entry in values["entries"]  # type: ignore[union-attr]
        ),
    }


def rule_pack_release_registry_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="rule-pack-release-registry",
        schema_version="afos.rule-pack-release-registry/v0",
        payload=rule_pack_release_registry_record_projection(**values),
    )


def rule_pack_release_registry_sha256(registry: RulePackReleaseRegistryV0) -> str:
    return rule_pack_release_registry_record_sha256(
        schema_version=registry.schema_version,
        registry_id=registry.registry_id,
        entries=registry.entries,
    )


def rule_pack_release_not_found_record_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "registry_id": values["registry_id"],
        "registry_sha256": values["registry_sha256"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "evaluation_id": values["evaluation_id"],
        "as_of": values["as_of"],
        "reason_code": values["reason_code"],
        "message": values["message"],
    }


def rule_pack_release_not_found_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="rule-pack-release-not-found",
        schema_version="afos.rule-pack-release-not-found-record/v0",
        payload=rule_pack_release_not_found_record_projection(**values),
    )


def rule_pack_release_not_found_sha256(
    record: RulePackReleaseNotFoundRecordV0,
) -> str:
    return rule_pack_release_not_found_record_sha256(
        schema_version=record.schema_version,
        registry_id=record.registry_id,
        registry_sha256=record.registry_sha256,
        measure_id=record.measure_id,
        measure_version=record.measure_version,
        evaluation_id=record.evaluation_id,
        as_of=record.as_of,
        reason_code=record.reason_code,
        message=record.message,
    )


def rule_pack_release_resolution_record_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "registry_id": values["registry_id"],
        "registry_sha256": values["registry_sha256"],
        "registry_entry_id": values["registry_entry_id"],
        "registry_entry_sha256": values["registry_entry_sha256"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "evaluation_id": values["evaluation_id"],
        "as_of": values["as_of"],
        "release_id": values["release_id"],
        "release_sha256": values["release_sha256"],
        "pack_id": values["pack_id"],
        "pack_version": values["pack_version"],
        "draft_pack_semantic_sha256": values["draft_pack_semantic_sha256"],
        "executable_rule_pack_sha256": values["executable_rule_pack_sha256"],
    }


def rule_pack_release_resolution_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="rule-pack-release-resolution",
        schema_version="afos.rule-pack-release-resolution-record/v0",
        payload=rule_pack_release_resolution_record_projection(**values),
    )


def rule_pack_release_resolution_sha256(
    record: RulePackReleaseResolutionRecordV0,
) -> str:
    return rule_pack_release_resolution_record_sha256(
        schema_version=record.schema_version,
        registry_id=record.registry_id,
        registry_sha256=record.registry_sha256,
        registry_entry_id=record.registry_entry_id,
        registry_entry_sha256=record.registry_entry_sha256,
        measure_id=record.measure_id,
        measure_version=record.measure_version,
        evaluation_id=record.evaluation_id,
        as_of=record.as_of,
        release_id=record.release_id,
        release_sha256=record.release_sha256,
        pack_id=record.pack_id,
        pack_version=record.pack_version,
        draft_pack_semantic_sha256=record.draft_pack_semantic_sha256,
        executable_rule_pack_sha256=record.executable_rule_pack_sha256,
    )
