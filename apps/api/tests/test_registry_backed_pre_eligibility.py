from __future__ import annotations

import inspect
from datetime import date

import pytest
from pre_eligibility_evaluation_builders import evaluation_inputs, rebound_snapshot
from pydantic import ValidationError
from release_registry_builders import registry, registry_entry, release_artifacts

import afos_api.application.registry_backed_pre_eligibility as boundary
from afos_api.application.registry_backed_pre_eligibility_models import (
    RegistryBackedPreEligibilityOutcome,
    RegistryBackedPreEligibilityStatus,
)
from afos_api.rule_packs.case_intake_models import PreEligibilityCaseSnapshot
from afos_api.rule_packs.release_registry import resolve_executable_rule_pack
from afos_api.rule_packs.release_registry_hashes import (
    rule_pack_release_not_found_record_sha256,
    rule_pack_release_resolution_record_sha256,
)
from afos_api.rule_packs.release_registry_models import (
    NOT_FOUND_MESSAGES,
    RulePackReleaseActivationStatus,
    RulePackReleaseNotFoundReasonCode,
    RulePackReleaseNotFoundRecordV0,
    RulePackReleaseResolutionOutcome,
    RulePackReleaseResolutionRecordV0,
    RulePackReleaseResolutionRequestV0,
    RulePackReleaseResolutionStatus,
)
from afos_api.rules.models import EvaluationContext


def inputs():
    snapshot, _pack = evaluation_inputs()
    return snapshot, registry()


def assert_no_partial_artifacts(outcome: RegistryBackedPreEligibilityOutcome) -> None:
    assert outcome.status is RegistryBackedPreEligibilityStatus.BLOCKED
    assert outcome.resolution_record is None
    assert outcome.not_found_record is None
    assert outcome.evaluation is None
    assert outcome.dossier is None
    assert outcome.markdown is None
    assert outcome.blocking_findings


def test_completed_is_deterministic_immutable_and_fully_bound():
    snapshot, release_registry = inputs()
    first = boundary.execute_registry_backed_pre_eligibility_workflow(
        snapshot, release_registry
    )
    second = boundary.execute_registry_backed_pre_eligibility_workflow(
        snapshot, release_registry
    )
    assert first == second
    assert first.status is RegistryBackedPreEligibilityStatus.COMPLETED
    assert first.resolution_record is not None
    assert first.evaluation is not None
    assert first.dossier is not None
    assert first.markdown is not None
    assert first.blocking_findings == ()
    assert first.resolution_record.registry_sha256 == release_registry.registry_sha256
    with pytest.raises(ValidationError):
        first.markdown = "changed\n"


def test_resolution_request_is_derived_exactly_and_calls_are_exactly_once(monkeypatch):
    snapshot, release_registry = inputs()
    calls = {"resolver": 0, "workflow": 0}
    real_resolver = resolve_executable_rule_pack
    real_workflow = boundary.execute_pre_eligibility_workflow

    def capture_resolver(registry_value, request):
        calls["resolver"] += 1
        assert request == RulePackReleaseResolutionRequestV0(
            measure_id=snapshot.measure_id,
            measure_version=snapshot.measure_version,
            evaluation_context=snapshot.evaluation_context,
        )
        return real_resolver(registry_value, request)

    def capture_workflow(case, pack):
        calls["workflow"] += 1
        assert pack == release_registry.entries[0].executable_rule_pack
        return real_workflow(case, pack)

    monkeypatch.setattr(boundary, "resolve_executable_rule_pack", capture_resolver)
    monkeypatch.setattr(boundary, "execute_pre_eligibility_workflow", capture_workflow)
    outcome = boundary.execute_registry_backed_pre_eligibility_workflow(
        snapshot, release_registry
    )
    assert outcome.status is RegistryBackedPreEligibilityStatus.COMPLETED
    assert calls == {"resolver": 1, "workflow": 1}


def test_not_found_is_audit_bound_and_does_not_call_workflow(monkeypatch):
    snapshot, _ = inputs()
    inactive = registry(
        (
            registry_entry(
                activation_status=RulePackReleaseActivationStatus.INACTIVE
            ),
        )
    )
    monkeypatch.setattr(
        boundary,
        "execute_pre_eligibility_workflow",
        lambda *_args: pytest.fail("workflow must not be called"),
    )
    outcome = boundary.execute_registry_backed_pre_eligibility_workflow(snapshot, inactive)
    assert outcome.status is RegistryBackedPreEligibilityStatus.NOT_FOUND
    assert outcome.not_found_record is not None
    assert outcome.not_found_record.registry_sha256 == inactive.registry_sha256
    assert outcome.not_found_record.evaluation_id == snapshot.evaluation_context.evaluation_id
    assert outcome.resolution_record is None
    assert outcome.evaluation is outcome.dossier is outcome.markdown is None


def test_registry_blocked_discards_resolution_and_never_calls_workflow(monkeypatch):
    snapshot, _ = inputs()
    overlapping = registry(
        (registry_entry(), registry_entry(registry_entry_id="registry-entry-002"))
    )
    monkeypatch.setattr(
        boundary,
        "execute_pre_eligibility_workflow",
        lambda *_args: pytest.fail("workflow must not be called"),
    )
    assert_no_partial_artifacts(
        boundary.execute_registry_backed_pre_eligibility_workflow(snapshot, overlapping)
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"pack_id": "OTHER.PACK"},
        {"pack_version": "9.9.9"},
        {"pack_semantic_sha256": "d" * 64},
    ],
)
def test_same_measure_pack_identity_or_provenance_mismatch_blocks_before_workflow(
    monkeypatch, changes
):
    snapshot, release_registry = inputs()
    changed = rebound_snapshot(snapshot, **changes)
    monkeypatch.setattr(
        boundary,
        "execute_pre_eligibility_workflow",
        lambda *_args: pytest.fail("workflow must not be called"),
    )
    assert_no_partial_artifacts(
        boundary.execute_registry_backed_pre_eligibility_workflow(
            changed, release_registry
        )
    )


def _resolved_outcome(snapshot, release_registry):
    request = RulePackReleaseResolutionRequestV0(
        measure_id=snapshot.measure_id,
        measure_version=snapshot.measure_version,
        evaluation_context=snapshot.evaluation_context,
    )
    return resolve_executable_rule_pack(release_registry, request)


def _rebound_record(record, **changes):
    values = {
        name: getattr(record, name)
        for name in RulePackReleaseResolutionRecordV0.model_fields
        if name != "resolution_sha256"
    }
    values.update(changes)
    return RulePackReleaseResolutionRecordV0(
        **values,
        resolution_sha256=rule_pack_release_resolution_record_sha256(**values),
    )


def _forged_resolved_outcome(snapshot, release_registry, entry):
    values = {
        "schema_version": "afos.rule-pack-release-resolution-record/v0",
        "registry_id": release_registry.registry_id,
        "registry_sha256": release_registry.registry_sha256,
        "registry_entry_id": entry.registry_entry_id,
        "registry_entry_sha256": entry.registry_entry_sha256,
        "measure_id": snapshot.measure_id,
        "measure_version": snapshot.measure_version,
        "evaluation_id": snapshot.evaluation_context.evaluation_id,
        "as_of": snapshot.evaluation_context.as_of,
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
    return RulePackReleaseResolutionOutcome(
        status=RulePackReleaseResolutionStatus.RESOLVED,
        executable_rule_pack=entry.executable_rule_pack,
        resolution_record=record,
        not_found_record=None,
        blocking_findings=(),
    )


def _forged_not_found_outcome(snapshot, release_registry):
    code = RulePackReleaseNotFoundReasonCode.NO_APPLICABLE_ACTIVE_RELEASE
    values = {
        "schema_version": "afos.rule-pack-release-not-found-record/v0",
        "registry_id": release_registry.registry_id,
        "registry_sha256": release_registry.registry_sha256,
        "measure_id": snapshot.measure_id,
        "measure_version": snapshot.measure_version,
        "evaluation_id": snapshot.evaluation_context.evaluation_id,
        "as_of": snapshot.evaluation_context.as_of,
        "reason_code": code,
        "message": NOT_FOUND_MESSAGES[code],
    }
    record = RulePackReleaseNotFoundRecordV0(
        **values,
        not_found_sha256=rule_pack_release_not_found_record_sha256(**values),
    )
    return RulePackReleaseResolutionOutcome(
        status=RulePackReleaseResolutionStatus.NOT_FOUND,
        executable_rule_pack=None,
        resolution_record=None,
        not_found_record=record,
        blocking_findings=(),
    )


def _assert_hostile_resolution_blocks(
    monkeypatch, snapshot, release_registry, forged_outcome
):
    calls = {"resolver": 0, "workflow": 0}

    def hostile_resolver(*_args):
        calls["resolver"] += 1
        return forged_outcome

    def forbidden_workflow(*_args):
        calls["workflow"] += 1
        pytest.fail("workflow must not be called")

    monkeypatch.setattr(boundary, "resolve_executable_rule_pack", hostile_resolver)
    monkeypatch.setattr(
        boundary, "execute_pre_eligibility_workflow", forbidden_workflow
    )
    outcome = boundary.execute_registry_backed_pre_eligibility_workflow(
        snapshot, release_registry
    )
    assert_no_partial_artifacts(outcome)
    assert calls == {"resolver": 1, "workflow": 0}


@pytest.mark.parametrize(
    ("entry", "as_of"),
    [
        (
            registry_entry(
                activation_status=RulePackReleaseActivationStatus.INACTIVE
            ),
            date(2026, 7, 31),
        ),
        (
            registry_entry(
                active_from=date(2026, 8, 1), active_to=date(2026, 12, 31)
            ),
            date(2026, 7, 31),
        ),
        (
            registry_entry(
                active_from=date(2026, 7, 31), active_to=date(2026, 7, 31)
            ),
            date(2026, 8, 1),
        ),
    ],
    ids=("inactive", "before-active-from", "after-active-to"),
)
def test_hostile_resolved_for_non_applicable_entry_blocks_without_workflow(
    monkeypatch, entry, as_of
):
    snapshot, _ = inputs()
    if snapshot.as_of != as_of:
        snapshot = rebound_snapshot(
            snapshot,
            as_of=as_of,
            evaluation_context=EvaluationContext(
                evaluation_id=snapshot.case_id, as_of=as_of
            ),
        )
    release_registry = registry((entry,))
    forged = _forged_resolved_outcome(snapshot, release_registry, entry)
    _assert_hostile_resolution_blocks(
        monkeypatch, snapshot, release_registry, forged
    )


def test_hostile_resolved_arbitrarily_selecting_one_of_two_applicable_entries_blocks(
    monkeypatch,
):
    snapshot, _ = inputs()
    first = registry_entry()
    second = registry_entry(registry_entry_id="registry-entry-002")
    release_registry = registry((first, second))
    forged = _forged_resolved_outcome(snapshot, release_registry, first)
    _assert_hostile_resolution_blocks(
        monkeypatch, snapshot, release_registry, forged
    )


def test_hostile_not_found_with_applicable_entry_blocks_without_workflow(monkeypatch):
    snapshot, release_registry = inputs()
    forged = _forged_not_found_outcome(snapshot, release_registry)
    _assert_hostile_resolution_blocks(
        monkeypatch, snapshot, release_registry, forged
    )


def _registry_with_foreign_global_overlap(*, include_target: bool):
    foreign_release, foreign_pack = release_artifacts(
        release_id="release-foreign-001",
        measure_id="IT.PIE.FOREIGN",
        measure_version="2026.1",
        pack_id="IT.PIE.FOREIGN",
    )
    entries = (
        registry_entry(
            registry_entry_id="registry-entry-foreign-001",
            release=foreign_release,
            pack=foreign_pack,
        ),
        registry_entry(
            registry_entry_id="registry-entry-foreign-002",
            release=foreign_release,
            pack=foreign_pack,
        ),
    )
    if include_target:
        entries = (registry_entry(), *entries)
    return registry(entries)


def test_hostile_not_found_with_foreign_global_overlap_blocks_without_workflow(
    monkeypatch,
):
    snapshot, _ = inputs()
    release_registry = _registry_with_foreign_global_overlap(include_target=False)
    forged = _forged_not_found_outcome(snapshot, release_registry)
    _assert_hostile_resolution_blocks(
        monkeypatch, snapshot, release_registry, forged
    )


def test_hostile_resolved_with_foreign_global_overlap_blocks_without_workflow(
    monkeypatch,
):
    snapshot, _ = inputs()
    release_registry = _registry_with_foreign_global_overlap(include_target=True)
    target = next(
        entry
        for entry in release_registry.entries
        if entry.measure_id == snapshot.measure_id
    )
    forged = _forged_resolved_outcome(snapshot, release_registry, target)
    _assert_hostile_resolution_blocks(
        monkeypatch, snapshot, release_registry, forged
    )


def test_sensitive_resolver_exception_is_sanitized_without_workflow(monkeypatch):
    snapshot, release_registry = inputs()
    marker = "C:/customer/private-registry.json"

    def explode(*_args):
        raise RuntimeError(marker)

    monkeypatch.setattr(boundary, "resolve_executable_rule_pack", explode)
    monkeypatch.setattr(
        boundary,
        "execute_pre_eligibility_workflow",
        lambda *_args: pytest.fail("workflow must not be called"),
    )
    outcome = boundary.execute_registry_backed_pre_eligibility_workflow(
        snapshot, release_registry
    )
    assert_no_partial_artifacts(outcome)
    assert marker not in outcome.model_dump_json()


@pytest.mark.parametrize(
    "changes",
    [
        {"measure_id": "IT.PIE.OTHER"},
        {"measure_version": "other-version"},
        {"evaluation_id": "other-evaluation"},
        {"as_of": date(2026, 8, 1)},
        {"pack_id": "OTHER.PACK"},
        {"pack_version": "9.9.9"},
        {"draft_pack_semantic_sha256": "d" * 64},
    ],
)
def test_hash_coherent_semantically_manipulated_resolution_blocks(
    monkeypatch, changes
):
    snapshot, release_registry = inputs()
    resolved = _resolved_outcome(snapshot, release_registry)
    changed_record = _rebound_record(resolved.resolution_record, **changes)
    manipulated = RulePackReleaseResolutionOutcome.model_construct(
        **{**resolved.__dict__, "resolution_record": changed_record}
    )
    monkeypatch.setattr(boundary, "resolve_executable_rule_pack", lambda *_: manipulated)
    monkeypatch.setattr(
        boundary,
        "execute_pre_eligibility_workflow",
        lambda *_args: pytest.fail("workflow must not be called"),
    )
    assert_no_partial_artifacts(
        boundary.execute_registry_backed_pre_eligibility_workflow(
            snapshot, release_registry
        )
    )


@pytest.mark.parametrize("field", ["release_sha256", "executable_rule_pack_sha256"])
def test_release_and_executable_hash_mismatch_in_resolution_is_blocked(
    monkeypatch, field
):
    snapshot, release_registry = inputs()
    resolved = _resolved_outcome(snapshot, release_registry)
    changed = _rebound_record(resolved.resolution_record, **{field: "d" * 64})
    manipulated = RulePackReleaseResolutionOutcome.model_construct(
        **{**resolved.__dict__, "resolution_record": changed}
    )
    monkeypatch.setattr(boundary, "resolve_executable_rule_pack", lambda *_: manipulated)
    monkeypatch.setattr(
        boundary,
        "execute_pre_eligibility_workflow",
        lambda *_args: pytest.fail("workflow must not be called"),
    )
    assert_no_partial_artifacts(
        boundary.execute_registry_backed_pre_eligibility_workflow(
            snapshot, release_registry
        )
    )


@pytest.mark.parametrize("hostile", [object(), {"snapshot": "proxy"}])
def test_foreign_proxy_inputs_are_exact_type_rejected(hostile):
    snapshot, release_registry = inputs()
    assert_no_partial_artifacts(
        boundary.execute_registry_backed_pre_eligibility_workflow(
            hostile, release_registry
        )
    )
    assert_no_partial_artifacts(
        boundary.execute_registry_backed_pre_eligibility_workflow(snapshot, hostile)
    )


def test_subclass_constructed_property_and_serialization_hostility_are_sanitized(
    monkeypatch,
):
    snapshot, release_registry = inputs()

    class SnapshotSubclass(PreEligibilityCaseSnapshot):
        pass

    subclass = SnapshotSubclass.model_validate_json(snapshot.model_dump_json())
    assert_no_partial_artifacts(
        boundary.execute_registry_backed_pre_eligibility_workflow(
            subclass, release_registry
        )
    )
    constructed = PreEligibilityCaseSnapshot.model_construct(
        **{**snapshot.__dict__, "evaluation_context": object()}
    )
    assert_no_partial_artifacts(
        boundary.execute_registry_backed_pre_eligibility_workflow(
            constructed, release_registry
        )
    )

    marker = "C:/customer/private-offer.pdf"

    def explode(*_args, **_kwargs):
        raise RuntimeError(marker)

    monkeypatch.setattr(PreEligibilityCaseSnapshot, "model_dump_json", explode)
    outcome = boundary.execute_registry_backed_pre_eligibility_workflow(
        snapshot, release_registry
    )
    assert_no_partial_artifacts(outcome)
    assert marker not in outcome.model_dump_json()


def test_workflow_exception_and_partial_result_are_sanitized(monkeypatch):
    snapshot, release_registry = inputs()
    marker = "C:/customer/private-offer.pdf"
    for hostile in (RuntimeError(marker), object()):
        if isinstance(hostile, Exception):
            def fail(*_args, error=hostile):
                raise error

            replacement = fail
        else:
            def replacement(*_args, value=hostile):
                return value
        monkeypatch.setattr(boundary, "execute_pre_eligibility_workflow", replacement)
        outcome = boundary.execute_registry_backed_pre_eligibility_workflow(
            snapshot, release_registry
        )
        assert_no_partial_artifacts(outcome)
        assert marker not in outcome.model_dump_json()


def test_coordinator_calls_only_the_two_authorized_boundaries():
    source = inspect.getsource(boundary)
    for forbidden in (
        "evaluate_rule(",
        "aggregate_results(",
        "evaluate_executable_rule_pack(",
        "evaluate_candidate",
        "evaluate_publication_policy",
        "create_human_approval",
        "release_rule_pack",
    ):
        assert forbidden not in source
