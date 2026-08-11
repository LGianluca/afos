from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from app.models.rules import (
    AlwaysApplicability,
    DateValue,
    DecimalValue,
    ExpectedValue,
    PredicateApplicability,
    Rule,
    TypedValue,
)
from app.rule_packs.canonical import (
    canonicalize_semantic_projection,
    evidence_policy_projection,
)

if TYPE_CHECKING:
    from app.models.release import (
        ExecutableRuleEntry,
        ExecutableRulePack,
        RuleLifecycleTransition,
        RulePackRelease,
    )

HASH_CONTRACT = "afos.sha256/v0"


def _typed_value_projection(value: TypedValue) -> dict[str, object]:
    projected: object = value.value
    if isinstance(value, DecimalValue):
        projected = format(value.value, "f")
    elif isinstance(value, DateValue):
        projected = value.value.isoformat()
    return {"type": value.type, "value": projected}


def _expected_projection(value: ExpectedValue) -> object:
    if value is None:
        return None
    if isinstance(value, tuple):
        return tuple(_typed_value_projection(item) for item in value)
    return _typed_value_projection(value)


def rule_projection(rule: Rule) -> dict[str, object]:
    applicability: dict[str, object]
    if isinstance(rule.applicability, AlwaysApplicability):
        applicability = {"mode": rule.applicability.mode}
    else:
        assert isinstance(rule.applicability, PredicateApplicability)
        applicability = {
            "mode": rule.applicability.mode,
            "fact_path": rule.applicability.fact_path,
            "operator": rule.applicability.operator,
            "expected": _expected_projection(rule.applicability.expected),
        }
    projection: dict[str, object] = {
        "id": rule.id,
        "rule_version": rule.rule_version,
        "lifecycle_status": rule.lifecycle_status,
        "binding_level": rule.binding_level,
        "title": rule.title,
        "fact_path": rule.fact_path,
        "operator": rule.operator,
        "expected": _expected_projection(rule.expected),
        "severity": rule.severity,
        "applicability": applicability,
        "messages": {
            "pass_message": rule.messages.pass_message,
            "fail": rule.messages.fail,
            "unknown": rule.messages.unknown,
            "not_applicable": rule.messages.not_applicable,
            "conflict": rule.messages.conflict,
        },
        "normative_references": tuple(
            {
                "source_id": item.source_id,
                "source_version": item.source_version,
                "locator": item.locator,
            }
            for item in rule.normative_references
        ),
        "effective_from": rule.effective_from.isoformat(),
        "effective_to": (rule.effective_to.isoformat() if rule.effective_to is not None else None),
    }
    if rule.requirement_evidence_policy is not None:
        projection["requirement_evidence_policy"] = evidence_policy_projection(
            rule.requirement_evidence_policy
        )
    if rule.applicability_evidence_policy is not None:
        projection["applicability_evidence_policy"] = evidence_policy_projection(
            rule.applicability_evidence_policy
        )
    return projection


def executable_rule_record_projection(**values: object) -> dict[str, object]:
    projection: dict[str, object] = {
        "rule": rule_projection(values["rule"]),  # type: ignore[arg-type]
        "rule_id": values["rule_id"],
        "rule_version": values["rule_version"],
        "source_sha256": values["source_sha256"],
        "draft_rule_semantic_sha256": values["draft_rule_semantic_sha256"],
        "interpretation_id": values["interpretation_id"],
        "interpretation_version": values["interpretation_version"],
    }
    return projection


def executable_rule_projection(entry: ExecutableRuleEntry) -> dict[str, object]:
    return executable_rule_record_projection(
        rule=entry.rule,
        rule_id=entry.rule_id,
        rule_version=entry.rule_version,
        source_sha256=entry.source_sha256,
        draft_rule_semantic_sha256=entry.draft_rule_semantic_sha256,
        interpretation_id=entry.interpretation_id,
        interpretation_version=entry.interpretation_version,
    )


def _digest(*, artifact_type: str, schema_version: str, payload: object) -> str:
    envelope = {
        "hash_contract": HASH_CONTRACT,
        "artifact_type": artifact_type,
        "schema_version": schema_version,
        "payload": payload,
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def executable_rule_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="executable-rule",
        schema_version="afos.executable-rule-entry/v0",
        payload=executable_rule_record_projection(**values),
    )


def executable_rule_sha256(entry: ExecutableRuleEntry) -> str:
    return _digest(
        artifact_type="executable-rule",
        schema_version="afos.executable-rule-entry/v0",
        payload=executable_rule_projection(entry),
    )


def executable_rule_entry_projection(entry: ExecutableRuleEntry) -> dict[str, object]:
    return {
        **executable_rule_projection(entry),
        "executable_rule_sha256": entry.executable_rule_sha256,
    }


def executable_rule_catalog_sha256(entries: tuple[ExecutableRuleEntry, ...]) -> str:
    return _digest(
        artifact_type="executable-rule-catalog",
        schema_version="afos.executable-rule-catalog/v0",
        payload={"entries": tuple(executable_rule_entry_projection(item) for item in entries)},
    )


def transition_projection(item: RuleLifecycleTransition) -> dict[str, object]:
    return {
        "rule_id": item.rule_id,
        "rule_version": item.rule_version,
        "from_lifecycle": item.from_lifecycle,
        "to_lifecycle": item.to_lifecycle,
        "from_binding": item.from_binding,
        "to_binding": item.to_binding,
        "event_code": item.event_code,
        "release_id": item.release_id,
        "transitioned_at": item.transitioned_at,
        "transitioned_by": item.transitioned_by,
        "decision_record_id": item.decision_record_id,
        "approval_record_sha256": item.approval_record_sha256,
    }


def rule_pack_release_record_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "release_contract_version": values["release_contract_version"],
        "release_id": values["release_id"],
        "released_at": values["released_at"],
        "released_by": values["released_by"],
        "decision_record_id": values["decision_record_id"],
        "candidate_id": values["candidate_id"],
        "candidate_sha256": values["candidate_sha256"],
        "draft_pack_semantic_sha256": values["draft_pack_semantic_sha256"],
        "test_run_id": values["test_run_id"],
        "test_report_sha256": values["test_report_sha256"],
        "policy_id": values["policy_id"],
        "policy_version": values["policy_version"],
        "policy_sha256": values["policy_sha256"],
        "policy_evaluation_id": values["policy_evaluation_id"],
        "policy_evaluation_sha256": values["policy_evaluation_sha256"],
        "approval_record_id": values["approval_record_id"],
        "approval_record_sha256": values["approval_record_sha256"],
        "pack_id": values["pack_id"],
        "pack_version": values["pack_version"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "executable_catalog_sha256": values["executable_catalog_sha256"],
        "transitions": tuple(
            transition_projection(item)
            for item in values["transitions"]  # type: ignore[union-attr]
        ),
    }


def rule_pack_release_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="rule-pack-release",
        schema_version="afos.rule-pack-release/v0",
        payload=rule_pack_release_record_projection(**values),
    )


def rule_pack_release_sha256(release: RulePackRelease) -> str:
    return rule_pack_release_record_sha256(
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
    )


def executable_rule_pack_record_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "release_contract_version": values["release_contract_version"],
        "release_id": values["release_id"],
        "release_sha256": values["release_sha256"],
        "draft_pack_semantic_sha256": values["draft_pack_semantic_sha256"],
        "pack_id": values["pack_id"],
        "pack_version": values["pack_version"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "executable_catalog_sha256": values["executable_catalog_sha256"],
        "entries": tuple(
            executable_rule_entry_projection(item)
            for item in values["entries"]  # type: ignore[union-attr]
        ),
    }


def executable_rule_pack_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type="executable-rule-pack",
        schema_version="afos.executable-rule-pack/v0",
        payload=executable_rule_pack_record_projection(**values),
    )


def executable_rule_pack_sha256(pack: ExecutableRulePack) -> str:
    return executable_rule_pack_record_sha256(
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
    )
