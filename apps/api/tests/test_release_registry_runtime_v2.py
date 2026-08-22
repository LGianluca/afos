from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta, timezone

import pytest
import test_release_registry_governance as registry_tests

from app.models.approval_governance import AssuranceLevel, GovernanceProfile
from app.api.rule_packs.release_registry_activation_v2 import (
    RegistryActivationBlockingReasonV1,
    RegistryActivationStatusV1,
    RulePackReleaseActivationRecordV1,
    activate_governed_registry_entry_v2,
)
from app.api.rule_packs.release_registry_governance import (
    RulePackReleaseRegistryEntryV2,
    RulePackReleaseRegistryV2,
    build_governed_registry_genesis_v2,
    registry_entry_v2_record_sha256,
    registry_v2_record_sha256,
)
from app.api.rule_packs.release_registry_loader_v2 import (
    MAX_SERIALIZED_REGISTRY_BYTES_V2,
    GovernedRegistryV2LoaderError,
    GovernedRegistryV2LoaderReason,
    load_governed_registry_v2_json,
    preflight_governed_registry_v2,
)
from app.api.rule_packs.release_registry_resolution_v2 import (
    RulePackReleaseNotFoundReasonV2,
    RulePackReleaseResolutionBlockingReasonV2,
    RulePackReleaseResolutionStatusV2,
    resolve_executable_rule_pack_v2,
)


def _utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


@pytest.fixture()
def source_registry(tmp_path) -> RulePackReleaseRegistryV2:
    approval, release, pack = registry_tests.artifacts(tmp_path)
    return build_governed_registry_genesis_v2(
        approval,
        release,
        pack,
        registry_entry_id="runtime-entry-001",
        registry_id="runtime-registry-001",
        registered_at=_utc("2026-07-31T16:00:00Z"),
    )


def _activation_args(registry: RulePackReleaseRegistryV2, **changes):
    entry = registry.entries[0]
    values = {
        "expected_source_registry_sha256": registry.registry_sha256,
        "registry_entry_id": entry.registry_entry_id,
        "result_registry_id": "runtime-registry-002",
        "activation_record_id": "runtime-activation-001",
        "activation_decision_record_id": "runtime-activation-decision-001",
        "activated_by": "runtime-operator-001",
        "governance_profile": GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
        "assurance_level": AssuranceLevel.HUMAN_CONFIRMED,
        "activated_at": _utc("2026-07-31T17:00:00Z"),
        "active_from": _utc("2026-08-01T00:00:00Z"),
        "active_to": None,
        "expected_release_sha256": entry.release_sha256,
        "expected_executable_catalog_sha256": (
            entry.executable_rule_pack.executable_catalog_sha256
        ),
        "expected_executable_rule_pack_sha256": entry.executable_rule_pack_sha256,
    }
    values.update(changes)
    return values


def _activate(registry: RulePackReleaseRegistryV2, **changes):
    return activate_governed_registry_entry_v2(registry, **_activation_args(registry, **changes))


def _oracle(kind: str, schema: str, payload: object) -> str:
    envelope = {
        "hash_contract": "afos.sha256/v0",
        "artifact_type": kind,
        "schema_version": schema,
        "payload": payload,
    }
    encoded = json.dumps(
        envelope,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def _activation_projection(values: dict[str, object]) -> dict[str, object]:
    projected = dict(values)
    for name in ("activated_at", "active_from", "active_to"):
        value = values[name]
        projected[name] = None if value is None else value.strftime("%Y-%m-%dT%H:%M:%SZ")
    return projected


def test_activation_is_immutable_exact_and_independently_hashed(source_registry) -> None:
    before_json = source_registry.model_dump_json()
    outcome = _activate(source_registry)
    assert outcome.status is RegistryActivationStatusV1.ACTIVATED
    assert type(outcome.activation_record) is RulePackReleaseActivationRecordV1
    assert outcome.activated_registry is not None
    before = source_registry.entries[0]
    after = outcome.activated_registry.entries[0]
    assert source_registry.model_dump_json() == before_json
    assert after.registry_entry_id == before.registry_entry_id
    assert after.registry_entry_sha256 != before.registry_entry_sha256
    assert outcome.activated_registry.registry_id != source_registry.registry_id
    assert (after.approval_record, after.rule_pack_release, after.executable_rule_pack) == (
        before.approval_record,
        before.rule_pack_release,
        before.executable_rule_pack,
    )
    record = outcome.activation_record
    values = record.model_dump(mode="python", exclude={"activation_record_sha256"})
    assert record.activation_record_sha256 == _oracle(
        "rule-pack-release-registry-activation-record",
        record.schema_version,
        _activation_projection(values),
    )


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (
            {"expected_source_registry_sha256": "0" * 64},
            RegistryActivationBlockingReasonV1.SOURCE_REGISTRY_FINGERPRINT_MISMATCH,
        ),
        (
            {"registry_entry_id": "missing-entry"},
            RegistryActivationBlockingReasonV1.TARGET_REGISTRY_ENTRY_NOT_FOUND,
        ),
        (
            {"result_registry_id": "runtime-registry-001"},
            RegistryActivationBlockingReasonV1.ACTIVATION_METADATA_INVALID,
        ),
        (
            {"active_from": _utc("2026-07-31T16:30:00Z")},
            RegistryActivationBlockingReasonV1.ACTIVATION_METADATA_INVALID,
        ),
        (
            {"expected_executable_rule_pack_sha256": "0" * 64},
            RegistryActivationBlockingReasonV1.ARTIFACT_BINDING_MISMATCH,
        ),
    ],
)
def test_activation_reason_codes_are_publicly_reachable(source_registry, change, reason) -> None:
    assert _activate(source_registry, **change).blocking_reason is reason


def test_empty_and_already_active_are_blocked(source_registry) -> None:
    empty_values = {
        "schema_version": "afos.rule-pack-release-registry/v2",
        "registry_id": "empty-registry",
        "entries": (),
    }
    empty = RulePackReleaseRegistryV2(
        **empty_values, registry_sha256=registry_v2_record_sha256(**empty_values)
    )
    assert (
        activate_governed_registry_entry_v2(
            empty,
            **_activation_args(
                source_registry,
                expected_source_registry_sha256=empty.registry_sha256,
            ),
        ).blocking_reason
        is RegistryActivationBlockingReasonV1.TARGET_REGISTRY_ENTRY_NOT_FOUND
    )
    active = _activate(source_registry).activated_registry
    assert active is not None
    assert (
        _activate(
            active,
            expected_source_registry_sha256=active.registry_sha256,
            result_registry_id="runtime-registry-003",
        ).blocking_reason
        is RegistryActivationBlockingReasonV1.REGISTRY_ENTRY_ALREADY_ACTIVE
    )


def test_model_construct_subclass_and_hybrid_fail_closed(source_registry) -> None:
    class ForeignRegistry(RulePackReleaseRegistryV2):
        pass

    subclass = ForeignRegistry.model_validate(source_registry.model_dump(mode="python"))
    assert (
        _activate(subclass).blocking_reason
        is RegistryActivationBlockingReasonV1.INPUT_REGISTRY_INCOHERENT
    )
    malformed = RulePackReleaseRegistryV2.model_construct(
        **{**source_registry.__dict__, "entries": [source_registry.entries[0]]}
    )
    assert (
        _activate(malformed).blocking_reason
        is RegistryActivationBlockingReasonV1.INPUT_REGISTRY_INCOHERENT
    )


def test_multi_entry_activation_preserves_other_entries_and_blocks_overlap(
    source_registry, tmp_path
) -> None:
    approval, release, pack = registry_tests.artifacts(
        tmp_path / "second",
        release_id="release-governed-002",
        approval_record_id="approval-governance-002",
    )
    release, pack = registry_tests._rebind_release_pack_version(release, pack, pack_version="9.9.9")
    second = build_governed_registry_genesis_v2(
        approval,
        release,
        pack,
        registry_entry_id="runtime-entry-002",
        registry_id="unused-registry",
        registered_at=_utc("2026-07-31T16:30:00Z"),
    ).entries[0]
    values = {
        "schema_version": "afos.rule-pack-release-registry/v2",
        "registry_id": "multi-registry-001",
        "entries": tuple(
            sorted(
                (source_registry.entries[0], second),
                key=lambda item: (
                    item.measure_id,
                    item.measure_version,
                    item.registered_at,
                    item.registry_entry_id,
                ),
            )
        ),
    }
    multi = RulePackReleaseRegistryV2(**values, registry_sha256=registry_v2_record_sha256(**values))
    second_outcome = activate_governed_registry_entry_v2(
        multi,
        **_activation_args(
            multi,
            registry_entry_id=second.registry_entry_id,
            result_registry_id="multi-registry-002",
            expected_release_sha256=second.release_sha256,
            expected_executable_catalog_sha256=(
                second.executable_rule_pack.executable_catalog_sha256
            ),
            expected_executable_rule_pack_sha256=second.executable_rule_pack_sha256,
        ),
    )
    assert second_outcome.status is RegistryActivationStatusV1.ACTIVATED
    active_multi = second_outcome.activated_registry
    assert active_multi is not None
    assert active_multi.entries[0] == multi.entries[0]
    first_outcome = activate_governed_registry_entry_v2(
        active_multi,
        **_activation_args(
            active_multi,
            registry_entry_id=source_registry.entries[0].registry_entry_id,
            result_registry_id="multi-registry-003",
            expected_release_sha256=source_registry.entries[0].release_sha256,
            expected_executable_catalog_sha256=(
                source_registry.entries[0].executable_rule_pack.executable_catalog_sha256
            ),
            expected_executable_rule_pack_sha256=(
                source_registry.entries[0].executable_rule_pack_sha256
            ),
        ),
    )
    assert (
        first_outcome.blocking_reason
        is RegistryActivationBlockingReasonV1.ACTIVE_RELEASE_INTERVAL_OVERLAP
    )


def test_loader_round_trip_and_schema_separation(source_registry) -> None:
    payload = source_registry.model_dump_json().encode()
    assert load_governed_registry_v2_json(payload) == source_registry
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        load_governed_registry_v2_json(b'{"schema_version":"afos.rule-pack-release-registry/v1"}')
    assert error.value.code is GovernedRegistryV2LoaderReason.UNSUPPORTED_REGISTRY_SCHEMA


@pytest.mark.parametrize(
    "payload",
    [
        b"\xef\xbb\xbf{}",
        b'{"schema_version":"afos.rule-pack-release-registry/v2","entries":[],"entries":[]}',
        b'{"schema_version":"afos.rule-pack-release-registry/v2","entries":[],"x":1.0}',
        b'{"schema_version":"afos.rule-pack-release-registry/v2","entries":[],"x":1e2}',
        b'{"schema_version":"afos.rule-pack-release-registry/v2","entries":[]} trailing',
        b'{"schema_version":"afos.rule-pack-release-registry/v2","entries":[],"x":NaN}',
        b'{"schema_version":"afos.rule-pack-release-registry/v2","entries":[],"x":Infinity}',
        b'{"schema_version":"afos.rule-pack-release-registry/v2","entries":[],"x":-Infinity}',
        b'{"schema_version":"afos.rule-pack-release-registry/v2","entries":[],"x":{"a":1,"a":2}}',
    ],
)
def test_loader_rejects_restricted_json(payload) -> None:
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        load_governed_registry_v2_json(payload)
    assert error.value.code is GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_INVALID


def test_typed_preflight_rejects_a_foreign_graph_type() -> None:
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        preflight_governed_registry_v2(object())
    assert error.value.code is GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT


@pytest.mark.parametrize("signal", (KeyboardInterrupt, SystemExit, MemoryError))
def test_typed_preflight_propagates_control_flow_exceptions(
    source_registry, monkeypatch, signal
) -> None:
    import app.api.rule_packs.release_registry_loader_v2 as loader

    calls = 0

    def interrupt(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise signal

    monkeypatch.setattr(loader.RulePackReleaseRegistryV2, "model_validate_json", interrupt)
    with pytest.raises(signal):
        preflight_governed_registry_v2(source_registry)
    assert calls == 1


def test_loader_byte_limit_is_inclusive(source_registry, monkeypatch) -> None:
    import app.api.rule_packs.release_registry_loader_v2 as loader

    payload = source_registry.model_dump_json().encode()
    monkeypatch.setattr(loader, "MAX_SERIALIZED_REGISTRY_BYTES_V2", len(payload))
    assert load_governed_registry_v2_json(payload) == source_registry
    monkeypatch.setattr(loader, "MAX_SERIALIZED_REGISTRY_BYTES_V2", len(payload) - 1)
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        load_governed_registry_v2_json(payload)
    assert error.value.code is GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_LIMIT_EXCEEDED
    assert MAX_SERIALIZED_REGISTRY_BYTES_V2 == 4 * 1024 * 1024


def test_typed_preflight_entry_limit_1000_and_1001(source_registry) -> None:
    at_limit = RulePackReleaseRegistryV2.model_construct(
        **{**source_registry.__dict__, "entries": source_registry.entries * 1000}
    )
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        preflight_governed_registry_v2(at_limit)
    assert error.value.code is GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT
    oversized = RulePackReleaseRegistryV2.model_construct(
        **{**source_registry.__dict__, "entries": source_registry.entries * 1001}
    )
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        preflight_governed_registry_v2(oversized)
    assert error.value.code is GovernedRegistryV2LoaderReason.REGISTRY_ENTRY_LIMIT_EXCEEDED


def test_loader_real_byte_depth_node_and_integer_boundaries() -> None:
    exact_bytes = b" " * (MAX_SERIALIZED_REGISTRY_BYTES_V2 - 1) + b"0"
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        load_governed_registry_v2_json(exact_bytes)
    assert error.value.code is GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_INVALID
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        load_governed_registry_v2_json(exact_bytes + b" ")
    assert error.value.code is GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_LIMIT_EXCEEDED

    depth_32 = b"[" * 31 + b"0" + b"]" * 31
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        load_governed_registry_v2_json(depth_32)
    assert error.value.code is GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_INVALID
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        load_governed_registry_v2_json(b"[" + depth_32 + b"]")
    assert error.value.code is GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_LIMIT_EXCEEDED
    nodes_100000 = b"[" + b",".join([b"0"] * 99_999) + b"]"
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        load_governed_registry_v2_json(nodes_100000)
    assert error.value.code is GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_INVALID
    nodes_100001 = nodes_100000[:-1] + b",0]"
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        load_governed_registry_v2_json(nodes_100001)
    assert error.value.code is GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_LIMIT_EXCEEDED

    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        load_governed_registry_v2_json(b"1" * 100)
    assert error.value.code is GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_INVALID
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        load_governed_registry_v2_json(b"1" * 101)
    assert error.value.code is GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_LIMIT_EXCEEDED


@pytest.mark.parametrize(
    ("payload", "reason", "message"),
    [
        (
            b"[" * 2000 + b"0" + b"]" * 2000,
            GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_LIMIT_EXCEEDED,
            "serialized registry limit exceeded",
        ),
        (
            b"[" * 2000 + b"0",
            GovernedRegistryV2LoaderReason.SERIALIZED_REGISTRY_INVALID,
            "serialized registry invalid",
        ),
    ],
)
def test_loader_pathological_depth_2000_fails_closed_before_model_validation(
    monkeypatch, payload, reason, message
) -> None:
    calls = 0

    def unexpected_model_validation(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise AssertionError("model validation must not run after pathological parser failure")

    monkeypatch.setattr(
        RulePackReleaseRegistryV2,
        "model_validate_json",
        unexpected_model_validation,
    )
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        load_governed_registry_v2_json(payload)
    assert error.value.code is reason
    assert str(error.value) == message
    assert calls == 0


def test_typed_preflight_fully_revalidates_adversarial_graphs(source_registry) -> None:
    entry = source_registry.entries[0]
    pack = entry.executable_rule_pack
    bad_entry_hash = RulePackReleaseRegistryEntryV2.model_construct(
        **{**entry.__dict__, "registry_entry_sha256": "0" * 64}
    )
    bad_binding = RulePackReleaseRegistryEntryV2.model_construct(
        **{**entry.__dict__, "measure_id": "foreign-measure"}
    )
    bad_pack = type(pack).model_construct(**{**pack.__dict__, "entries": list(pack.entries)})
    bad_nested = RulePackReleaseRegistryEntryV2.model_construct(
        **{**entry.__dict__, "executable_rule_pack": bad_pack}
    )
    changed_id_values = {**entry.__dict__, "registry_entry_id": "zz-runtime-entry"}
    changed_id_values.pop("registry_entry_sha256")
    changed_id = RulePackReleaseRegistryEntryV2(
        **changed_id_values,
        registry_entry_sha256=registry_entry_v2_record_sha256(**changed_id_values),
    )
    active = _activate(source_registry).activated_registry
    assert active is not None
    active_entry = active.entries[0]
    overlapping_values = {
        **active_entry.__dict__,
        "registry_entry_id": "overlapping-entry",
    }
    overlapping_values.pop("registry_entry_sha256")
    overlapping = RulePackReleaseRegistryEntryV2(
        **overlapping_values,
        registry_entry_sha256=registry_entry_v2_record_sha256(**overlapping_values),
    )
    cases = (
        RulePackReleaseRegistryV2.model_construct(
            **{**source_registry.__dict__, "registry_sha256": "0" * 64}
        ),
        RulePackReleaseRegistryV2.model_construct(
            **{**source_registry.__dict__, "entries": (bad_entry_hash,)}
        ),
        RulePackReleaseRegistryV2.model_construct(
            **{**source_registry.__dict__, "entries": (bad_binding,)}
        ),
        RulePackReleaseRegistryV2.model_construct(
            **{**source_registry.__dict__, "entries": (bad_nested,)}
        ),
        RulePackReleaseRegistryV2.model_construct(
            **{**source_registry.__dict__, "entries": (changed_id, entry)}
        ),
        RulePackReleaseRegistryV2.model_construct(
            **{**source_registry.__dict__, "entries": (entry, entry)}
        ),
        RulePackReleaseRegistryV2.model_construct(
            **{**source_registry.__dict__, "entries": (entry, changed_id)}
        ),
        RulePackReleaseRegistryV2.model_construct(
            **{**active.__dict__, "entries": (active_entry, overlapping)}
        ),
    )
    for graph in cases:
        with pytest.raises(GovernedRegistryV2LoaderError) as error:
            preflight_governed_registry_v2(graph)
        assert error.value.code is GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT


def test_typed_preflight_rule_limit_100000_and_100001(source_registry) -> None:
    entry = source_registry.entries[0]
    pack = entry.executable_rule_pack
    release = entry.rule_pack_release
    hundred_rules = (pack.entries * 100)[:100]
    hundred_transitions = (release.transitions * 100)[:100]
    hundred_pack = type(pack).model_construct(**{**pack.__dict__, "entries": hundred_rules})
    hundred_release = type(release).model_construct(
        **{**release.__dict__, "transitions": hundred_transitions}
    )
    hundred_entry = RulePackReleaseRegistryEntryV2.model_construct(
        **{
            **entry.__dict__,
            "rule_pack_release": hundred_release,
            "executable_rule_pack": hundred_pack,
        }
    )
    at_limit = RulePackReleaseRegistryV2.model_construct(
        **{**source_registry.__dict__, "entries": (hundred_entry,) * 1000}
    )
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        preflight_governed_registry_v2(at_limit)
    assert error.value.code is GovernedRegistryV2LoaderReason.REGISTRY_GRAPH_INCOHERENT
    hundred_one_rules = (pack.entries * 101)[:101]
    hundred_one_transitions = (release.transitions * 101)[:101]
    hundred_one_pack = type(pack).model_construct(**{**pack.__dict__, "entries": hundred_one_rules})
    hundred_one_release = type(release).model_construct(
        **{**release.__dict__, "transitions": hundred_one_transitions}
    )
    hundred_one_entry = RulePackReleaseRegistryEntryV2.model_construct(
        **{
            **entry.__dict__,
            "rule_pack_release": hundred_one_release,
            "executable_rule_pack": hundred_one_pack,
        }
    )
    over_limit = RulePackReleaseRegistryV2.model_construct(
        **{**source_registry.__dict__, "entries": (hundred_entry,) * 999 + (hundred_one_entry,)}
    )
    with pytest.raises(GovernedRegistryV2LoaderError) as error:
        preflight_governed_registry_v2(over_limit)
    assert error.value.code is GovernedRegistryV2LoaderReason.REGISTRY_RULE_LIMIT_EXCEEDED


def test_resolver_half_open_open_ended_and_versions(source_registry) -> None:
    active = _activate(source_registry).activated_registry
    assert active is not None
    before = resolve_executable_rule_pack_v2(
        active,
        measure_id=active.entries[0].measure_id,
        measure_version=active.entries[0].measure_version,
        as_of=_utc("2026-07-31T23:59:59Z"),
    )
    assert before.status is RulePackReleaseResolutionStatusV2.NOT_FOUND
    assert (
        before.not_found_record.reason_code
        is RulePackReleaseNotFoundReasonV2.NO_APPLICABLE_ACTIVE_RELEASE
    )
    at_start = resolve_executable_rule_pack_v2(
        active,
        measure_id=active.entries[0].measure_id,
        measure_version=active.entries[0].measure_version,
        as_of=_utc("2026-08-01T00:00:00Z"),
    )
    assert at_start.status is RulePackReleaseResolutionStatusV2.RESOLVED
    assert at_start.executable_rule_pack == active.entries[0].executable_rule_pack
    wrong_version = resolve_executable_rule_pack_v2(
        active,
        measure_id=active.entries[0].measure_id,
        measure_version="foreign-version",
        as_of=_utc("2027-01-01T00:00:00Z"),
    )
    assert wrong_version.status is RulePackReleaseResolutionStatusV2.NOT_FOUND


def test_resolver_finite_active_to_is_exclusive(source_registry) -> None:
    active = _activate(source_registry, active_to=_utc("2026-08-02T00:00:00Z")).activated_registry
    assert active is not None
    entry = active.entries[0]
    just_before = resolve_executable_rule_pack_v2(
        active,
        measure_id=entry.measure_id,
        measure_version=entry.measure_version,
        as_of=_utc("2026-08-01T23:59:59Z"),
    )
    at_end = resolve_executable_rule_pack_v2(
        active,
        measure_id=entry.measure_id,
        measure_version=entry.measure_version,
        as_of=_utc("2026-08-02T00:00:00Z"),
    )
    assert just_before.status is RulePackReleaseResolutionStatusV2.RESOLVED
    assert at_end.status is RulePackReleaseResolutionStatusV2.NOT_FOUND


def test_resolver_incoherent_registry_and_request_are_blocked(source_registry) -> None:
    bad_registry = RulePackReleaseRegistryV2.model_construct(
        **{**source_registry.__dict__, "entries": list(source_registry.entries)}
    )
    assert (
        resolve_executable_rule_pack_v2(
            bad_registry,
            measure_id="measure",
            measure_version="version",
            as_of=_utc("2026-08-01T00:00:00Z"),
        ).blocking_reason
        is RulePackReleaseResolutionBlockingReasonV2.INPUT_REGISTRY_INCOHERENT
    )
    assert (
        resolve_executable_rule_pack_v2(
            source_registry,
            measure_id="invalid space",
            measure_version="version",
            as_of=datetime(2026, 8, 1),
        ).blocking_reason
        is RulePackReleaseResolutionBlockingReasonV2.INPUT_REQUEST_INCOHERENT
    )


def test_datetime_offsets_microseconds_and_strings_are_rejected(source_registry) -> None:
    for value in (
        datetime(2026, 8, 1),
        _utc("2026-08-01T00:00:00Z").replace(microsecond=1),
        _utc("2026-08-01T00:00:00Z").astimezone(timezone(timedelta(hours=1))),
        "2026-08-01T00:00:00Z",
    ):
        outcome = _activate(source_registry, activated_at=value)
        assert (
            outcome.blocking_reason
            is RegistryActivationBlockingReasonV1.ACTIVATION_METADATA_INVALID
        )
