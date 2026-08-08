from __future__ import annotations

from datetime import date

from rule_pack_builders import executable_rule_pack, runtime_fact_set

from afos_api.rule_packs.case_intake_hashes import (
    case_snapshot_record_sha256,
    document_catalog_sha256,
)
from afos_api.rule_packs.case_intake_models import (
    CASE_INTAKE_CONTRACT_VERSION,
    CaseFactRole,
    CaseFactValueType,
    ExpectedCaseFact,
    PreEligibilityCaseSnapshot,
)
from afos_api.rule_packs.runtime_evaluation_hashes import fact_set_sha256
from afos_api.rules.models import EvaluationContext, FactSet, PredicateApplicability, Rule


def evaluation_inputs(*, rule_count: int = 1, value: str | None = "IT-21"):
    pack = executable_rule_pack(rule_count=rule_count)
    facts = FactSet(facts=()) if value is None else runtime_fact_set(value=value)
    catalog: list[ExpectedCaseFact] = []
    for entry in pack.entries:
        rule = entry.rule
        roles = {rule.fact_path: {CaseFactRole.REQUIREMENT}}
        if isinstance(rule.applicability, PredicateApplicability):
            roles.setdefault(rule.applicability.fact_path, set()).add(CaseFactRole.APPLICABILITY)
        for path, fact_roles in roles.items():
            catalog.append(
                ExpectedCaseFact(
                    rule_id=entry.rule_id,
                    rule_version=entry.rule_version,
                    fact_path=path,
                    value_type=CaseFactValueType.STRING,
                    fact_roles=tuple(sorted(fact_roles, key=lambda role: role.value)),
                )
            )
    expected = tuple(
        sorted(catalog, key=lambda item: (item.rule_id, item.rule_version, item.fact_path))
    )
    present = tuple(fact.path for fact in facts.facts)
    expected_paths = tuple(sorted({item.fact_path for item in expected}))
    missing = tuple(path for path in expected_paths if path not in set(present))
    context = EvaluationContext(evaluation_id="case-evaluation-001", as_of=date(2026, 7, 31))
    values = {
        "schema_version": "afos.pre-eligibility-case-snapshot/v0",
        "contract_version": CASE_INTAKE_CONTRACT_VERSION,
        "case_id": "case-evaluation-001",
        "applicant_id": "applicant-001",
        "project_id": "project-001",
        "measure_id": pack.measure_id,
        "measure_version": pack.measure_version,
        "pack_id": pack.pack_id,
        "pack_version": pack.pack_version,
        "pack_semantic_sha256": pack.draft_pack_semantic_sha256,
        "pack_effective_from": pack.entries[0].rule.effective_from,
        "pack_effective_to": pack.entries[0].rule.effective_to,
        "as_of": context.as_of,
        "prepared_at": "2026-07-31T10:00:00Z",
        "prepared_by": "preparer-001",
        "document_catalog": (),
        "facts": facts,
        "evaluation_context": context,
        "expected_fact_catalog": expected,
        "present_fact_paths": present,
        "missing_fact_paths": missing,
        "document_catalog_sha256": document_catalog_sha256(()),
        "fact_set_sha256": fact_set_sha256(facts),
    }
    snapshot = PreEligibilityCaseSnapshot(
        **values, case_snapshot_sha256=case_snapshot_record_sha256(**values)
    )
    return snapshot, pack


def snapshot_values(snapshot: PreEligibilityCaseSnapshot) -> dict[str, object]:
    return {
        name: getattr(snapshot, name)
        for name in PreEligibilityCaseSnapshot.model_fields
        if name != "case_snapshot_sha256"
    }


def rebound_snapshot(snapshot: PreEligibilityCaseSnapshot, **changes):
    values = {**snapshot_values(snapshot), **changes}
    return PreEligibilityCaseSnapshot(
        **values, case_snapshot_sha256=case_snapshot_record_sha256(**values)
    )


def rebound_first_rule(pack, **rule_changes):
    from afos_api.rule_packs.release_hashes import (
        executable_rule_catalog_sha256,
        executable_rule_pack_record_sha256,
        executable_rule_record_sha256,
    )
    from afos_api.rule_packs.release_models import ExecutableRuleEntry, ExecutableRulePack

    original = pack.entries[0]
    rule = Rule.model_validate({**original.rule.model_dump(), **rule_changes})
    entry_values = {
        name: getattr(original, name)
        for name in ExecutableRuleEntry.model_fields
        if name not in {"rule", "rule_id", "rule_version", "executable_rule_sha256"}
    }
    entry_values.update(rule=rule, rule_id=rule.id, rule_version=rule.rule_version)
    changed_entry = ExecutableRuleEntry(
        **entry_values,
        executable_rule_sha256=executable_rule_record_sha256(**entry_values),
    )
    entries = (changed_entry, *pack.entries[1:])
    pack_values = {
        name: getattr(pack, name)
        for name in ExecutableRulePack.model_fields
        if name
        not in {
            "entries",
            "executable_catalog_sha256",
            "executable_rule_pack_sha256",
        }
    }
    pack_values.update(
        entries=entries,
        executable_catalog_sha256=executable_rule_catalog_sha256(entries),
    )
    return ExecutableRulePack(
        **pack_values,
        executable_rule_pack_sha256=executable_rule_pack_record_sha256(**pack_values),
    )
