from __future__ import annotations

from pre_eligibility_evaluation_builders import evaluation_inputs
from release_registry_builders import registry, registry_entry, release_artifacts

from afos_api.application.pre_eligibility_models import PreEligibilityApiRequest
from afos_api.rule_packs.case_intake_hashes import case_snapshot_record_sha256
from afos_api.rule_packs.release_hashes import (
    executable_rule_catalog_sha256,
    executable_rule_pack_record_sha256,
    executable_rule_record_sha256,
    rule_pack_release_record_sha256,
)
from afos_api.rule_packs.release_models import (
    ExecutableRuleEntry,
    ExecutableRulePack,
    RulePackRelease,
)
from afos_api.rule_packs.release_registry_models import RulePackReleaseRegistryV0
from afos_api.rule_packs.runtime_evaluation_hashes import fact_set_sha256
from afos_api.rules.models import FactSet, Rule


def api_inputs(*, value: str | None = "IT-21"):
    return evaluation_inputs(value=value)


def api_envelope(*, value: str | None = "IT-21") -> PreEligibilityApiRequest:
    snapshot, _pack = api_inputs(value=value)
    return PreEligibilityApiRequest(snapshot=snapshot)


def api_registry(*, rule_count: int = 1) -> RulePackReleaseRegistryV0:
    release, pack = release_artifacts(rule_count=rule_count)
    return registry((registry_entry(pack=pack, release=release),))


def api_json(*, value: str | None = "IT-21") -> str:
    return api_envelope(value=value).model_dump_json()


def maximal_api_envelope() -> tuple[PreEligibilityApiRequest, RulePackReleaseRegistryV0]:
    snapshot, pack = evaluation_inputs(rule_count=100)
    entries = []
    paths = []
    for index, original_entry in enumerate(pack.entries):
        path = f"operating_unit.region_code_{index:03}"
        paths.append(path)
        rule = Rule.model_validate(
            {**original_entry.rule.model_dump(), "fact_path": path}
        )
        entry_values = {
            name: getattr(original_entry, name)
            for name in ExecutableRuleEntry.model_fields
            if name not in {"rule", "rule_id", "rule_version", "executable_rule_sha256"}
        }
        entry_values.update(rule=rule, rule_id=rule.id, rule_version=rule.rule_version)
        entries.append(
            ExecutableRuleEntry(
                **entry_values,
                executable_rule_sha256=executable_rule_record_sha256(**entry_values),
            )
        )
    catalog = tuple(entries)
    pack_values = {
        name: getattr(pack, name)
        for name in ExecutableRulePack.model_fields
        if name not in {"entries", "executable_catalog_sha256", "executable_rule_pack_sha256"}
    }
    pack_values.update(
        entries=catalog,
        executable_catalog_sha256=executable_rule_catalog_sha256(catalog),
    )
    maximal_pack = ExecutableRulePack(
        **pack_values,
        executable_rule_pack_sha256=executable_rule_pack_record_sha256(**pack_values),
    )

    original_fact = snapshot.facts.facts[0]
    original_observation = original_fact.observations[0]
    facts = FactSet(
        facts=tuple(
            original_fact.model_copy(
                update={
                    "path": path,
                    "observations": tuple(
                        original_observation.model_copy(
                            update={
                                "evidence": original_observation.evidence.model_copy(
                                    update={"evidence_id": f"evidence-{index * 10 + offset:04}"}
                                )
                            }
                        )
                        for offset in range(10)
                    ),
                }
            )
            for index, path in enumerate(paths)
        )
    )
    expected = tuple(
        item.model_copy(update={"fact_path": path})
        for item, path in zip(snapshot.expected_fact_catalog, paths, strict=True)
    )
    values = {
        name: getattr(snapshot, name)
        for name in type(snapshot).model_fields
        if name
        not in {
            "facts",
            "expected_fact_catalog",
            "present_fact_paths",
            "missing_fact_paths",
            "fact_set_sha256",
            "case_snapshot_sha256",
        }
    }
    values.update(
        facts=facts,
        expected_fact_catalog=expected,
        present_fact_paths=tuple(paths),
        missing_fact_paths=(),
        fact_set_sha256=fact_set_sha256(facts),
    )
    maximal_snapshot = type(snapshot)(
        **values,
        case_snapshot_sha256=case_snapshot_record_sha256(**values),
    )
    base_release, _base_pack = release_artifacts(rule_count=100)
    release_values = {
        name: getattr(base_release, name)
        for name in RulePackRelease.model_fields
        if name not in {"executable_catalog_sha256", "release_sha256"}
    }
    release_values["executable_catalog_sha256"] = maximal_pack.executable_catalog_sha256
    rebuilt_release = RulePackRelease(
        **release_values,
        release_sha256=rule_pack_release_record_sha256(**release_values),
    )
    rebound_values = {
        name: getattr(maximal_pack, name)
        for name in ExecutableRulePack.model_fields
        if name not in {"release_sha256", "executable_rule_pack_sha256"}
    }
    rebound_values["release_sha256"] = rebuilt_release.release_sha256
    rebound_pack = ExecutableRulePack(
        **rebound_values,
        executable_rule_pack_sha256=executable_rule_pack_record_sha256(**rebound_values),
    )
    return (
        PreEligibilityApiRequest(snapshot=maximal_snapshot),
        registry((registry_entry(pack=rebound_pack, release=rebuilt_release),)),
    )
