from __future__ import annotations

from rule_pack_builders import (
    completed_approval_record,
    completed_policy_evaluation,
    completed_publication_release,
    completed_test_report,
    prepared_candidate,
    valid_publication_policy,
)

from afos_api.rule_packs.release_hashes import (
    executable_rule_catalog_sha256,
    executable_rule_pack_record_sha256,
    executable_rule_sha256,
    rule_pack_release_record_sha256,
    rule_pack_release_sha256,
)
from afos_api.rule_packs.release_models import ExecutableRuleEntry
from afos_api.rules.models import Rule


def _artifacts(tmp_path):
    candidate = prepared_candidate(tmp_path / "pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    evaluation = completed_policy_evaluation(candidate, report, policy)
    approval = completed_approval_record(candidate, report, policy, evaluation)
    outcome = completed_publication_release(
        candidate, report, policy, evaluation, approval
    )
    assert outcome.rule_pack_release is not None
    assert outcome.executable_rule_pack is not None
    return outcome.rule_pack_release, outcome.executable_rule_pack


def _release_values(release):
    return {
        "schema_version": release.schema_version,
        "release_contract_version": release.release_contract_version,
        "release_id": release.release_id,
        "released_at": release.released_at,
        "released_by": release.released_by,
        "decision_record_id": release.decision_record_id,
        "candidate_id": release.candidate_id,
        "candidate_sha256": release.candidate_sha256,
        "test_run_id": release.test_run_id,
        "test_report_sha256": release.test_report_sha256,
        "policy_id": release.policy_id,
        "policy_version": release.policy_version,
        "policy_sha256": release.policy_sha256,
        "policy_evaluation_id": release.policy_evaluation_id,
        "policy_evaluation_sha256": release.policy_evaluation_sha256,
        "approval_record_id": release.approval_record_id,
        "approval_record_sha256": release.approval_record_sha256,
        "pack_id": release.pack_id,
        "pack_version": release.pack_version,
        "measure_id": release.measure_id,
        "measure_version": release.measure_version,
        "executable_catalog_sha256": release.executable_catalog_sha256,
        "transitions": release.transitions,
    }


def _pack_values(pack):
    return {
        "schema_version": pack.schema_version,
        "release_contract_version": pack.release_contract_version,
        "release_id": pack.release_id,
        "release_sha256": pack.release_sha256,
        "pack_id": pack.pack_id,
        "pack_version": pack.pack_version,
        "measure_id": pack.measure_id,
        "measure_version": pack.measure_version,
        "executable_catalog_sha256": pack.executable_catalog_sha256,
        "entries": pack.entries,
    }


def test_all_four_hash_contracts_have_stable_golden_values(tmp_path):
    release, pack = _artifacts(tmp_path)
    entry = pack.entries[0]
    assert entry.executable_rule_sha256 == (
        "03457c18e3b82beae22c7bf77f75332f72bced71b77dc8c208cf4c3580506708"
    )
    assert pack.executable_catalog_sha256 == (
        "d844f8faeb8ed46e100369429d5d6481185f0659e08c0b4b436573d7d5002703"
    )
    assert release.release_sha256 == (
        "90fcfec3889136ce5317e58a178f049426b8fdf989709960f37f2ee1652c1551"
    )
    assert pack.executable_rule_pack_sha256 == (
        "d23779c31b38c46c045e34f5850f452f4af64b8fa9d149e4579a8473b17ba314"
    )


def test_public_models_recalculate_every_digest(tmp_path):
    release, pack = _artifacts(tmp_path)
    entry = pack.entries[0]
    assert executable_rule_sha256(entry) == entry.executable_rule_sha256
    assert executable_rule_catalog_sha256(pack.entries) == pack.executable_catalog_sha256
    assert rule_pack_release_sha256(release) == release.release_sha256
    assert (
        executable_rule_pack_record_sha256(
            **_pack_values(pack)
        )
        == pack.executable_rule_pack_sha256
    )


def test_each_upstream_digest_changes_release_hash(tmp_path):
    release, _ = _artifacts(tmp_path)
    base = _release_values(release)
    digest_fields = (
        "candidate_sha256",
        "test_report_sha256",
        "policy_sha256",
        "policy_evaluation_sha256",
        "approval_record_sha256",
        "executable_catalog_sha256",
    )
    for field in digest_fields:
        changed = {**base, field: ("0" if base[field][0] != "0" else "1") + base[field][1:]}
        assert rule_pack_release_record_sha256(**changed) != release.release_sha256


def test_release_hash_changes_executable_pack_hash(tmp_path):
    _, pack = _artifacts(tmp_path)
    values = _pack_values(pack)
    values["release_sha256"] = (
        "0" if pack.release_sha256[0] != "0" else "1"
    ) + pack.release_sha256[1:]
    assert (
        executable_rule_pack_record_sha256(**values)
        != pack.executable_rule_pack_sha256
    )


def test_rule_change_cascades_through_rule_catalog_release_and_pack_hashes(tmp_path):
    release, pack = _artifacts(tmp_path)
    original = pack.entries[0]
    changed_rule = Rule.model_validate_json(
        original.rule.model_copy(update={"title": "Changed title"}).model_dump_json()
    )
    entry_values = {
        **original.model_dump(exclude={"executable_rule_sha256"}),
        "rule": changed_rule,
    }
    from afos_api.rule_packs.release_hashes import executable_rule_record_sha256

    changed_entry = ExecutableRuleEntry(
        **entry_values,
        executable_rule_sha256=executable_rule_record_sha256(**entry_values),
    )
    changed_entries = (changed_entry,)
    changed_catalog = executable_rule_catalog_sha256(changed_entries)
    release_values = {
        **_release_values(release),
        "executable_catalog_sha256": changed_catalog,
    }
    changed_release = rule_pack_release_record_sha256(**release_values)
    pack_values = {
        **_pack_values(pack),
        "release_sha256": changed_release,
        "executable_catalog_sha256": changed_catalog,
        "entries": changed_entries,
    }
    changed_pack = executable_rule_pack_record_sha256(**pack_values)
    assert changed_entry.executable_rule_sha256 != original.executable_rule_sha256
    assert changed_catalog != pack.executable_catalog_sha256
    assert changed_release != release.release_sha256
    assert changed_pack != pack.executable_rule_pack_sha256
