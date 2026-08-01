from __future__ import annotations

from datetime import date

import pytest
from pre_eligibility_evaluation_builders import rebound_first_rule
from release_registry_builders import (
    registry,
    registry_entry,
    release_artifacts,
    resolution_request,
)

from afos_api.rule_packs.release_registry import resolve_executable_rule_pack
from afos_api.rule_packs.release_registry_hashes import (
    rule_pack_release_registry_entry_record_sha256,
    rule_pack_release_registry_record_sha256,
)
from afos_api.rule_packs.release_registry_models import (
    BLOCKING_MESSAGES,
    MAX_REGISTRY_ENTRIES,
    MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES,
    RulePackReleaseActivationStatus,
    RulePackReleaseRegistryEntryV0,
    RulePackReleaseRegistryV0,
    RulePackReleaseResolutionBlockingReasonCode,
    RulePackReleaseResolutionRequestV0,
    RulePackReleaseResolutionStatus,
)
from afos_api.rules.models import EvaluationContext


def test_resolves_one_applicable_entry_from_multiple_entries() -> None:
    old_release, old_pack = release_artifacts(
        release_id="release-historical-001",
        released_at="2025-12-31T15:00:00Z",
        pack_version="0.0.9",
    )
    old = registry_entry(
        registry_entry_id="entry-old",
        active_from=date(2026, 1, 1),
        active_to=date(2026, 6, 30),
        release=old_release,
        pack=old_pack,
    )
    current = registry_entry(
        registry_entry_id="entry-current",
        active_from=date(2026, 7, 31),
        active_to=date(2026, 12, 31),
    )
    outcome = resolve_executable_rule_pack(
        registry((old, current)), resolution_request()
    )
    assert outcome.status is RulePackReleaseResolutionStatus.RESOLVED
    assert outcome.executable_rule_pack == current.executable_rule_pack
    assert outcome.resolution_record is not None
    assert outcome.resolution_record.registry_entry_id == "entry-current"
    assert outcome.blocking_findings == ()


def test_authentic_historical_release_resolves_after_its_release_date() -> None:
    historical_release, historical_pack = release_artifacts(
        release_id="release-historical-001",
        released_at="2025-12-31T15:00:00Z",
        pack_version="0.0.9",
    )
    historical = registry_entry(
        registry_entry_id="entry-historical",
        active_from=date(2026, 1, 1),
        active_to=date(2026, 6, 30),
        release=historical_release,
        pack=historical_pack,
    )
    outcome = resolve_executable_rule_pack(
        registry((historical,)), resolution_request(as_of=date(2026, 2, 1))
    )
    assert outcome.status is RulePackReleaseResolutionStatus.RESOLVED
    assert outcome.executable_rule_pack == historical_pack
    assert outcome.resolution_record is not None
    assert outcome.resolution_record.registry_entry_id == "entry-historical"


@pytest.mark.parametrize("as_of", [date(2026, 7, 31), date(2026, 12, 31)])
def test_active_interval_is_inclusive(as_of: date) -> None:
    outcome = resolve_executable_rule_pack(registry(), resolution_request(as_of=as_of))
    assert outcome.status is RulePackReleaseResolutionStatus.RESOLVED


@pytest.mark.parametrize(
    ("resolution_input"),
    [
        resolution_request(as_of=date(2026, 7, 30)),
        resolution_request(as_of=date(2027, 1, 1)),
        resolution_request(measure_id="IT.PIE.UNKNOWN"),
        resolution_request(measure_version="unknown-version"),
    ],
)
def test_missing_measure_version_or_period_is_not_found(
    resolution_input: RulePackReleaseResolutionRequestV0,
) -> None:
    outcome = resolve_executable_rule_pack(registry(), resolution_input)
    assert outcome.status is RulePackReleaseResolutionStatus.NOT_FOUND
    assert outcome.not_found_record is not None
    assert outcome.executable_rule_pack is None
    assert outcome.resolution_record is None
    assert outcome.blocking_findings == ()


def test_inactive_entry_is_not_found() -> None:
    entry = registry_entry(activation_status=RulePackReleaseActivationStatus.INACTIVE)
    outcome = resolve_executable_rule_pack(registry((entry,)), resolution_request())
    assert outcome.status is RulePackReleaseResolutionStatus.NOT_FOUND


def test_overlapping_active_entries_are_blocked_without_partial_artifacts() -> None:
    first = registry_entry(registry_entry_id="entry-a")
    second = registry_entry(registry_entry_id="entry-b")
    outcome = resolve_executable_rule_pack(
        registry((first, second)), resolution_request()
    )
    assert outcome.status is RulePackReleaseResolutionStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is (
        RulePackReleaseResolutionBlockingReasonCode.AMBIGUOUS_ACTIVE_RELEASE
    )
    assert outcome.executable_rule_pack is None
    assert outcome.resolution_record is None
    assert outcome.not_found_record is None


def test_any_active_overlap_blocks_even_outside_the_requested_period() -> None:
    first = registry_entry(registry_entry_id="entry-a")
    second = registry_entry(registry_entry_id="entry-b")
    outcome = resolve_executable_rule_pack(
        registry((first, second)),
        resolution_request(as_of=date(2025, 1, 1)),
    )
    assert outcome.status is RulePackReleaseResolutionStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is (
        RulePackReleaseResolutionBlockingReasonCode.ACTIVE_RELEASE_INTERVAL_OVERLAP
    )
    assert outcome.blocking_findings[0].message == BLOCKING_MESSAGES[
        RulePackReleaseResolutionBlockingReasonCode.ACTIVE_RELEASE_INTERVAL_OVERLAP
    ]


def test_overlap_for_another_measure_has_registry_incoherence_reason() -> None:
    first_release, first_pack = release_artifacts(
        release_id="release-other-001",
        measure_id="IT.PIE.OTHER",
        pack_id="IT.PIE.OTHER",
        pack_version="1.0.0",
    )
    second_release, second_pack = release_artifacts(
        release_id="release-other-002",
        measure_id="IT.PIE.OTHER",
        pack_id="IT.PIE.OTHER",
        pack_version="1.0.1",
    )
    entries = (
        registry_entry(),
        registry_entry(
            registry_entry_id="entry-other-a",
            release=first_release,
            pack=first_pack,
        ),
        registry_entry(
            registry_entry_id="entry-other-b",
            release=second_release,
            pack=second_pack,
        ),
    )
    outcome = resolve_executable_rule_pack(registry(entries), resolution_request())
    finding = outcome.blocking_findings[0]
    assert finding.reason_code is (
        RulePackReleaseResolutionBlockingReasonCode.ACTIVE_RELEASE_INTERVAL_OVERLAP
    )
    assert finding.message == BLOCKING_MESSAGES[finding.reason_code]


def test_applicable_overlap_uses_exact_ambiguity_reason_and_message() -> None:
    first = registry_entry(registry_entry_id="entry-a")
    second = registry_entry(registry_entry_id="entry-b")
    outcome = resolve_executable_rule_pack(
        registry((first, second)), resolution_request()
    )
    finding = outcome.blocking_findings[0]
    assert finding.reason_code is (
        RulePackReleaseResolutionBlockingReasonCode.AMBIGUOUS_ACTIVE_RELEASE
    )
    assert finding.message == BLOCKING_MESSAGES[finding.reason_code]


def test_hash_coherent_activation_before_release_is_blocked() -> None:
    original = registry_entry()
    values = {
        name: getattr(original, name)
        for name in RulePackReleaseRegistryEntryV0.model_fields
        if name != "registry_entry_sha256"
    }
    values["active_from"] = date(2026, 7, 30)
    hostile_entry = RulePackReleaseRegistryEntryV0.model_construct(
        **values,
        registry_entry_sha256=(
            rule_pack_release_registry_entry_record_sha256(**values)
        ),
    )
    registry_values = {
        "schema_version": "afos.rule-pack-release-registry/v0",
        "registry_id": "rule-pack-registry-gate0",
        "entries": (hostile_entry,),
    }
    hostile_registry = RulePackReleaseRegistryV0.model_construct(
        **registry_values,
        registry_sha256=rule_pack_release_registry_record_sha256(**registry_values),
    )
    outcome = resolve_executable_rule_pack(hostile_registry, resolution_request())
    assert outcome.status is RulePackReleaseResolutionStatus.BLOCKED
    assert outcome.executable_rule_pack is None


def _registry_at_cumulative_rule_count(rule_count: int) -> RulePackReleaseRegistryV0:
    first_count = min(rule_count, MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES)
    first_release, first_pack = release_artifacts(
        rule_count=first_count,
        release_id="release-limit-primary",
        pack_version="1.0.0",
    )
    entries = [
        registry_entry(
            registry_entry_id="entry-limit-primary",
            activation_status=RulePackReleaseActivationStatus.INACTIVE,
            release=first_release,
            pack=first_pack,
        )
    ]
    if rule_count > first_count:
        second_release, second_pack = release_artifacts(
            rule_count=rule_count - first_count,
            release_id="release-limit-overflow",
            pack_version="1.0.1",
        )
        entries.append(
            registry_entry(
                registry_entry_id="entry-limit-overflow",
                activation_status=RulePackReleaseActivationStatus.INACTIVE,
                release=second_release,
                pack=second_pack,
            )
        )
    return registry(tuple(entries))


def _constructed_entry_with_counts(
    *, transition_count: int, executable_entry_count: int
) -> RulePackReleaseRegistryEntryV0:
    original = registry_entry()
    release_values = {
        name: getattr(original.rule_pack_release, name)
        for name in type(original.rule_pack_release).model_fields
    }
    release_values["transitions"] = tuple(
        original.rule_pack_release.transitions[0] for _ in range(transition_count)
    )
    hostile_release = type(original.rule_pack_release).model_construct(**release_values)
    pack_values = {
        name: getattr(original.executable_rule_pack, name)
        for name in type(original.executable_rule_pack).model_fields
    }
    pack_values["entries"] = tuple(
        original.executable_rule_pack.entries[0]
        for _ in range(executable_entry_count)
    )
    hostile_pack = type(original.executable_rule_pack).model_construct(**pack_values)
    entry_values = {
        name: getattr(original, name)
        for name in RulePackReleaseRegistryEntryV0.model_fields
    }
    entry_values.update(
        rule_pack_release=hostile_release,
        executable_rule_pack=hostile_pack,
    )
    return RulePackReleaseRegistryEntryV0.model_construct(**entry_values)


def _constructed_registry(
    entries: tuple[RulePackReleaseRegistryEntryV0, ...],
) -> RulePackReleaseRegistryV0:
    original = registry()
    return RulePackReleaseRegistryV0.model_construct(
        schema_version=original.schema_version,
        registry_id=original.registry_id,
        entries=entries,
        registry_sha256=original.registry_sha256,
    )


def test_cumulative_rule_limit_exactly_is_accepted() -> None:
    snapshot = _registry_at_cumulative_rule_count(
        MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES
    )
    outcome = resolve_executable_rule_pack(snapshot, resolution_request())
    assert outcome.status is RulePackReleaseResolutionStatus.NOT_FOUND


def test_cumulative_rule_limit_plus_one_is_blocked() -> None:
    snapshot = _registry_at_cumulative_rule_count(
        MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES + 1
    )
    outcome = resolve_executable_rule_pack(snapshot, resolution_request())
    assert outcome.status is RulePackReleaseResolutionStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is (
        RulePackReleaseResolutionBlockingReasonCode.REGISTRY_RULE_LIMIT_EXCEEDED
    )


@pytest.mark.parametrize(
    ("case_name", "expected_code"),
    [
        (
            "entry-limit",
            RulePackReleaseResolutionBlockingReasonCode.REGISTRY_ENTRY_LIMIT_EXCEEDED,
        ),
        (
            "transition-limit",
            RulePackReleaseResolutionBlockingReasonCode.INPUT_REGISTRY_INCOHERENT,
        ),
        (
            "count-mismatch",
            RulePackReleaseResolutionBlockingReasonCode.INPUT_REGISTRY_INCOHERENT,
        ),
        (
            "pack-entry-limit",
            RulePackReleaseResolutionBlockingReasonCode.REGISTRY_RULE_LIMIT_EXCEEDED,
        ),
        (
            "cumulative-limit",
            RulePackReleaseResolutionBlockingReasonCode.REGISTRY_RULE_LIMIT_EXCEEDED,
        ),
    ],
)
def test_preflight_failures_precede_serialization_hashing_and_record_build(
    monkeypatch: pytest.MonkeyPatch,
    case_name: str,
    expected_code: RulePackReleaseResolutionBlockingReasonCode,
) -> None:
    marker = "SENSITIVE-LIMIT-MARKER"
    original_entry = registry_entry()
    if case_name == "entry-limit":
        snapshot = _constructed_registry(
            tuple(original_entry for _ in range(MAX_REGISTRY_ENTRIES + 1))
        )
    elif case_name == "transition-limit":
        snapshot = _constructed_registry(
            (
                _constructed_entry_with_counts(
                    transition_count=MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES + 1,
                    executable_entry_count=1,
                ),
            )
        )
    elif case_name == "count-mismatch":
        snapshot = _constructed_registry(
            (_constructed_entry_with_counts(transition_count=2, executable_entry_count=1),)
        )
    elif case_name == "pack-entry-limit":
        snapshot = _constructed_registry(
            (
                _constructed_entry_with_counts(
                    transition_count=MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES + 1,
                    executable_entry_count=MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES + 1,
                ),
            )
        )
    else:
        oversized = _registry_at_cumulative_rule_count(
            MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES + 1
        )
        snapshot = RulePackReleaseRegistryV0.model_construct(
            schema_version=oversized.schema_version,
            registry_id="rule-pack-registry-gate0",
            entries=oversized.entries,
            registry_sha256="0" * 64,
        )
    request = resolution_request()

    def forbidden(*args: object, **kwargs: object) -> None:
        raise RuntimeError(marker)

    monkeypatch.setattr(RulePackReleaseRegistryV0, "model_dump_json", forbidden)
    monkeypatch.setattr(
        "afos_api.rule_packs.release_registry.rule_pack_release_registry_sha256",
        forbidden,
    )
    monkeypatch.setattr(
        "afos_api.rule_packs.release_registry.rule_pack_release_resolution_record_sha256",
        forbidden,
    )
    monkeypatch.setattr(
        "afos_api.rule_packs.release_registry.rule_pack_release_not_found_record_sha256",
        forbidden,
    )
    for function_name in (
        "rule_pack_release_registry_entry_sha256",
        "executable_rule_catalog_sha256",
        "rule_pack_release_sha256",
        "executable_rule_pack_sha256",
        "executable_rule_sha256",
    ):
        monkeypatch.setattr(
            f"afos_api.rule_packs.release_registry.{function_name}", forbidden
        )
    outcome = resolve_executable_rule_pack(snapshot, request)
    assert outcome.status is RulePackReleaseResolutionStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is expected_code
    assert marker not in outcome.model_dump_json()


@pytest.mark.parametrize(
    "field",
    [
        "draft_pack_semantic_sha256",
        "release_sha256",
        "executable_catalog_sha256",
        "executable_rule_pack_sha256",
    ],
)
def test_tampered_pack_hashes_are_blocked(field: str) -> None:
    entry = registry_entry()
    pack_payload = entry.executable_rule_pack.model_dump()
    pack_payload[field] = "f" * 64
    hostile_pack = type(entry.executable_rule_pack).model_construct(**pack_payload)
    entry_payload = entry.model_dump()
    entry_payload["executable_rule_pack"] = hostile_pack
    hostile_entry = RulePackReleaseRegistryEntryV0.model_construct(**entry_payload)
    snapshot_payload = registry().model_dump()
    snapshot_payload["entries"] = (hostile_entry,)
    hostile_registry = RulePackReleaseRegistryV0.model_construct(**snapshot_payload)
    outcome = resolve_executable_rule_pack(hostile_registry, resolution_request())
    assert outcome.status is RulePackReleaseResolutionStatus.BLOCKED
    assert outcome.executable_rule_pack is None


@pytest.mark.parametrize(
    "field", ["draft_pack_semantic_sha256", "release_sha256"]
)
def test_tampered_release_or_provenance_is_blocked(field: str) -> None:
    entry = registry_entry()
    release_payload = entry.rule_pack_release.model_dump()
    release_payload[field] = "e" * 64
    hostile_release = type(entry.rule_pack_release).model_construct(**release_payload)
    entry_payload = entry.model_dump()
    entry_payload["rule_pack_release"] = hostile_release
    hostile_entry = RulePackReleaseRegistryEntryV0.model_construct(**entry_payload)
    snapshot_payload = registry().model_dump()
    snapshot_payload["entries"] = (hostile_entry,)
    hostile_registry = RulePackReleaseRegistryV0.model_construct(**snapshot_payload)
    outcome = resolve_executable_rule_pack(hostile_registry, resolution_request())
    assert outcome.status is RulePackReleaseResolutionStatus.BLOCKED
    assert outcome.executable_rule_pack is None


def test_hash_coherent_metadata_attack_is_blocked() -> None:
    entry = registry_entry()
    values = {
        name: getattr(entry, name)
        for name in RulePackReleaseRegistryEntryV0.model_fields
        if name != "registry_entry_sha256"
    }
    values["release_id"] = "attacker-release"
    values["registry_entry_sha256"] = (
        rule_pack_release_registry_entry_record_sha256(**values)
    )
    hostile_entry = RulePackReleaseRegistryEntryV0.model_construct(**values)
    registry_values = {
        "schema_version": "afos.rule-pack-release-registry/v0",
        "registry_id": "rule-pack-registry-gate0",
        "entries": (hostile_entry,),
    }
    hostile_registry = RulePackReleaseRegistryV0.model_construct(
        **registry_values,
        registry_sha256=rule_pack_release_registry_record_sha256(**registry_values),
    )
    outcome = resolve_executable_rule_pack(hostile_registry, resolution_request())
    assert outcome.status is RulePackReleaseResolutionStatus.BLOCKED


def test_hash_coherent_catalog_attack_is_blocked_by_release_binding() -> None:
    original = registry_entry()
    changed_pack = rebound_first_rule(
        original.executable_rule_pack, title="Hash-coherent attacker title"
    )
    values = {
        name: getattr(original, name)
        for name in RulePackReleaseRegistryEntryV0.model_fields
        if name != "registry_entry_sha256"
    }
    values.update(
        executable_rule_pack=changed_pack,
        executable_rule_pack_sha256=changed_pack.executable_rule_pack_sha256,
    )
    hostile_entry = RulePackReleaseRegistryEntryV0.model_construct(
        **values,
        registry_entry_sha256=(
            rule_pack_release_registry_entry_record_sha256(**values)
        ),
    )
    registry_values = {
        "schema_version": "afos.rule-pack-release-registry/v0",
        "registry_id": "rule-pack-registry-gate0",
        "entries": (hostile_entry,),
    }
    hostile_registry = RulePackReleaseRegistryV0.model_construct(
        **registry_values,
        registry_sha256=rule_pack_release_registry_record_sha256(**registry_values),
    )
    outcome = resolve_executable_rule_pack(hostile_registry, resolution_request())
    assert outcome.status is RulePackReleaseResolutionStatus.BLOCKED
    assert outcome.executable_rule_pack is None


@pytest.mark.parametrize("target", ["registry", "request", "context"])
def test_subclasses_are_blocked(target: str) -> None:
    snapshot = registry()
    request = resolution_request()
    if target == "registry":
        class RegistrySubclass(RulePackReleaseRegistryV0):
            pass

        snapshot = RegistrySubclass.model_validate(snapshot.model_dump())
    elif target == "request":
        class RequestSubclass(RulePackReleaseResolutionRequestV0):
            pass

        request = RequestSubclass.model_validate(request.model_dump())
    else:
        class ContextSubclass(EvaluationContext):
            pass

        request = RulePackReleaseResolutionRequestV0.model_construct(
            measure_id=request.measure_id,
            measure_version=request.measure_version,
            evaluation_context=ContextSubclass.model_validate(
                request.evaluation_context.model_dump()
            ),
        )
    outcome = resolve_executable_rule_pack(snapshot, request)
    assert outcome.status is RulePackReleaseResolutionStatus.BLOCKED


def test_hostile_objects_and_sensitive_exceptions_are_sanitized() -> None:
    marker = "SENSITIVE-MARKER"

    class Hostile:
        @property
        def entries(self) -> object:
            raise RuntimeError(marker)

    outcome = resolve_executable_rule_pack(Hostile(), resolution_request())  # type: ignore[arg-type]
    rendered = outcome.model_dump_json()
    assert outcome.status is RulePackReleaseResolutionStatus.BLOCKED
    assert marker not in rendered


def test_resolution_is_deterministic_and_inputs_remain_immutable() -> None:
    snapshot = registry()
    request = resolution_request()
    before_registry = snapshot.model_dump_json()
    before_request = request.model_dump_json()
    first = resolve_executable_rule_pack(snapshot, request)
    second = resolve_executable_rule_pack(snapshot, request)
    assert first == second
    assert snapshot.model_dump_json() == before_registry
    assert request.model_dump_json() == before_request


def test_registry_does_not_call_forbidden_workflows(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("forbidden workflow called")

    monkeypatch.setattr("afos_api.rule_packs.release.build_publication_release", forbidden)
    monkeypatch.setattr(
        "afos_api.rule_packs.runtime_evaluation.evaluate_executable_rule_pack",
        forbidden,
    )
    outcome = resolve_executable_rule_pack(registry(), resolution_request())
    assert outcome.status is RulePackReleaseResolutionStatus.RESOLVED
