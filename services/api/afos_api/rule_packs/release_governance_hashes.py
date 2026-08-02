from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from afos_api.rule_packs.canonical import canonicalize_semantic_projection
from afos_api.rule_packs.release_hashes import executable_rule_entry_projection

if TYPE_CHECKING:
    from afos_api.rule_packs.release_governance_models import (
        ExecutableRulePackV1,
        RulePackReleaseV1,
    )


def _digest(kind: str, schema: str, payload: object) -> str:
    envelope = {
        "hash_contract": "afos.sha256/v0",
        "artifact_type": kind,
        "schema_version": schema,
        "payload": payload,
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def transition_v1_projection(item) -> dict[str, object]:
    return {
        name: getattr(item, name)
        for name in (
            "rule_id",
            "rule_version",
            "from_lifecycle",
            "to_lifecycle",
            "from_binding",
            "to_binding",
            "event_code",
            "release_id",
            "transitioned_at",
            "transitioned_by",
            "decision_record_id",
            "approval_record_sha256",
            "governance_profile",
            "assurance_level",
        )
    }


def rule_pack_release_v1_projection(**v: object) -> dict[str, object]:
    fields = (
        "schema_version",
        "release_contract_version",
        "release_id",
        "released_at",
        "released_by",
        "decision_record_id",
        "candidate_id",
        "candidate_sha256",
        "draft_pack_semantic_sha256",
        "test_run_id",
        "test_report_sha256",
        "policy_id",
        "policy_version",
        "policy_sha256",
        "policy_evaluation_id",
        "policy_evaluation_sha256",
        "approval_record_id",
        "approval_record_sha256",
        "governance_profile",
        "assurance_level",
        "approval_status",
        "pack_id",
        "pack_version",
        "measure_id",
        "measure_version",
        "executable_catalog_sha256",
    )
    return {
        **{name: v[name] for name in fields},
        "transitions": tuple(transition_v1_projection(item) for item in v["transitions"]),
    }


def rule_pack_release_v1_record_sha256(**v: object) -> str:
    return _digest(
        "rule-pack-release", str(v["schema_version"]), rule_pack_release_v1_projection(**v)
    )


def rule_pack_release_v1_sha256(value: RulePackReleaseV1) -> str:
    values = {
        name: getattr(value, name) for name in type(value).model_fields if name != "release_sha256"
    }
    return rule_pack_release_v1_record_sha256(**values)


def executable_rule_pack_v1_projection(**v: object) -> dict[str, object]:
    fields = (
        "schema_version",
        "release_contract_version",
        "release_id",
        "release_sha256",
        "governance_profile",
        "assurance_level",
        "approval_status",
        "draft_pack_semantic_sha256",
        "pack_id",
        "pack_version",
        "measure_id",
        "measure_version",
        "executable_catalog_sha256",
    )
    return {
        **{name: v[name] for name in fields},
        "entries": tuple(executable_rule_entry_projection(item) for item in v["entries"]),
    }


def executable_rule_pack_v1_record_sha256(**v: object) -> str:
    return _digest(
        "executable-rule-pack", str(v["schema_version"]), executable_rule_pack_v1_projection(**v)
    )


def executable_rule_pack_v1_sha256(value: ExecutableRulePackV1) -> str:
    values = {
        name: getattr(value, name)
        for name in type(value).model_fields
        if name != "executable_rule_pack_sha256"
    }
    return executable_rule_pack_v1_record_sha256(**values)
