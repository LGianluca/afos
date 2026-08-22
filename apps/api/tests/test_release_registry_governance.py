from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta, timezone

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

from app.adapters.release_registry_json_file import (
    RegistryAdapterError,
    RegistryAdapterErrorCode,
    load_governed_release_registry_json_file,
    load_release_registry_json_file,
)
from app.models.approval_governance import (
    AssuranceLevel,
    GovernanceProfile,
    GovernanceRole,
)
from app.models.release_registry import RulePackReleaseActivationStatus
from app.models.rules import EvaluationContext
from app.api.rule_packs.release_registry_governance import (
    NotFoundReasonV1,
    RegistryBlockingReasonV1,
    ResolutionStatusV1,
    RulePackReleaseRegistryEntryV1,
    RulePackReleaseRegistryEntryV2,
    RulePackReleaseRegistryV1,
    RulePackReleaseRegistryV2,
    RulePackReleaseResolutionRequestV1,
    build_governed_registry_genesis_v2,
    registry_entry_v1_record_sha256,
    registry_entry_v2_projection,
    registry_entry_v2_record_sha256,
    registry_v1_record_sha256,
    registry_v2_record_sha256,
    resolve_executable_rule_pack_v1,
)


def _utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def artifacts(
    tmp_path,
    *,
    release_id="release-governed-001",
    approval_record_id="approval-governance-001",
):
    tmp_path.mkdir(parents=True, exist_ok=True)
    candidate = prepared_candidate(tmp_path / "pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    evaluation = completed_policy_evaluation(candidate, report, policy)
    if approval_record_id == "approval-governance-001":
        approval = completed_governed_approval_record(candidate, report, policy, evaluation)
    else:
        from app.api.rule_packs.approval_governance import evaluate_approval_governance

        outcome = evaluate_approval_governance(
            candidate,
            report,
            policy,
            evaluation,
            (valid_human_approval_attestation(candidate, report, policy, evaluation),),
            (valid_automated_review_evidence(candidate, report, policy, evaluation),),
            governance_profile=GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
            assurance_level=AssuranceLevel.HUMAN_CONFIRMED,
            approval_record_id=approval_record_id,
            recorded_at="2026-07-31T14:00:00Z",
            recorded_by="approval-recorder-id",
        )
        assert outcome.approval_record is not None
        approval = outcome.approval_record
    if release_id == "release-governed-001":
        release, pack = completed_governed_publication_release(
            candidate, report, policy, evaluation, approval
        )
    else:
        from app.api.rule_packs.release_governance import build_publication_release_v1

        outcome = build_publication_release_v1(
            candidate,
            report,
            policy,
            evaluation,
            approval,
            release_id=release_id,
            released_at="2026-07-31T15:00:00Z",
            released_by="release-operator-id",
            decision_record_id="release-decision-001",
        )
        assert outcome.rule_pack_release is not None
        assert outcome.executable_rule_pack is not None
        release, pack = outcome.rule_pack_release, outcome.executable_rule_pack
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


def _v2_entry(entry: RulePackReleaseRegistryEntryV2, **changes):
    values = entry.model_dump(mode="python", exclude={"registry_entry_sha256"})
    values.update(changes)
    return RulePackReleaseRegistryEntryV2(
        **values,
        registry_entry_sha256=registry_entry_v2_record_sha256(**values),
    )


def _v2_registry(entries, *, registry_id="governed-v2-registry-001"):
    values = {
        "schema_version": "afos.rule-pack-release-registry/v2",
        "registry_id": registry_id,
        "entries": tuple(
            sorted(
                entries,
                key=lambda item: (
                    item.measure_id,
                    item.measure_version,
                    item.registered_at,
                    item.registry_entry_id,
                ),
            )
        ),
    }
    return RulePackReleaseRegistryV2(
        **values,
        registry_sha256=registry_v2_record_sha256(**values),
    )


def _rebind_release_pack_version(release, pack, *, pack_version, measure_version=None):
    from app.models.release_governance import ExecutableRulePackV1, RulePackReleaseV1
    from app.api.rule_packs.release_governance_hashes import (
        executable_rule_pack_v1_record_sha256,
        rule_pack_release_v1_record_sha256,
    )

    release_values = {
        name: getattr(release, name)
        for name in type(release).model_fields
        if name != "release_sha256"
    }
    release_values["pack_version"] = pack_version
    if measure_version is not None:
        release_values["measure_version"] = measure_version
    release = RulePackReleaseV1(
        **release_values,
        release_sha256=rule_pack_release_v1_record_sha256(**release_values),
    )
    pack_values = {
        name: getattr(pack, name)
        for name in type(pack).model_fields
        if name != "executable_rule_pack_sha256"
    }
    pack_values.update(pack_version=pack_version, release_sha256=release.release_sha256)
    if measure_version is not None:
        pack_values["measure_version"] = measure_version
    pack = ExecutableRulePackV1(
        **pack_values,
        executable_rule_pack_sha256=executable_rule_pack_v1_record_sha256(**pack_values),
    )
    return release, pack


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

    from app.models.approval_governance import GovernanceProfile
    from app.api.rule_packs.approval_governance import evaluate_approval_governance
    from app.api.rule_packs.release_governance import build_publication_release_v1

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
    from app.api.rule_packs.approval_governance import evaluate_approval_governance
    from app.api.rule_packs.release_governance import build_publication_release_v1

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


def test_v2_genesis_is_inactive_explicit_and_does_not_change_v1(tmp_path) -> None:
    approval, release, pack = artifacts(tmp_path)
    legacy = registry(tmp_path, (approval, release, pack))
    legacy_bytes = legacy.model_dump_json()
    governed = build_governed_registry_genesis_v2(
        approval,
        release,
        pack,
        registry_entry_id="governed-v2-entry-001",
        registry_id="governed-v2-registry-001",
        registered_at=_utc("2026-08-01T00:00:00Z"),
    )
    assert type(governed) is RulePackReleaseRegistryV2
    assert type(governed.entries[0]) is RulePackReleaseRegistryEntryV2
    assert governed.entries[0].activation_status is RulePackReleaseActivationStatus.INACTIVE
    payload = governed.entries[0].model_dump(mode="json")
    assert payload["activated_at"] is payload["active_from"] is payload["active_to"] is None
    assert legacy.model_dump_json() == legacy_bytes
    outcome = resolve_executable_rule_pack_v1(
        governed,
        request(pack, AssuranceLevel.HUMAN_CONFIRMED),
    )
    assert outcome.status is ResolutionStatusV1.BLOCKED
    assert outcome.blocking_reason is RegistryBlockingReasonV1.INPUT_REGISTRY_INCOHERENT


def test_v2_temporal_state_machine_is_strict(tmp_path) -> None:
    approval, release, pack = artifacts(tmp_path)
    governed = build_governed_registry_genesis_v2(
        approval,
        release,
        pack,
        registry_entry_id="governed-v2-entry-001",
        registry_id="governed-v2-registry-001",
        registered_at=_utc("2026-08-01T00:00:00Z"),
    )
    entry = governed.entries[0]

    def rebuild(**changes):
        values = entry.model_dump(mode="python", exclude={"registry_entry_sha256"})
        values.update(changes)
        return RulePackReleaseRegistryEntryV2(
            **values,
            registry_entry_sha256=registry_entry_v2_record_sha256(**values),
        )

    inactive_metadata = (
        {"activated_at": _utc("2026-08-01T00:00:00Z")},
        {"active_from": _utc("2026-08-01T00:00:00Z")},
        {"active_to": _utc("2026-08-02T00:00:00Z")},
    )
    for changes in inactive_metadata:
        with pytest.raises(ValueError):
            rebuild(**changes)

    invalid_active = (
        {"activated_at": None, "active_from": _utc("2026-08-02T00:00:00Z")},
        {"activated_at": _utc("2026-08-02T00:00:00Z"), "active_from": None},
        {
            "registered_at": _utc("2026-07-31T14:59:59Z"),
            "activated_at": _utc("2026-08-02T00:00:00Z"),
            "active_from": _utc("2026-08-02T00:00:00Z"),
        },
        {
            "activated_at": _utc("2026-07-31T14:59:59Z"),
            "active_from": _utc("2026-08-02T00:00:00Z"),
        },
        {
            "activated_at": _utc("2026-07-31T23:59:59Z"),
            "active_from": _utc("2026-08-02T00:00:00Z"),
        },
        {
            "activated_at": _utc("2026-08-02T00:00:00Z"),
            "active_from": _utc("2026-07-31T23:59:59Z"),
        },
        {
            "activated_at": _utc("2026-08-02T00:00:01Z"),
            "active_from": _utc("2026-08-02T00:00:00Z"),
        },
        {
            "activated_at": _utc("2026-08-02T00:00:00Z"),
            "active_from": _utc("2026-08-02T00:00:00Z"),
            "active_to": _utc("2026-08-02T00:00:00Z"),
        },
        {
            "activated_at": _utc("2026-08-02T00:00:00Z"),
            "active_from": _utc("2026-08-02T00:00:00Z"),
            "active_to": _utc("2026-08-01T23:59:59Z"),
        },
    )
    for changes in invalid_active:
        with pytest.raises(ValueError):
            rebuild(activation_status=RulePackReleaseActivationStatus.ACTIVE, **changes)

    open_ended = rebuild(
        activation_status=RulePackReleaseActivationStatus.ACTIVE,
        activated_at=_utc("2026-08-01T00:00:00Z"),
        active_from=_utc("2026-08-01T00:00:00Z"),
        active_to=None,
    )
    bounded = rebuild(
        activation_status=RulePackReleaseActivationStatus.ACTIVE,
        activated_at=_utc("2026-08-02T00:00:00Z"),
        active_from=_utc("2026-08-02T00:00:00Z"),
        active_to=_utc("2026-08-03T00:00:00Z"),
    )
    all_equal = rebuild(
        registered_at=_utc("2026-07-31T15:00:00Z"),
        activation_status=RulePackReleaseActivationStatus.ACTIVE,
        activated_at=_utc("2026-07-31T15:00:00Z"),
        active_from=_utc("2026-07-31T15:00:00Z"),
        active_to=None,
    )
    assert open_ended.active_to is None
    assert bounded.active_to == _utc("2026-08-03T00:00:00Z")
    assert all_equal.active_from == _utc(release.released_at)


@pytest.mark.parametrize(
    "timestamp",
    [
        "2026-08-01T00:00:00Z",
        "2026-08-01T00:00:00+00:00",
        "2026-08-01T01:00:00+01:00",
        "2026-08-01T00:00:00",
        "2026-08-01T00:00:00.1Z",
        "2026-08-01T00:00:00z",
    ],
)
def test_v2_internal_model_rejects_python_string_coercion(tmp_path, timestamp) -> None:
    approval, release, pack = artifacts(tmp_path)
    governed = build_governed_registry_genesis_v2(
        approval,
        release,
        pack,
        registry_entry_id="governed-v2-entry-001",
        registry_id="governed-v2-registry-001",
        registered_at=_utc("2026-08-01T00:00:00Z"),
    )
    entry = governed.entries[0]
    values = entry.model_dump(mode="python", exclude={"registry_entry_sha256"})
    values["registered_at"] = timestamp
    with pytest.raises(ValueError):
        RulePackReleaseRegistryEntryV2(
            **values,
            registry_entry_sha256=entry.registry_entry_sha256,
        )


@pytest.mark.parametrize(
    "timestamp",
    [
        datetime(2026, 8, 1),
        datetime(2026, 8, 1, tzinfo=timezone(timedelta(hours=1))),
        datetime(2026, 8, 1, 0, 0, 0, 1, tzinfo=UTC),
    ],
)
def test_v2_internal_model_requires_utc_aware_integer_seconds(tmp_path, timestamp) -> None:
    approval, release, pack = artifacts(tmp_path)
    with pytest.raises(ValueError):
        build_governed_registry_genesis_v2(
            approval,
            release,
            pack,
            registry_entry_id="governed-v2-entry-001",
            registry_id="governed-v2-registry-001",
            registered_at=timestamp,
        )


def test_v2_projection_and_json_round_trip_use_exact_canonical_z(tmp_path) -> None:
    approval, release, pack = artifacts(tmp_path)
    governed = build_governed_registry_genesis_v2(
        approval,
        release,
        pack,
        registry_entry_id="governed-v2-entry-001",
        registry_id="governed-v2-registry-001",
        registered_at=_utc("2026-08-01T00:00:00Z"),
    )
    entry = governed.entries[0]
    values = entry.model_dump(mode="python", exclude={"registry_entry_sha256"})
    projection = registry_entry_v2_projection(**values)
    assert type(entry.registered_at) is datetime
    assert entry.registered_at.tzinfo is UTC
    assert projection["registered_at"] == "2026-08-01T00:00:00Z"
    assert (
        projection["activated_at"] is projection["active_from"] is projection["active_to"] is None
    )
    encoded = governed.model_dump_json(warnings="error")
    rebuilt = RulePackReleaseRegistryV2.model_validate_json(encoded, strict=True)
    assert rebuilt == governed
    assert rebuilt.model_dump_json(warnings="error") == encoded
    assert '"registered_at":"2026-08-01T00:00:00Z"' in encoded


def test_v2_registry_hash_and_order_are_enforced(tmp_path) -> None:
    approval, release, pack = artifacts(tmp_path)
    governed = build_governed_registry_genesis_v2(
        approval,
        release,
        pack,
        registry_entry_id="governed-v2-entry-001",
        registry_id="governed-v2-registry-001",
        registered_at=_utc("2026-08-01T00:00:00Z"),
    )
    with pytest.raises(ValueError):
        RulePackReleaseRegistryV2(
            registry_id=governed.registry_id,
            entries=governed.entries,
            registry_sha256="0" * 64,
        )
    second_values = governed.entries[0].model_dump(mode="python", exclude={"registry_entry_sha256"})
    second_values["registry_entry_id"] = "governed-v2-entry-002"
    second = RulePackReleaseRegistryEntryV2(
        **second_values,
        registry_entry_sha256=registry_entry_v2_record_sha256(**second_values),
    )
    values = {
        "schema_version": "afos.rule-pack-release-registry/v2",
        "registry_id": governed.registry_id,
        "entries": (second, governed.entries[0]),
    }
    with pytest.raises(ValueError):
        RulePackReleaseRegistryV2(
            **values,
            registry_sha256=registry_v2_record_sha256(**values),
        )


def test_v2_registry_rejects_duplicate_release_id(tmp_path) -> None:
    approval, release, pack = artifacts(tmp_path)
    governed = build_governed_registry_genesis_v2(
        approval,
        release,
        pack,
        registry_entry_id="governed-v2-entry-001",
        registry_id="governed-v2-registry-001",
        registered_at=_utc("2026-08-01T00:00:00Z"),
    )
    duplicate = _v2_entry(
        governed.entries[0],
        registry_entry_id="governed-v2-entry-002",
    )
    with pytest.raises(ValueError, match="release identifiers must be unique"):
        _v2_registry((governed.entries[0], duplicate))


def test_v2_registry_active_overlap_is_half_open_and_open_ended(tmp_path) -> None:
    first_artifacts = artifacts(tmp_path / "first")
    second_artifacts = artifacts(
        tmp_path / "second",
        release_id="release-governed-002",
        approval_record_id="approval-governance-002",
    )
    second_artifacts = (
        second_artifacts[0],
        *_rebind_release_pack_version(
            second_artifacts[1],
            second_artifacts[2],
            pack_version="1.0.1",
        ),
    )
    first_genesis = build_governed_registry_genesis_v2(
        *first_artifacts,
        registry_entry_id="governed-v2-entry-001",
        registry_id="governed-v2-registry-001",
        registered_at=_utc("2026-08-01T00:00:00Z"),
    )
    second_genesis = build_governed_registry_genesis_v2(
        *second_artifacts,
        registry_entry_id="governed-v2-entry-002",
        registry_id="governed-v2-registry-001",
        registered_at=_utc("2026-08-01T00:00:00Z"),
    )
    first = first_genesis.entries[0]
    second = second_genesis.entries[0]

    def active(entry, start, end):
        return _v2_entry(
            entry,
            activation_status=RulePackReleaseActivationStatus.ACTIVE,
            activated_at=_utc("2026-08-01T00:00:00Z"),
            active_from=_utc(start),
            active_to=None if end is None else _utc(end),
        )

    bounded = active(first, "2026-08-02T00:00:00Z", "2026-08-04T00:00:00Z")
    valid_cases = (
        active(second, "2026-08-05T00:00:00Z", "2026-08-06T00:00:00Z"),
        active(second, "2026-08-04T00:00:00Z", "2026-08-06T00:00:00Z"),
        active(second, "2026-08-05T00:00:00Z", None),
    )
    for candidate in valid_cases:
        assert len(_v2_registry((bounded, candidate)).entries) == 2

    invalid_cases = (
        active(second, "2026-08-03T00:00:00Z", "2026-08-05T00:00:00Z"),
        active(second, "2026-08-03T00:00:00Z", None),
    )
    for candidate in invalid_cases:
        with pytest.raises(ValueError, match="intervals overlap"):
            _v2_registry((bounded, candidate))

    first_open = active(first, "2026-08-02T00:00:00Z", None)
    second_open = active(second, "2026-08-03T00:00:00Z", None)
    with pytest.raises(ValueError, match="intervals overlap"):
        _v2_registry((first_open, second_open))

    assert len(_v2_registry((bounded, second)).entries) == 2


def test_v2_registry_different_measure_versions_do_not_overlap(tmp_path) -> None:
    approval, release, pack = artifacts(tmp_path / "first")
    other_approval, other_release, other_pack = artifacts(
        tmp_path / "second",
        release_id="release-governed-002",
        approval_record_id="approval-governance-002",
    )
    other_release, other_pack = _rebind_release_pack_version(
        other_release,
        other_pack,
        measure_version="LEGAL_BASELINE_2026-08-01",
        pack_version="1.0.1",
    )
    first = build_governed_registry_genesis_v2(
        approval,
        release,
        pack,
        registry_entry_id="governed-v2-entry-001",
        registry_id="governed-v2-registry-001",
        registered_at=_utc("2026-08-01T00:00:00Z"),
    ).entries[0]
    second = build_governed_registry_genesis_v2(
        other_approval,
        other_release,
        other_pack,
        registry_entry_id="governed-v2-entry-002",
        registry_id="governed-v2-registry-001",
        registered_at=_utc("2026-08-01T00:00:00Z"),
    ).entries[0]
    changes = {
        "activation_status": RulePackReleaseActivationStatus.ACTIVE,
        "activated_at": _utc("2026-08-01T00:00:00Z"),
        "active_from": _utc("2026-08-02T00:00:00Z"),
        "active_to": None,
    }
    assert (
        len(_v2_registry((_v2_entry(first, **changes), _v2_entry(second, **changes))).entries) == 2
    )
