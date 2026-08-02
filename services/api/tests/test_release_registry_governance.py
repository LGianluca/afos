from __future__ import annotations

import json
from datetime import date

import pytest
from rule_pack_builders import (
    completed_governed_approval_record,
    completed_governed_publication_release,
    completed_policy_evaluation,
    completed_test_report,
    prepared_candidate,
    valid_automated_review_evidence,
    valid_human_approval_attestation,
    valid_publication_policy,
)

from afos_api.adapters.release_registry_json_file import (
    RegistryAdapterError,
    RegistryAdapterErrorCode,
    load_governed_release_registry_json_file,
    load_release_registry_json_file,
)
from afos_api.rule_packs.approval_governance_models import (
    AssuranceLevel,
    GovernanceProfile,
    GovernanceRole,
)
from afos_api.rule_packs.release_registry_governance import (
    NotFoundReasonV1,
    ResolutionStatusV1,
    RulePackReleaseRegistryEntryV1,
    RulePackReleaseRegistryV1,
    RulePackReleaseResolutionRequestV1,
    registry_entry_v1_record_sha256,
    registry_v1_record_sha256,
    resolve_executable_rule_pack_v1,
)
from afos_api.rule_packs.release_registry_models import RulePackReleaseActivationStatus
from afos_api.rules.models import EvaluationContext


def artifacts(tmp_path):
    candidate = prepared_candidate(tmp_path / "pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    evaluation = completed_policy_evaluation(candidate, report, policy)
    approval = completed_governed_approval_record(candidate, report, policy, evaluation)
    release, pack = completed_governed_publication_release(
        candidate, report, policy, evaluation, approval
    )
    return approval, release, pack


def registry(
    tmp_path,
    governed_artifacts=None,
    *,
    registry_entry_id="governed-entry-001",
    registry_id="governed-registry-001",
):
    approval, release, pack = governed_artifacts or artifacts(tmp_path)
    values = {
        "schema_version": "afos.rule-pack-release-registry-entry/v1",
        "registry_entry_id": registry_entry_id,
        "measure_id": pack.measure_id,
        "measure_version": pack.measure_version,
        "pack_id": pack.pack_id,
        "pack_version": pack.pack_version,
        "release_id": pack.release_id,
        "release_sha256": pack.release_sha256,
        "draft_pack_semantic_sha256": pack.draft_pack_semantic_sha256,
        "executable_rule_pack_sha256": pack.executable_rule_pack_sha256,
        "approval_record_id": approval.approval_record_id,
        "approval_record_sha256": approval.approval_record_sha256,
        "governance_profile": pack.governance_profile,
        "assurance_level": pack.assurance_level,
        "approval_status": pack.approval_status,
        "activation_status": RulePackReleaseActivationStatus.ACTIVE,
        "active_from": date(2026, 7, 31),
        "active_to": date(2026, 12, 31),
        "approval_record": approval,
        "rule_pack_release": release,
        "executable_rule_pack": pack,
    }
    entry = RulePackReleaseRegistryEntryV1(
        **values, registry_entry_sha256=registry_entry_v1_record_sha256(**values)
    )
    registry_values = {
        "schema_version": "afos.rule-pack-release-registry/v1",
        "registry_id": registry_id,
        "entries": (entry,),
    }
    return RulePackReleaseRegistryV1(
        **registry_values,
        registry_sha256=registry_v1_record_sha256(**registry_values),
    )


def request(pack, assurance):
    return RulePackReleaseResolutionRequestV1(
        measure_id=pack.measure_id,
        measure_version=pack.measure_version,
        minimum_assurance_level=assurance,
        evaluation_context=EvaluationContext(
            evaluation_id="evaluation-001", as_of=date(2026, 8, 1)
        ),
    )


def test_human_confirmed_release_resolves(tmp_path) -> None:
    governed = registry(tmp_path)
    pack = governed.entries[0].executable_rule_pack
    outcome = resolve_executable_rule_pack_v1(
        governed, request(pack, AssuranceLevel.HUMAN_CONFIRMED)
    )
    assert outcome.status is ResolutionStatusV1.RESOLVED
    assert outcome.resolution_record is not None
    assert outcome.resolution_record.assurance_level is AssuranceLevel.HUMAN_CONFIRMED


def test_incompatible_assurance_has_no_fallback(tmp_path) -> None:
    governed = registry(tmp_path)
    pack = governed.entries[0].executable_rule_pack
    outcome = resolve_executable_rule_pack_v1(governed, request(pack, AssuranceLevel.DUAL_REVIEWED))
    assert outcome.status is ResolutionStatusV1.NOT_FOUND
    assert outcome.executable_rule_pack is None
    assert outcome.not_found_record is not None
    assert outcome.not_found_record.reason_code is NotFoundReasonV1.NO_COMPATIBLE_ASSURANCE


def test_v1_registry_rejects_v0_release_artifacts(tmp_path) -> None:
    governed = registry(tmp_path)
    from release_registry_builders import release_artifacts

    legacy_release, legacy_pack = release_artifacts()
    entry = governed.entries[0]
    hostile = entry.model_copy(
        update={
            "rule_pack_release": legacy_release,
            "executable_rule_pack": legacy_pack,
        }
    )
    outcome = resolve_executable_rule_pack_v1(
        governed.model_copy(update={"entries": (hostile,)}),
        request(entry.executable_rule_pack, AssuranceLevel.HUMAN_CONFIRMED),
    )
    assert outcome.status is ResolutionStatusV1.BLOCKED
    assert outcome.executable_rule_pack is None


def test_provisional_resolves_only_when_explicitly_requested(tmp_path) -> None:
    from rule_pack_builders import valid_automated_review_evidence

    from afos_api.rule_packs.approval_governance import evaluate_approval_governance
    from afos_api.rule_packs.approval_governance_models import GovernanceProfile
    from afos_api.rule_packs.release_governance import build_publication_release_v1

    candidate = prepared_candidate(tmp_path / "provisional-pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    evaluation = completed_policy_evaluation(candidate, report, policy)
    evidence = valid_automated_review_evidence(candidate, report, policy, evaluation)
    approval_outcome = evaluate_approval_governance(
        candidate,
        report,
        policy,
        evaluation,
        (),
        (evidence,),
        governance_profile=GovernanceProfile.AUTOMATED_PROVISIONAL,
        assurance_level=AssuranceLevel.PROVISIONAL,
        approval_record_id="provisional-approval-001",
        recorded_at="2026-07-31T14:00:00Z",
        recorded_by="synthetic-recorder",
    )
    assert approval_outcome.approval_record is not None
    release_outcome = build_publication_release_v1(
        candidate,
        report,
        policy,
        evaluation,
        approval_outcome.approval_record,
        release_id="provisional-release-001",
        released_at="2026-07-31T15:00:00Z",
        released_by="synthetic-operator",
        decision_record_id="provisional-release-decision",
    )
    assert release_outcome.rule_pack_release is not None
    assert release_outcome.executable_rule_pack is not None
    registry_root = tmp_path / "provisional-registry"
    registry_root.mkdir()
    governed = registry(
        registry_root,
        (
            approval_outcome.approval_record,
            release_outcome.rule_pack_release,
            release_outcome.executable_rule_pack,
        ),
    )
    pack = governed.entries[0].executable_rule_pack
    explicit = resolve_executable_rule_pack_v1(governed, request(pack, AssuranceLevel.PROVISIONAL))
    operational = resolve_executable_rule_pack_v1(
        governed, request(pack, AssuranceLevel.HUMAN_CONFIRMED)
    )
    assert explicit.status is ResolutionStatusV1.RESOLVED
    assert operational.status is ResolutionStatusV1.NOT_FOUND
    assert operational.executable_rule_pack is None


def test_v1_registry_file_loader_is_explicit_and_has_no_v0_fallback(tmp_path) -> None:
    governed = registry(tmp_path)
    path = tmp_path / "governed.json"
    path.write_text(governed.model_dump_json(), encoding="utf-8")
    assert load_governed_release_registry_json_file(path) == governed
    with pytest.raises(RegistryAdapterError) as raised:
        load_release_registry_json_file(path)
    assert raised.value.code is RegistryAdapterErrorCode.REGISTRY_INCOHERENT

    from release_registry_builders import registry as legacy_registry

    path.write_text(legacy_registry().model_dump_json(), encoding="utf-8")
    assert load_release_registry_json_file(path).schema_version.endswith("/v0")
    with pytest.raises(RegistryAdapterError) as raised:
        load_governed_release_registry_json_file(path)
    assert raised.value.code is RegistryAdapterErrorCode.REGISTRY_INCOHERENT


@pytest.mark.parametrize("schema", [None, "afos.rule-pack-release-registry/v9"])
def test_registry_file_loader_rejects_missing_or_unknown_schema(tmp_path, schema) -> None:
    governed = registry(tmp_path)
    payload = governed.model_dump(mode="json")
    if schema is None:
        payload.pop("schema_version")
    else:
        payload["schema_version"] = schema
    path = tmp_path / "schema.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(RegistryAdapterError) as raised:
        load_governed_release_registry_json_file(path)
    assert raised.value.code is RegistryAdapterErrorCode.REGISTRY_INCOHERENT


@pytest.mark.parametrize(
    "payload",
    [
        b"\xef\xbb\xbf{}",
        b'{"schema_version":"afos.rule-pack-release-registry/v1","schema_version":"afos.rule-pack-release-registry/v1"}',
        b'{"schema_version":"afos.rule-pack-release-registry/v1","x":NaN}',
        b'{"schema_version":"afos.rule-pack-release-registry/v1"} trailing',
    ],
)
def test_v1_registry_file_loader_rejects_hostile_json(tmp_path, payload) -> None:
    path = tmp_path / "hostile.json"
    path.write_bytes(payload)
    with pytest.raises(RegistryAdapterError):
        load_governed_release_registry_json_file(path)


def test_registry_rejects_governance_rewrite_without_new_approval(tmp_path) -> None:
    governed = registry(tmp_path)
    entry = governed.entries[0]
    hostile = entry.model_copy(
        update={"approval_record_sha256": "f" * 64, "registry_entry_sha256": "0" * 64}
    )
    outcome = resolve_executable_rule_pack_v1(
        governed.model_copy(update={"entries": (hostile,)}),
        request(entry.executable_rule_pack, AssuranceLevel.HUMAN_CONFIRMED),
    )
    assert outcome.status is ResolutionStatusV1.BLOCKED
    assert outcome.executable_rule_pack is None


def test_assurance_upgrades_create_new_immutable_chain_artifacts(tmp_path) -> None:
    from afos_api.rule_packs.approval_governance import evaluate_approval_governance
    from afos_api.rule_packs.release_governance import build_publication_release_v1

    candidate = prepared_candidate(tmp_path / "upgrade-pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    evaluation = completed_policy_evaluation(candidate, report, policy)
    automated = valid_automated_review_evidence(candidate, report, policy, evaluation)

    def approve(profile, assurance, humans, approval_id, recorded_at):
        outcome = evaluate_approval_governance(
            candidate,
            report,
            policy,
            evaluation,
            humans,
            (automated,),
            governance_profile=profile,
            assurance_level=assurance,
            approval_record_id=approval_id,
            recorded_at=recorded_at,
            recorded_by="synthetic-upgrade-recorder",
        )
        assert outcome.approval_record is not None
        return outcome.approval_record

    provisional = approve(
        GovernanceProfile.AUTOMATED_PROVISIONAL,
        AssuranceLevel.PROVISIONAL,
        (),
        "approval-provisional-001",
        "2026-07-31T13:00:00Z",
    )
    accountable = valid_human_approval_attestation(
        candidate, report, policy, evaluation, actor_id="accountable-upgrade"
    )
    human = approve(
        GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
        AssuranceLevel.HUMAN_CONFIRMED,
        (accountable,),
        "approval-human-001",
        "2026-07-31T14:00:00Z",
    )
    owner = valid_human_approval_attestation(
        candidate,
        report,
        policy,
        evaluation,
        attestation_id="upgrade-owner-attestation",
        actor_id="upgrade-owner",
        role=GovernanceRole.MEASURE_OWNER,
        decision_record_id="upgrade-owner-decision",
    )
    reviewer = valid_human_approval_attestation(
        candidate,
        report,
        policy,
        evaluation,
        attestation_id="upgrade-reviewer-attestation",
        actor_id="upgrade-reviewer",
        role=GovernanceRole.INDEPENDENT_REVIEWER,
        decision_record_id="upgrade-reviewer-decision",
    )
    dual = approve(
        GovernanceProfile.DUAL_HUMAN_REVIEW,
        AssuranceLevel.DUAL_REVIEWED,
        (owner, reviewer),
        "approval-dual-001",
        "2026-07-31T15:00:00Z",
    )

    approvals = (provisional, human, dual)
    approval_snapshots = tuple(item.model_dump_json() for item in approvals)
    governed_artifacts = []
    for index, approval in enumerate(approvals, start=1):
        release_outcome = build_publication_release_v1(
            candidate,
            report,
            policy,
            evaluation,
            approval,
            release_id=f"upgrade-release-00{index}",
            released_at=f"2026-07-31T1{index + 4}:00:00Z",
            released_by="synthetic-upgrade-operator",
            decision_record_id=f"upgrade-release-decision-00{index}",
        )
        assert release_outcome.rule_pack_release is not None
        assert release_outcome.executable_rule_pack is not None
        governed_artifacts.append(
            (approval, release_outcome.rule_pack_release, release_outcome.executable_rule_pack)
        )

    registries = []
    for index, artifact_set in enumerate(governed_artifacts, start=1):
        root = tmp_path / f"upgrade-registry-{index}"
        root.mkdir()
        registries.append(
            registry(
                root,
                artifact_set,
                registry_entry_id=f"upgrade-entry-00{index}",
                registry_id=f"upgrade-registry-00{index}",
            )
        )

    assert tuple(item.model_dump_json() for item in approvals) == approval_snapshots
    assert len({item.approval_record_id for item in approvals}) == 3
    assert len({item.approval_record_sha256 for item in approvals}) == 3
    assert len({item[1].release_id for item in governed_artifacts}) == 3
    assert len({item[1].release_sha256 for item in governed_artifacts}) == 3
    assert len({item[2].executable_rule_pack_sha256 for item in governed_artifacts}) == 3
    assert len({item.entries[0].registry_entry_id for item in registries}) == 3
    assert len({item.entries[0].registry_entry_sha256 for item in registries}) == 3
