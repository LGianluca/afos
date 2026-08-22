from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from enum import Enum
from pathlib import Path

import pytest
import test_iperammortamento_governed_registry as registry_tests
import test_iperammortamento_publication_approval as approval_tests
import test_iperammortamento_publication_release as release_tests
import test_release_registry_governance as generic_registry_tests
from pydantic import BaseModel

import app.api.rule_packs.iperammortamento_governed_registry_runtime as runtime
import app.api.rule_packs.iperammortamento_registry_activation_cli as activation_cli
import app.api.rule_packs.iperammortamento_registry_resolution_cli as resolution_cli
from app.models.approval_governance import AssuranceLevel, GovernanceProfile
from app.models.release_governance import ExecutableRulePackV1, RulePackReleaseV1
from app.models.release_registry import RulePackReleaseActivationStatus
from app.api.rule_packs.iperammortamento_governed_registry_runtime import (
    IperammortamentoAuthorizedResolutionOutcomeV1,
    IperammortamentoRegistryActivationInputV1,
    IperammortamentoRegistryResolutionInputV1,
    IperammortamentoRegistryRuntimeError,
    IperammortamentoRegistryRuntimeReasonCode,
    activate_iperammortamento_governed_registry,
    resolve_iperammortamento_governed_registry,
)
from app.api.rule_packs.release_governance_hashes import (
    executable_rule_pack_v1_record_sha256,
    rule_pack_release_v1_record_sha256,
)
from app.api.rule_packs.release_hashes import executable_rule_catalog_sha256
from app.api.rule_packs.release_registry_activation_v2 import (
    RegistryActivationStatusV1,
    RulePackReleaseActivationOutcomeV1,
    RulePackReleaseActivationRecordV1,
)
from app.api.rule_packs.release_registry_governance import (
    RulePackReleaseRegistryEntryV2,
    RulePackReleaseRegistryV2,
    build_governed_registry_genesis_v2,
    entry_v2_sort_key,
    parse_registry_v2_utc_timestamp,
    registry_entry_v2_record_sha256,
    registry_v2_record_sha256,
)
from app.api.rule_packs.release_registry_loader_v2 import load_governed_registry_v2_json
from app.api.rule_packs.release_registry_resolution_v2 import (
    RulePackReleaseNotFoundRecordV2,
    RulePackReleaseResolutionOutcomeV2,
    RulePackReleaseResolutionRecordV2,
    RulePackReleaseResolutionStatusV2,
    resolve_executable_rule_pack_v2,
)

ACTIVATED_ENTRY_SHA256 = "2a11e73c3aaae4ed21d83ebd164b85c8d87b19c534a2d4b61c8e6e108773021c"
ACTIVATED_REGISTRY_SHA256 = "7fcc1316adb0f79fe302734e26f0c64af64ccfb3cf3ea8f044026ef7879fdefe"
ACTIVATION_RECORD_SHA256 = "99d12fe1e5cd0de6807c9639d38c5d92640915ac1dba47cc94a6aa8b16d28425"
NOT_FOUND_RECORD_SHA256 = "d7a30e6ae3fe50985c5463badb58915e0ecee51edf2466e4930ccf1ff884d47b"
RESOLVED_RECORD_SHA256 = "7030a4c18fc62c33dcf3c25232f5cb995aa1eb2abe134bd9a8aae13b83e96214"
ACTIVATION_STDOUT_SHA256 = "6ab3bf2a7e8800e7df1e12eef58a17d313e719a026621e5f2d66539e88a62dbc"
NOT_FOUND_STDOUT_SHA256 = "f86d3689b0582b6942760297f6ea8f32fb130c301754c17611ba3073c870cf37"
RESOLVED_STDOUT_SHA256 = "ecae3c8dfb38566a0153b26587826566cccbf3cbfb0bddbba95d1c9c448d276d"


@pytest.fixture(scope="module")
def governed_runtime_chain():
    chain, approval, released, wrapper = registry_tests.governed_chain.__wrapped__()
    source = registry_tests._build(wrapper)
    return chain, approval, released, source


def _activation_args(**changes) -> dict[str, object]:
    values: dict[str, object] = {
        "expected_source_registry_sha256": runtime.EXPECTED_SOURCE_REGISTRY_SHA256,
        "expected_release_sha256": runtime.EXPECTED_RELEASE_SHA256,
        "expected_executable_catalog_sha256": runtime.EXPECTED_EXECUTABLE_CATALOG_SHA256,
        "expected_executable_rule_pack_sha256": runtime.EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
        "registry_entry_id": runtime.EXPECTED_REGISTRY_ENTRY_ID,
        "result_registry_id": runtime.EXPECTED_RESULT_REGISTRY_ID,
        "activation_record_id": runtime.EXPECTED_ACTIVATION_RECORD_ID,
        "activation_decision_record_id": runtime.EXPECTED_ACTIVATION_DECISION_RECORD_ID,
        "activated_by": runtime.EXPECTED_ACTIVATED_BY,
        "activated_at": runtime.EXPECTED_ACTIVATED_AT,
        "active_from": runtime.EXPECTED_ACTIVE_FROM,
        "active_to": None,
    }
    values.update(changes)
    return values


def _activate(source: RulePackReleaseRegistryV2, **changes) -> RulePackReleaseActivationOutcomeV1:
    wrapper = IperammortamentoRegistryActivationInputV1(registry=source)
    return activate_iperammortamento_governed_registry(wrapper, **_activation_args(**changes))


def _resolution_args(activation: RulePackReleaseActivationOutcomeV1, as_of: str, **changes):
    assert activation.activated_registry is not None
    assert activation.activation_record is not None
    values = {
        "expected_activated_registry_sha256": activation.activated_registry.registry_sha256,
        "expected_activation_record_sha256": activation.activation_record.activation_record_sha256,
        "expected_release_sha256": runtime.EXPECTED_RELEASE_SHA256,
        "expected_executable_catalog_sha256": runtime.EXPECTED_EXECUTABLE_CATALOG_SHA256,
        "expected_executable_rule_pack_sha256": runtime.EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
        "measure_id": runtime.EXPECTED_MEASURE_ID,
        "measure_version": runtime.EXPECTED_MEASURE_VERSION,
        "as_of": as_of,
    }
    values.update(changes)
    return values


def _resolve(activation: RulePackReleaseActivationOutcomeV1, as_of: str, **changes):
    wrapper = IperammortamentoRegistryResolutionInputV1(activation_outcome=activation)
    return resolve_iperammortamento_governed_registry(
        wrapper, **_resolution_args(activation, as_of, **changes)
    )


def _json_value(value: object) -> object:
    if isinstance(value, BaseModel):
        return _json_value(value.model_dump(mode="python"))
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        if value.utcoffset() == datetime.resolution - datetime.resolution:
            return value.strftime("%Y-%m-%dT%H:%M:%SZ")
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    return value


def _oracle(kind: str, schema: str, payload: object) -> str:
    encoded = json.dumps(
        {
            "hash_contract": "afos.sha256/v0",
            "artifact_type": kind,
            "schema_version": schema,
            "payload": _json_value(payload),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def _entry_payload(entry) -> dict[str, object]:
    payload = entry.model_dump(mode="python", exclude={"registry_entry_sha256"})
    for name in ("registered_at", "activated_at", "active_from", "active_to"):
        value = payload[name]
        payload[name] = None if value is None else value.strftime("%Y-%m-%dT%H:%M:%SZ")
    return payload


def _registry_payload(registry) -> dict[str, object]:
    return {
        "schema_version": registry.schema_version,
        "registry_id": registry.registry_id,
        "entries": [
            {**_entry_payload(entry), "registry_entry_sha256": entry.registry_entry_sha256}
            for entry in registry.entries
        ],
    }


def _record_payload(record, hash_name: str) -> dict[str, object]:
    payload = record.model_dump(mode="python", exclude={hash_name})
    return _record_values_payload(payload)


def _record_values_payload(values: dict[str, object]) -> dict[str, object]:
    payload = dict(values)
    for name in ("activated_at", "active_from", "active_to", "as_of"):
        if name in payload:
            value = payload[name]
            payload[name] = None if value is None else value.strftime("%Y-%m-%dT%H:%M:%SZ")
    return payload


def _canonical(value: object) -> bytes:
    return (
        json.dumps(
            _json_value(value),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n"
    ).encode()


def _rehash_activation_record(
    record: RulePackReleaseActivationRecordV1, **changes
) -> RulePackReleaseActivationRecordV1:
    values = record.model_dump(mode="python", exclude={"activation_record_sha256"})
    values.update(changes)
    digest = _oracle(
        "rule-pack-release-registry-activation-record",
        record.schema_version,
        _record_values_payload(values),
    )
    return RulePackReleaseActivationRecordV1(
        **values,
        activation_record_sha256=digest,
    )


def _rehash_executable_pack(pack: ExecutableRulePackV1, **changes) -> ExecutableRulePackV1:
    values = pack.model_dump(
        mode="python", exclude={"executable_rule_pack_sha256"}, warnings="error"
    )
    values["entries"] = pack.entries
    values.update(changes)
    return ExecutableRulePackV1(
        **values,
        executable_rule_pack_sha256=executable_rule_pack_v1_record_sha256(**values),
    )


def _rehash_release(release: RulePackReleaseV1, **changes) -> RulePackReleaseV1:
    values = release.model_dump(mode="python", exclude={"release_sha256"}, warnings="error")
    values["transitions"] = release.transitions
    values.update(changes)
    return RulePackReleaseV1(
        **values,
        release_sha256=rule_pack_release_v1_record_sha256(**values),
    )


def _rehash_registry_entry(
    entry: RulePackReleaseRegistryEntryV2, **changes
) -> RulePackReleaseRegistryEntryV2:
    values = entry.model_dump(mode="python", exclude={"registry_entry_sha256"}, warnings="error")
    values.update(
        approval_record=entry.approval_record,
        rule_pack_release=entry.rule_pack_release,
        executable_rule_pack=entry.executable_rule_pack,
    )
    values.update(changes)
    return RulePackReleaseRegistryEntryV2(
        **values,
        registry_entry_sha256=registry_entry_v2_record_sha256(**values),
    )


def _rehash_registry(
    registry: RulePackReleaseRegistryV2,
    *,
    registry_id: str | None = None,
    entries: tuple[RulePackReleaseRegistryEntryV2, ...] | None = None,
) -> RulePackReleaseRegistryV2:
    values = {
        "schema_version": registry.schema_version,
        "registry_id": registry.registry_id if registry_id is None else registry_id,
        "entries": registry.entries if entries is None else entries,
    }
    return RulePackReleaseRegistryV2(
        **values,
        registry_sha256=registry_v2_record_sha256(**values),
    )


def _hostile_activation_outcome(
    nominal: RulePackReleaseActivationOutcomeV1,
    registry: RulePackReleaseRegistryV2,
) -> RulePackReleaseActivationOutcomeV1:
    assert nominal.activation_record is not None
    target = next(
        entry
        for entry in registry.entries
        if entry.registry_entry_id == runtime.EXPECTED_REGISTRY_ENTRY_ID
    )
    record = _rehash_activation_record(
        nominal.activation_record,
        result_registry_id=registry.registry_id,
        result_registry_sha256=registry.registry_sha256,
        registry_entry_id=target.registry_entry_id,
        after_registry_entry_sha256=target.registry_entry_sha256,
        release_sha256=target.release_sha256,
        executable_catalog_sha256=target.executable_rule_pack.executable_catalog_sha256,
        executable_rule_pack_sha256=target.executable_rule_pack_sha256,
        activated_at=target.activated_at,
        active_from=target.active_from,
        active_to=target.active_to,
    )
    outcome = RulePackReleaseActivationOutcomeV1(
        status=RegistryActivationStatusV1.ACTIVATED,
        activated_registry=registry,
        activation_record=record,
        blocking_reason=None,
    )
    rebuilt = RulePackReleaseActivationOutcomeV1.model_validate_json(
        outcome.model_dump_json(warnings="error"), strict=True
    )
    assert type(rebuilt) is RulePackReleaseActivationOutcomeV1
    assert rebuilt == outcome
    return outcome


def _rehash_not_found_record(
    record: RulePackReleaseNotFoundRecordV2, **changes
) -> RulePackReleaseNotFoundRecordV2:
    values = record.model_dump(mode="python", exclude={"not_found_sha256"})
    values.update(changes)
    digest = _oracle(
        "rule-pack-release-not-found-v2",
        record.schema_version,
        _record_values_payload(values),
    )
    return RulePackReleaseNotFoundRecordV2(**values, not_found_sha256=digest)


def _rehash_resolution_record(
    record: RulePackReleaseResolutionRecordV2, **changes
) -> RulePackReleaseResolutionRecordV2:
    values = record.model_dump(mode="python", exclude={"resolution_sha256"})
    values.update(changes)
    digest = _oracle(
        "rule-pack-release-resolution-v2",
        record.schema_version,
        _record_values_payload(values),
    )
    return RulePackReleaseResolutionRecordV2(**values, resolution_sha256=digest)


def test_nominal_activation_projection_hashes_and_regressions(governed_runtime_chain) -> None:
    _, _, released, source = governed_runtime_chain
    outcome = _activate(source)
    assert outcome.status is RegistryActivationStatusV1.ACTIVATED
    assert outcome.activated_registry is not None
    assert outcome.activation_record is not None
    entry = outcome.activated_registry.entries[0]
    record = outcome.activation_record
    assert source.registry_sha256 == registry_tests.REGISTRY_SHA256
    assert source.entries[0].registry_entry_sha256 == registry_tests.ENTRY_SHA256
    assert released.rule_pack_release.release_sha256 == runtime.EXPECTED_RELEASE_SHA256
    assert entry.registry_entry_sha256 == _oracle(
        "rule-pack-release-registry-entry-v2", entry.schema_version, _entry_payload(entry)
    )
    assert outcome.activated_registry.registry_sha256 == _oracle(
        "rule-pack-release-registry-v2",
        outcome.activated_registry.schema_version,
        _registry_payload(outcome.activated_registry),
    )
    assert record.activation_record_sha256 == _oracle(
        "rule-pack-release-registry-activation-record",
        record.schema_version,
        _record_payload(record, "activation_record_sha256"),
    )
    assert entry.registry_entry_sha256 == ACTIVATED_ENTRY_SHA256
    assert outcome.activated_registry.registry_sha256 == ACTIVATED_REGISTRY_SHA256
    assert record.activation_record_sha256 == ACTIVATION_RECORD_SHA256
    assert entry.registry_entry_id == source.entries[0].registry_entry_id
    assert entry.activation_status is RulePackReleaseActivationStatus.ACTIVE
    assert (entry.approval_record, entry.rule_pack_release, entry.executable_rule_pack) == (
        source.entries[0].approval_record,
        source.entries[0].rule_pack_release,
        source.entries[0].executable_rule_pack,
    )


def test_resolution_boundaries_and_independent_goldens(governed_runtime_chain) -> None:
    activation = _activate(governed_runtime_chain[3])
    before = _resolve(activation, "2026-08-19T23:59:59Z")
    at_start = _resolve(activation, "2026-08-20T00:00:00Z")
    assert before.status is RulePackReleaseResolutionStatusV2.NOT_FOUND
    assert at_start.status is RulePackReleaseResolutionStatusV2.RESOLVED
    assert before.not_found_record is not None
    assert at_start.resolution_record is not None
    assert before.not_found_record.not_found_sha256 == _oracle(
        "rule-pack-release-not-found-v2",
        before.not_found_record.schema_version,
        _record_payload(before.not_found_record, "not_found_sha256"),
    )
    assert at_start.resolution_record.resolution_sha256 == _oracle(
        "rule-pack-release-resolution-v2",
        at_start.resolution_record.schema_version,
        _record_payload(at_start.resolution_record, "resolution_sha256"),
    )
    assert before.not_found_record.not_found_sha256 == NOT_FOUND_RECORD_SHA256
    assert at_start.resolution_record.resolution_sha256 == RESOLVED_RECORD_SHA256
    assert at_start.executable_rule_pack == governed_runtime_chain[2].executable_rule_pack
    assert at_start.executable_rule_pack.model_dump(mode="python") == governed_runtime_chain[
        2
    ].executable_rule_pack.model_dump(mode="python")
    assert hmac.compare_digest(
        at_start.executable_rule_pack.executable_rule_pack_sha256,
        governed_runtime_chain[2].executable_rule_pack.executable_rule_pack_sha256,
    )
    assert (
        at_start.executable_rule_pack.entries
        == governed_runtime_chain[2].executable_rule_pack.entries
    )


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (
            {"expected_release_sha256": "0" * 64},
            IperammortamentoRegistryRuntimeReasonCode.RELEASE_FINGERPRINT_MISMATCH,
        ),
        (
            {"expected_executable_catalog_sha256": "0" * 64},
            IperammortamentoRegistryRuntimeReasonCode.EXECUTABLE_CATALOG_FINGERPRINT_MISMATCH,
        ),
        (
            {"expected_executable_rule_pack_sha256": "0" * 64},
            IperammortamentoRegistryRuntimeReasonCode.EXECUTABLE_PACK_FINGERPRINT_MISMATCH,
        ),
        (
            {"activated_at": "2026-08-19T09:00:00+00:00"},
            IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_REQUEST_METADATA_INVALID,
        ),
    ],
)
def test_activation_boundary_reason_codes(governed_runtime_chain, change, code) -> None:
    with pytest.raises(IperammortamentoRegistryRuntimeError) as error:
        _activate(governed_runtime_chain[3], **change)
    assert error.value.code is code


def test_foreign_integrity_valid_registry_is_not_authorized(
    tmp_path, governed_runtime_chain
) -> None:
    import test_release_registry_governance as generic

    approval, release, pack = generic.artifacts(tmp_path)
    foreign = generic.build_governed_registry_genesis_v2(
        approval,
        release,
        pack,
        registry_entry_id=runtime.EXPECTED_REGISTRY_ENTRY_ID,
        registry_id=runtime.EXPECTED_SOURCE_REGISTRY_ID,
        registered_at=datetime(2026, 7, 31, 16, tzinfo=UTC),
    )
    assert load_governed_registry_v2_json(foreign.model_dump_json().encode()) == foreign
    with pytest.raises(IperammortamentoRegistryRuntimeError) as error:
        _activate(foreign)
    assert error.value.code is IperammortamentoRegistryRuntimeReasonCode.REGISTRY_NOT_AUTHORIZED


def test_boundary_calls_core_and_resolver_once(governed_runtime_chain, monkeypatch) -> None:
    source = governed_runtime_chain[3]
    activation_calls = 0
    real_activation = runtime.activate_governed_registry_entry_v2

    def activation_once(*args, **kwargs):
        nonlocal activation_calls
        activation_calls += 1
        return real_activation(*args, **kwargs)

    monkeypatch.setattr(runtime, "activate_governed_registry_entry_v2", activation_once)
    activation = _activate(source)
    assert activation_calls == 1
    resolver_calls = 0
    real_resolver = runtime.resolve_executable_rule_pack_v2

    def resolver_once(*args, **kwargs):
        nonlocal resolver_calls
        resolver_calls += 1
        return real_resolver(*args, **kwargs)

    monkeypatch.setattr(runtime, "resolve_executable_rule_pack_v2", resolver_once)
    assert (
        _resolve(activation, runtime.EXPECTED_ACTIVE_FROM).status
        is RulePackReleaseResolutionStatusV2.RESOLVED
    )
    assert resolver_calls == 1


def test_resolution_anchor_reason_codes_are_reachable(governed_runtime_chain) -> None:
    activation = _activate(governed_runtime_chain[3])
    for change, code in (
        (
            {"expected_activated_registry_sha256": "0" * 64},
            IperammortamentoRegistryRuntimeReasonCode.ACTIVATED_REGISTRY_FINGERPRINT_MISMATCH,
        ),
        (
            {"expected_activation_record_sha256": "0" * 64},
            IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_RECORD_FINGERPRINT_MISMATCH,
        ),
    ):
        with pytest.raises(IperammortamentoRegistryRuntimeError) as error:
            _resolve(activation, runtime.EXPECTED_ACTIVE_FROM, **change)
        assert error.value.code is code


def test_authoritative_digest_guard_map_observes_original_comparator(
    governed_runtime_chain, monkeypatch
) -> None:
    original_compare_digest = hmac.compare_digest
    original_activation = runtime.activate_governed_registry_entry_v2
    original_resolver = runtime.resolve_executable_rule_pack_v2
    assert runtime.hmac.compare_digest is original_compare_digest
    source = governed_runtime_chain[3]
    activation = _activate(source)
    guard_map = (
        (
            "activation-request",
            "release-anchor",
            "release",
            "0" * 64,
            runtime.EXPECTED_RELEASE_SHA256,
            lambda: _activate(source, expected_release_sha256="0" * 64),
            IperammortamentoRegistryRuntimeReasonCode.RELEASE_FINGERPRINT_MISMATCH,
            "activate_governed_registry_entry_v2",
            original_activation,
            0,
        ),
        (
            "activation-request",
            "source-anchor",
            "registry",
            "0" * 64,
            runtime.EXPECTED_SOURCE_REGISTRY_SHA256,
            lambda: _activate(source, expected_source_registry_sha256="0" * 64),
            IperammortamentoRegistryRuntimeReasonCode.PRESENTED_ANCHOR_INVALID,
            "activate_governed_registry_entry_v2",
            original_activation,
            0,
        ),
        (
            "resolution-request",
            "activation-record-anchor",
            "activation-record",
            "0" * 64,
            runtime.EXPECTED_ACTIVATION_RECORD_SHA256,
            lambda: _resolve(
                activation,
                runtime.EXPECTED_ACTIVE_FROM,
                expected_activation_record_sha256="0" * 64,
            ),
            IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_RECORD_FINGERPRINT_MISMATCH,
            "resolve_executable_rule_pack_v2",
            original_resolver,
            0,
        ),
    )
    for (
        phase,
        guard,
        digest_kind,
        actual,
        expected,
        invoke,
        reason,
        core_name,
        original_core,
        expected_core_count,
    ) in guard_map:
        observed: list[tuple[object, object]] = []
        core_count = 0

        def observe(left, right, _observed=observed):
            _observed.append((left, right))
            return original_compare_digest(left, right)

        def counted_core(*args, _original_core=original_core, **kwargs):
            nonlocal core_count
            core_count += 1
            return _original_core(*args, **kwargs)

        with monkeypatch.context() as context:
            context.setattr(runtime.hmac, "compare_digest", observe)
            context.setattr(runtime, core_name, counted_core)
            with pytest.raises(IperammortamentoRegistryRuntimeError) as error:
                invoke()
        assert (actual, expected) in observed
        assert error.value.code is reason
        assert core_count == expected_core_count
        assert all((phase, guard, digest_kind))
        assert hmac.compare_digest is original_compare_digest


def test_boundary_exact_wrapper_and_ordinary_core_exceptions(
    governed_runtime_chain, monkeypatch
) -> None:
    source = governed_runtime_chain[3]

    class ForeignWrapper(IperammortamentoRegistryActivationInputV1):
        pass

    foreign = ForeignWrapper(registry=source)
    with pytest.raises(IperammortamentoRegistryRuntimeError) as error:
        activate_iperammortamento_governed_registry(foreign, **_activation_args())
    assert error.value.code is IperammortamentoRegistryRuntimeReasonCode.INPUT_WRAPPER_INCOHERENT

    def explode(*args, **kwargs):
        raise RuntimeError("ordinary failure")

    monkeypatch.setattr(runtime, "activate_governed_registry_entry_v2", explode)
    with pytest.raises(IperammortamentoRegistryRuntimeError) as error:
        _activate(source)
    assert (
        error.value.code
        is IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_CORE_EXECUTION_FAILED
    )
    monkeypatch.undo()
    activation = _activate(source)
    monkeypatch.setattr(runtime, "resolve_executable_rule_pack_v2", explode)
    with pytest.raises(IperammortamentoRegistryRuntimeError) as error:
        _resolve(activation, runtime.EXPECTED_ACTIVE_FROM)
    assert (
        error.value.code is IperammortamentoRegistryRuntimeReasonCode.RESOLVER_CORE_EXECUTION_FAILED
    )


@pytest.mark.parametrize("signal", [KeyboardInterrupt, SystemExit, MemoryError])
def test_control_flow_exceptions_propagate_without_retry(
    governed_runtime_chain, monkeypatch, signal
) -> None:
    calls = 0

    def explode(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise signal

    monkeypatch.setattr(runtime, "activate_governed_registry_entry_v2", explode)
    with pytest.raises(signal):
        _activate(governed_runtime_chain[3])
    assert calls == 1
    monkeypatch.undo()
    activation = _activate(governed_runtime_chain[3])
    calls = 0
    monkeypatch.setattr(runtime, "resolve_executable_rule_pack_v2", explode)
    with pytest.raises(signal):
        _resolve(activation, runtime.EXPECTED_ACTIVE_FROM)
    assert calls == 1


@pytest.mark.parametrize("signal", [KeyboardInterrupt, SystemExit, MemoryError])
def test_cli_control_flow_exceptions_propagate_without_retry(
    governed_runtime_chain, monkeypatch, signal
) -> None:
    calls = 0

    def explode(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise signal

    source = governed_runtime_chain[3]
    monkeypatch.setattr(activation_cli.sys, "stdin", _Input(source.model_dump_json().encode()))
    monkeypatch.setattr(activation_cli, "activate_iperammortamento_governed_registry", explode)
    with pytest.raises(signal):
        activation_cli.main(_activation_cli_args())
    assert calls == 1
    monkeypatch.undo()
    activation = _activate(source)
    calls = 0
    monkeypatch.setattr(
        resolution_cli.sys,
        "stdin",
        _Input(activation.model_dump_json().encode()),
    )
    monkeypatch.setattr(resolution_cli, "resolve_iperammortamento_governed_registry", explode)
    with pytest.raises(signal):
        resolution_cli.main(_resolution_cli_args(activation, runtime.EXPECTED_ACTIVE_FROM))
    assert calls == 1


def test_hostile_activation_and_resolution_outputs_are_rejected(
    governed_runtime_chain, monkeypatch
) -> None:
    source = governed_runtime_chain[3]
    monkeypatch.setattr(runtime, "activate_governed_registry_entry_v2", lambda *a, **k: object())
    with pytest.raises(IperammortamentoRegistryRuntimeError) as error:
        _activate(source)
    assert (
        error.value.code is IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_OUTCOME_INCOHERENT
    )
    monkeypatch.undo()
    activation = _activate(source)
    monkeypatch.setattr(runtime, "resolve_executable_rule_pack_v2", lambda *a, **k: object())
    with pytest.raises(IperammortamentoRegistryRuntimeError) as error:
        _resolve(activation, runtime.EXPECTED_ACTIVE_FROM)
    assert (
        error.value.code is IperammortamentoRegistryRuntimeReasonCode.RESOLUTION_OUTCOME_INCOHERENT
    )


def test_self_consistent_hostile_activation_records_are_rejected_once(
    governed_runtime_chain, monkeypatch
) -> None:
    source = governed_runtime_chain[3]
    nominal = _activate(source)
    assert nominal.activated_registry is not None
    assert nominal.activation_record is not None
    changes = (
        {"activation_record_id": "foreign-activation-record"},
        {"activation_decision_record_id": "foreign-decision"},
        {"activated_by": "foreign-actor"},
        {"governance_profile": GovernanceProfile.DUAL_HUMAN_REVIEW},
        {"assurance_level": AssuranceLevel.DUAL_REVIEWED},
        {"source_registry_id": "foreign-source-registry"},
        {"source_registry_sha256": "3" * 64},
        {"registry_entry_id": "foreign-entry"},
        {"before_registry_entry_sha256": "4" * 64},
        {"after_registry_entry_sha256": "5" * 64},
        {"release_sha256": "0" * 64},
        {"executable_catalog_sha256": "1" * 64},
        {"executable_rule_pack_sha256": "2" * 64},
        {"activated_at": parse_registry_v2_utc_timestamp("2026-08-19T08:59:59Z")},
        {"active_from": parse_registry_v2_utc_timestamp("2026-08-20T00:00:01Z")},
        {"active_to": parse_registry_v2_utc_timestamp("2026-08-21T00:00:00Z")},
    )
    for change in changes:
        hostile_record = _rehash_activation_record(nominal.activation_record, **change)
        hostile = RulePackReleaseActivationOutcomeV1(
            status=RegistryActivationStatusV1.ACTIVATED,
            activated_registry=nominal.activated_registry,
            activation_record=hostile_record,
            blocking_reason=None,
        )
        calls = 0

        def supplied_once(*args, _hostile=hostile, **kwargs):
            nonlocal calls
            calls += 1
            return _hostile

        monkeypatch.setattr(runtime, "activate_governed_registry_entry_v2", supplied_once)
        with pytest.raises(IperammortamentoRegistryRuntimeError) as error:
            _activate(source)
        assert (
            error.value.code
            is IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_OUTCOME_INCOHERENT
        )
        assert calls == 1


def test_self_consistent_hostile_activation_registries_are_rejected_once(
    governed_runtime_chain, monkeypatch, tmp_path
) -> None:
    source = governed_runtime_chain[3]
    source_before = source.model_dump_json(warnings="error")
    nominal = _activate(source)
    assert nominal.activated_registry is not None
    assert nominal.activation_record is not None
    target = nominal.activated_registry.entries[0]

    def changed_measure(field_name: str, value: str) -> RulePackReleaseRegistryEntryV2:
        changed_release = _rehash_release(target.rule_pack_release, **{field_name: value})
        changed_pack = _rehash_executable_pack(
            target.executable_rule_pack,
            **{
                field_name: value,
                "release_sha256": changed_release.release_sha256,
            },
        )
        return _rehash_registry_entry(
            target,
            **{
                field_name: value,
                "release_sha256": changed_release.release_sha256,
                "executable_rule_pack_sha256": changed_pack.executable_rule_pack_sha256,
                "rule_pack_release": changed_release,
                "executable_rule_pack": changed_pack,
            },
        )

    shortened_entries = target.executable_rule_pack.entries[:-1]
    shortened_transitions = target.rule_pack_release.transitions[:-1]
    shortened_catalog = executable_rule_catalog_sha256(shortened_entries)
    shortened_release = _rehash_release(
        target.rule_pack_release,
        transitions=shortened_transitions,
        executable_catalog_sha256=shortened_catalog,
    )
    shortened_pack = _rehash_executable_pack(
        target.executable_rule_pack,
        entries=shortened_entries,
        executable_catalog_sha256=shortened_catalog,
        release_sha256=shortened_release.release_sha256,
    )
    shortened_target = _rehash_registry_entry(
        target,
        release_sha256=shortened_release.release_sha256,
        executable_rule_pack_sha256=shortened_pack.executable_rule_pack_sha256,
        rule_pack_release=shortened_release,
        executable_rule_pack=shortened_pack,
    )

    def foreign_entry(
        directory: Path,
        *,
        registry_entry_id: str,
        release_id: str,
        approval_record_id: str,
        active: bool,
    ) -> RulePackReleaseRegistryEntryV2:
        approval, release, pack = generic_registry_tests.artifacts(
            directory,
            release_id=release_id,
            approval_record_id=approval_record_id,
        )
        genesis = build_governed_registry_genesis_v2(
            approval,
            release,
            pack,
            registry_entry_id=registry_entry_id,
            registry_id=f"{registry_entry_id}.REGISTRY",
            registered_at=datetime(2026, 7, 31, 16, tzinfo=UTC),
        )
        entry = genesis.entries[0]
        if not active:
            return entry
        return _rehash_registry_entry(
            entry,
            activation_status=RulePackReleaseActivationStatus.ACTIVE,
            activated_at=parse_registry_v2_utc_timestamp(runtime.EXPECTED_ACTIVATED_AT),
            active_from=parse_registry_v2_utc_timestamp(runtime.EXPECTED_ACTIVE_FROM),
            active_to=None,
        )

    foreign_release_target = foreign_entry(
        tmp_path / "foreign-release",
        registry_entry_id=runtime.EXPECTED_REGISTRY_ENTRY_ID,
        release_id="foreign-release-001",
        approval_record_id="approval-governance-001",
        active=True,
    )
    foreign_approval_target = foreign_entry(
        tmp_path / "foreign-approval",
        registry_entry_id=runtime.EXPECTED_REGISTRY_ENTRY_ID,
        release_id="foreign-release-002",
        approval_record_id="foreign-approval-002",
        active=True,
    )
    additional_entry = foreign_entry(
        tmp_path / "additional-entry",
        registry_entry_id="ZZ.FOREIGN.REGISTRY-ENTRY.002",
        release_id="foreign-release-003",
        approval_record_id="foreign-approval-003",
        active=False,
    )
    cases = {
        "result-registry-id": _rehash_registry(
            nominal.activated_registry,
            registry_id="IT.NAT.IPERAMM2026.0.3.0.REGISTRY.FOREIGN",
        ),
        "additional-entry-and-cardinality": _rehash_registry(
            nominal.activated_registry,
            entries=tuple(
                sorted(
                    (target, additional_entry),
                    key=entry_v2_sort_key,
                )
            ),
        ),
        "target-measure-id": _rehash_registry(
            nominal.activated_registry,
            entries=(changed_measure("measure_id", "IT.NAT.FOREIGN2026"),),
        ),
        "target-measure-version": _rehash_registry(
            nominal.activated_registry,
            entries=(changed_measure("measure_version", "FOREIGN_BASELINE_2026"),),
        ),
        "target-registered-at": _rehash_registry(
            nominal.activated_registry,
            entries=(
                _rehash_registry_entry(
                    target,
                    registered_at=target.registered_at + timedelta(seconds=1),
                ),
            ),
        ),
        "foreign-release": _rehash_registry(
            nominal.activated_registry,
            entries=(foreign_release_target,),
        ),
        "foreign-catalog-and-pack": _rehash_registry(
            nominal.activated_registry,
            entries=(shortened_target,),
        ),
        "foreign-approval-artifact-binding": _rehash_registry(
            nominal.activated_registry,
            entries=(foreign_approval_target,),
        ),
    }
    assert runtime.hmac.compare_digest is hmac.compare_digest
    for label, hostile_registry in cases.items():
        assert label
        hostile = _hostile_activation_outcome(nominal, hostile_registry)
        calls = 0

        def supplied_once(*args, _hostile=hostile, **kwargs):
            nonlocal calls
            calls += 1
            return _hostile

        monkeypatch.setattr(runtime, "activate_governed_registry_entry_v2", supplied_once)
        with pytest.raises(IperammortamentoRegistryRuntimeError) as error:
            _activate(source)
        assert (
            error.value.code
            is IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_OUTCOME_INCOHERENT
        )
        assert calls == 1
        assert source.model_dump_json(warnings="error") == source_before


def test_self_consistent_hostile_resolution_records_are_rejected_once(
    governed_runtime_chain, monkeypatch
) -> None:
    activation = _activate(governed_runtime_chain[3])
    assert activation.activated_registry is not None
    registry = activation.activated_registry
    before = resolve_executable_rule_pack_v2(
        registry,
        measure_id=runtime.EXPECTED_MEASURE_ID,
        measure_version=runtime.EXPECTED_MEASURE_VERSION,
        as_of=parse_registry_v2_utc_timestamp("2026-08-19T23:59:59Z"),
    )
    resolved = resolve_executable_rule_pack_v2(
        registry,
        measure_id=runtime.EXPECTED_MEASURE_ID,
        measure_version=runtime.EXPECTED_MEASURE_VERSION,
        as_of=parse_registry_v2_utc_timestamp(runtime.EXPECTED_ACTIVE_FROM),
    )
    assert before.not_found_record is not None
    assert resolved.resolution_record is not None
    assert resolved.executable_rule_pack is not None
    not_found_records = (
        _rehash_not_found_record(before.not_found_record, measure_id="foreign-measure"),
        _rehash_not_found_record(before.not_found_record, measure_version="foreign-version"),
        _rehash_not_found_record(
            before.not_found_record,
            as_of=parse_registry_v2_utc_timestamp("2026-08-19T23:59:58Z"),
        ),
        _rehash_not_found_record(before.not_found_record, registry_id="foreign-registry"),
        _rehash_not_found_record(before.not_found_record, registry_sha256="0" * 64),
    )
    hostile_outcomes: list[RulePackReleaseResolutionOutcomeV2] = [
        RulePackReleaseResolutionOutcomeV2(
            status=RulePackReleaseResolutionStatusV2.NOT_FOUND,
            executable_rule_pack=None,
            resolution_record=None,
            not_found_record=record,
            blocking_reason=None,
        )
        for record in not_found_records
    ]
    foreign_reason_values = before.not_found_record.model_dump(
        mode="python", exclude={"not_found_sha256"}
    )
    foreign_reason_values["reason_code"] = "FOREIGN_REASON"
    foreign_reason = RulePackReleaseNotFoundRecordV2.model_construct(
        **foreign_reason_values,
        not_found_sha256=_oracle(
            "rule-pack-release-not-found-v2",
            before.not_found_record.schema_version,
            _record_values_payload(foreign_reason_values),
        ),
    )
    hostile_outcomes.append(
        RulePackReleaseResolutionOutcomeV2.model_construct(
            status=RulePackReleaseResolutionStatusV2.NOT_FOUND,
            executable_rule_pack=None,
            resolution_record=None,
            not_found_record=foreign_reason,
            blocking_reason=None,
        )
    )
    for change in (
        {"as_of": parse_registry_v2_utc_timestamp("2026-08-20T00:00:01Z")},
        {"registry_entry_id": "foreign-entry"},
        {"registry_id": "foreign-registry"},
        {"registry_sha256": "0" * 64},
    ):
        record = _rehash_resolution_record(resolved.resolution_record, **change)
        hostile_outcomes.append(
            RulePackReleaseResolutionOutcomeV2(
                status=RulePackReleaseResolutionStatusV2.RESOLVED,
                executable_rule_pack=resolved.executable_rule_pack,
                resolution_record=record,
                not_found_record=None,
                blocking_reason=None,
            )
        )
    changed_packs = (
        _rehash_executable_pack(resolved.executable_rule_pack, release_sha256="6" * 64),
        _rehash_executable_pack(
            resolved.executable_rule_pack,
            entries=resolved.executable_rule_pack.entries[:-1],
            executable_catalog_sha256=executable_rule_catalog_sha256(
                resolved.executable_rule_pack.entries[:-1]
            ),
        ),
        _rehash_executable_pack(resolved.executable_rule_pack, pack_id="foreign-pack"),
    )
    for pack in changed_packs:
        record = _rehash_resolution_record(
            resolved.resolution_record,
            release_sha256=pack.release_sha256,
            executable_catalog_sha256=pack.executable_catalog_sha256,
            executable_rule_pack_sha256=pack.executable_rule_pack_sha256,
        )
        hostile_outcomes.append(
            RulePackReleaseResolutionOutcomeV2(
                status=RulePackReleaseResolutionStatusV2.RESOLVED,
                executable_rule_pack=pack,
                resolution_record=record,
                not_found_record=None,
                blocking_reason=None,
            )
        )
    for hostile in hostile_outcomes:
        calls = 0

        def supplied_once(*args, _hostile=hostile, **kwargs):
            nonlocal calls
            calls += 1
            return _hostile

        monkeypatch.setattr(runtime, "resolve_executable_rule_pack_v2", supplied_once)
        as_of = (
            "2026-08-19T23:59:59Z"
            if hostile.status is RulePackReleaseResolutionStatusV2.NOT_FOUND
            else runtime.EXPECTED_ACTIVE_FROM
        )
        with pytest.raises(IperammortamentoRegistryRuntimeError) as error:
            _resolve(activation, as_of)
        assert (
            error.value.code
            is IperammortamentoRegistryRuntimeReasonCode.RESOLUTION_OUTCOME_INCOHERENT
        )
        assert calls == 1


class _Input:
    def __init__(self, payload: bytes) -> None:
        self.buffer = io.BytesIO(payload)


class _Output:
    def __init__(
        self,
        *,
        short: bool = False,
        fail_write: bool = False,
        fail_flush: bool = False,
    ) -> None:
        self.calls = 0
        self.flush_calls = 0
        self.payload = b""
        self.short = short
        self.fail_write = fail_write
        self.fail_flush = fail_flush

    def write(self, payload: bytes) -> int:
        self.calls += 1
        if self.fail_write:
            raise OSError("write failed")
        written = len(payload) - 1 if self.short else len(payload)
        self.payload += payload[:written]
        return written

    def flush(self) -> None:
        self.flush_calls += 1
        if self.fail_flush:
            raise OSError("flush failed")


class _Stdout:
    def __init__(self, output: _Output) -> None:
        self.buffer = output


def _activation_cli_args() -> tuple[str, ...]:
    values = {
        "--expected-source-registry-sha256": runtime.EXPECTED_SOURCE_REGISTRY_SHA256,
        "--expected-release-sha256": runtime.EXPECTED_RELEASE_SHA256,
        "--expected-executable-catalog-sha256": runtime.EXPECTED_EXECUTABLE_CATALOG_SHA256,
        "--expected-executable-rule-pack-sha256": runtime.EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
        "--registry-entry-id": runtime.EXPECTED_REGISTRY_ENTRY_ID,
        "--result-registry-id": runtime.EXPECTED_RESULT_REGISTRY_ID,
        "--activation-record-id": runtime.EXPECTED_ACTIVATION_RECORD_ID,
        "--activation-decision-record-id": runtime.EXPECTED_ACTIVATION_DECISION_RECORD_ID,
        "--activated-by": runtime.EXPECTED_ACTIVATED_BY,
        "--activated-at": runtime.EXPECTED_ACTIVATED_AT,
        "--active-from": runtime.EXPECTED_ACTIVE_FROM,
        "--active-to": "NONE",
    }
    return tuple(item for pair in values.items() for item in pair)


def _resolution_cli_args(activation, as_of: str) -> tuple[str, ...]:
    assert activation.activated_registry is not None and activation.activation_record is not None
    values = {
        "--expected-activated-registry-sha256": activation.activated_registry.registry_sha256,
        "--expected-activation-record-sha256": (
            activation.activation_record.activation_record_sha256
        ),
        "--expected-release-sha256": runtime.EXPECTED_RELEASE_SHA256,
        "--expected-executable-catalog-sha256": runtime.EXPECTED_EXECUTABLE_CATALOG_SHA256,
        "--expected-executable-rule-pack-sha256": runtime.EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
        "--measure-id": runtime.EXPECTED_MEASURE_ID,
        "--measure-version": runtime.EXPECTED_MEASURE_VERSION,
        "--as-of": as_of,
    }
    return tuple(item for pair in values.items() for item in pair)


def _replace_cli_value(args: tuple[str, ...], flag: str, value: str) -> tuple[str, ...]:
    changed = list(args)
    changed[changed.index(flag) + 1] = value
    return tuple(changed)


def test_cli_nominal_single_write_flush_limits_and_goldens(
    governed_runtime_chain, monkeypatch
) -> None:
    source = governed_runtime_chain[3]
    activation_output = _Output()
    monkeypatch.setattr(activation_cli.sys, "stdin", _Input(source.model_dump_json().encode()))
    monkeypatch.setattr(activation_cli.sys, "stdout", _Stdout(activation_output))
    assert activation_cli.main(_activation_cli_args()) == 0
    assert (activation_output.calls, activation_output.flush_calls) == (1, 1)
    activation = RulePackReleaseActivationOutcomeV1.model_validate_json(activation_output.payload)
    assert hashlib.sha256(activation_output.payload).hexdigest() == ACTIVATION_STDOUT_SHA256
    for as_of, expected_status, expected_sha in (
        (
            "2026-08-19T23:59:59Z",
            RulePackReleaseResolutionStatusV2.NOT_FOUND,
            NOT_FOUND_STDOUT_SHA256,
        ),
        (
            "2026-08-20T00:00:00Z",
            RulePackReleaseResolutionStatusV2.RESOLVED,
            RESOLVED_STDOUT_SHA256,
        ),
    ):
        output = _Output()
        monkeypatch.setattr(resolution_cli.sys, "stdin", _Input(activation_output.payload))
        monkeypatch.setattr(resolution_cli.sys, "stdout", _Stdout(output))
        assert resolution_cli.main(_resolution_cli_args(activation, as_of)) == 0
        assert (output.calls, output.flush_calls) == (1, 1)
        resolved = IperammortamentoAuthorizedResolutionOutcomeV1.model_validate_json(output.payload)
        assert resolved.status is expected_status
        assert hashlib.sha256(output.payload).hexdigest() == expected_sha
    assert len(_activation_cli_args()) == activation_cli.MAX_ARGV_ITEMS
    assert (
        len(_resolution_cli_args(activation, runtime.EXPECTED_ACTIVE_FROM))
        == resolution_cli.MAX_ARGV_ITEMS
    )
    with pytest.raises(activation_cli._CliInputError):
        activation_cli._bounded_argv(_activation_cli_args() + ("extra",))
    with pytest.raises(resolution_cli._CliInputError):
        resolution_cli._bounded_argv(
            _resolution_cli_args(activation, runtime.EXPECTED_ACTIVE_FROM) + ("extra",)
        )


def test_cli_calls_loader_boundary_and_resolution_boundary_once(
    governed_runtime_chain, monkeypatch
) -> None:
    source = governed_runtime_chain[3]
    loader_calls = activation_calls = 0
    real_loader = activation_cli.load_governed_registry_v2_json
    real_activation = activation_cli.activate_iperammortamento_governed_registry

    def loader_once(*args, **kwargs):
        nonlocal loader_calls
        loader_calls += 1
        return real_loader(*args, **kwargs)

    def activation_once(*args, **kwargs):
        nonlocal activation_calls
        activation_calls += 1
        return real_activation(*args, **kwargs)

    activation_output = _Output()
    monkeypatch.setattr(activation_cli, "load_governed_registry_v2_json", loader_once)
    monkeypatch.setattr(
        activation_cli, "activate_iperammortamento_governed_registry", activation_once
    )
    monkeypatch.setattr(activation_cli.sys, "stdin", _Input(source.model_dump_json().encode()))
    monkeypatch.setattr(activation_cli.sys, "stdout", _Stdout(activation_output))
    assert activation_cli.main(_activation_cli_args()) == 0
    assert (loader_calls, activation_calls) == (1, 1)
    activation = RulePackReleaseActivationOutcomeV1.model_validate_json(activation_output.payload)
    resolution_calls = 0
    real_resolution = resolution_cli.resolve_iperammortamento_governed_registry

    def resolution_once(*args, **kwargs):
        nonlocal resolution_calls
        resolution_calls += 1
        return real_resolution(*args, **kwargs)

    output = _Output()
    monkeypatch.setattr(
        resolution_cli, "resolve_iperammortamento_governed_registry", resolution_once
    )
    monkeypatch.setattr(resolution_cli.sys, "stdin", _Input(activation_output.payload))
    monkeypatch.setattr(resolution_cli.sys, "stdout", _Stdout(output))
    assert resolution_cli.main(_resolution_cli_args(activation, runtime.EXPECTED_ACTIVE_FROM)) == 0
    assert resolution_calls == 1


@pytest.mark.parametrize(
    ("cli_kind", "code", "expected_exit"),
    [
        (
            "activation",
            IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_REQUEST_METADATA_INVALID,
            1,
        ),
        ("activation", IperammortamentoRegistryRuntimeReasonCode.PRESENTED_ANCHOR_INVALID, 1),
        ("activation", IperammortamentoRegistryRuntimeReasonCode.REGISTRY_NOT_AUTHORIZED, 2),
        (
            "activation",
            IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_CORE_EXECUTION_FAILED,
            2,
        ),
        (
            "activation",
            IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_OUTCOME_INCOHERENT,
            2,
        ),
        (
            "resolution",
            IperammortamentoRegistryRuntimeReasonCode.RESOLUTION_REQUEST_METADATA_INVALID,
            1,
        ),
        ("resolution", IperammortamentoRegistryRuntimeReasonCode.PRESENTED_ANCHOR_INVALID, 1),
        ("resolution", IperammortamentoRegistryRuntimeReasonCode.REGISTRY_NOT_AUTHORIZED, 2),
        (
            "resolution",
            IperammortamentoRegistryRuntimeReasonCode.RESOLVER_CORE_EXECUTION_FAILED,
            2,
        ),
        (
            "resolution",
            IperammortamentoRegistryRuntimeReasonCode.RESOLUTION_OUTCOME_INCOHERENT,
            2,
        ),
    ],
)
def test_cli_exit_taxonomy_truth_table(
    governed_runtime_chain,
    monkeypatch,
    capsysbinary,
    cli_kind,
    code,
    expected_exit,
) -> None:
    source = governed_runtime_chain[3]
    activation = _activate(source)

    def reject(*args, **kwargs):
        raise IperammortamentoRegistryRuntimeError(code)

    if cli_kind == "activation":
        monkeypatch.setattr(activation_cli.sys, "stdin", _Input(source.model_dump_json().encode()))
        monkeypatch.setattr(
            activation_cli,
            "activate_iperammortamento_governed_registry",
            reject,
        )
        result = activation_cli.main(_activation_cli_args())
    else:
        monkeypatch.setattr(
            resolution_cli.sys,
            "stdin",
            _Input(activation.model_dump_json().encode()),
        )
        monkeypatch.setattr(
            resolution_cli,
            "resolve_iperammortamento_governed_registry",
            reject,
        )
        result = resolution_cli.main(_resolution_cli_args(activation, runtime.EXPECTED_ACTIVE_FROM))
    assert result == expected_exit
    assert capsysbinary.readouterr().out == b""


@pytest.mark.parametrize(
    "payload",
    [
        b"\xef\xbb\xbf{}",
        b'{"status":"ACTIVATED","status":"BLOCKED"}',
        b'{"x":1.0}',
        b'{"x":1e2}',
        b'{"x":NaN}',
        b'{"x":Infinity}',
        b'{"x":-Infinity}',
        b'{"x":{"a":1,"a":2}}',
        b"{} trailing",
    ],
)
def test_resolution_cli_restricted_json_is_fail_closed(
    payload, governed_runtime_chain, monkeypatch, capsysbinary
) -> None:
    activation = _activate(governed_runtime_chain[3])
    monkeypatch.setattr(activation_cli.sys, "stdin", _Input(payload))
    assert activation_cli.main(_activation_cli_args()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (activation_cli.STATIC_ERROR + "\n").encode()
    monkeypatch.setattr(resolution_cli.sys, "stdin", _Input(payload))
    assert resolution_cli.main(_resolution_cli_args(activation, runtime.EXPECTED_ACTIVE_FROM)) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (resolution_cli.STATIC_ERROR + "\n").encode()


def test_cli_stdout_limits_are_checked_before_write(monkeypatch) -> None:
    monkeypatch.setattr(activation_cli, "MAX_STDOUT_BYTES", 1)
    with pytest.raises(activation_cli._CliInputError):
        activation_cli._canonical_json({"x": "y"})
    monkeypatch.setattr(resolution_cli, "MAX_STDOUT_BYTES", 1)
    with pytest.raises(resolution_cli._CliInputError):
        resolution_cli._canonical_json({"x": "y"})


def test_cli_real_token_stdin_stdout_integer_depth_and_node_limits(
    governed_runtime_chain, monkeypatch
) -> None:
    activation_args = list(_activation_cli_args())
    actor_index = activation_args.index("--activated-by") + 1
    activation_args[actor_index] = "a" * activation_cli.MAX_TOKEN_CHARS
    assert activation_cli._bounded_argv(tuple(activation_args)) == tuple(activation_args)
    activation_args[actor_index] += "a"
    with pytest.raises(activation_cli._CliInputError):
        activation_cli._bounded_argv(tuple(activation_args))

    activation = _activate(governed_runtime_chain[3])
    resolution_args = list(_resolution_cli_args(activation, runtime.EXPECTED_ACTIVE_FROM))
    measure_index = resolution_args.index("--measure-id") + 1
    resolution_args[measure_index] = "a" * resolution_cli.MAX_TOKEN_CHARS
    assert resolution_cli._bounded_argv(tuple(resolution_args)) == tuple(resolution_args)
    resolution_args[measure_index] += "a"
    with pytest.raises(resolution_cli._CliInputError):
        resolution_cli._bounded_argv(tuple(resolution_args))

    for module in (activation_cli, resolution_cli):
        exact_stdin = b"x" * module.MAX_STDIN_BYTES
        monkeypatch.setattr(module.sys, "stdin", _Input(exact_stdin))
        assert module._read_bounded_stdin() == exact_stdin
        monkeypatch.setattr(module.sys, "stdin", _Input(exact_stdin + b"x"))
        with pytest.raises(module._CliInputError):
            module._read_bounded_stdin()

        exact_stdout = "x" * (module.MAX_STDOUT_BYTES - 3)
        assert len(module._canonical_json(exact_stdout)) == module.MAX_STDOUT_BYTES
        with pytest.raises(module._CliInputError):
            module._canonical_json(exact_stdout + "x")

    assert len(str(resolution_cli._bounded_integer("1" * 100))) == 100
    with pytest.raises(resolution_cli._CliInputError):
        resolution_cli._bounded_integer("1" * 101)

    depth: object = 0
    for _ in range(31):
        depth = [depth]
    resolution_cli._complexity(depth)
    with pytest.raises(resolution_cli._CliInputError):
        resolution_cli._complexity([depth])
    resolution_cli._complexity([0] * 99_999)
    with pytest.raises(resolution_cli._CliInputError):
        resolution_cli._complexity([0] * 100_000)


@pytest.mark.parametrize(
    ("short", "fail_write", "fail_flush"),
    [(True, False, False), (False, True, False), (False, False, True)],
)
@pytest.mark.parametrize("cli_kind", ("activation", "resolution"))
def test_cli_short_write_and_flush_failure_never_retry(
    governed_runtime_chain,
    monkeypatch,
    capsysbinary,
    cli_kind,
    short,
    fail_write,
    fail_flush,
) -> None:
    output = _Output(short=short, fail_write=fail_write, fail_flush=fail_flush)
    if cli_kind == "activation":
        module = activation_cli
        payload = governed_runtime_chain[3].model_dump_json().encode()
        args = _activation_cli_args()
    else:
        module = resolution_cli
        activation = _activate(governed_runtime_chain[3])
        payload = activation.model_dump_json().encode()
        args = _resolution_cli_args(activation, runtime.EXPECTED_ACTIVE_FROM)
    monkeypatch.setattr(module.sys, "stdin", _Input(payload))
    monkeypatch.setattr(module.sys, "stdout", _Stdout(output))
    assert module.main(args) == 1
    assert output.calls == 1
    assert output.flush_calls == (0 if short or fail_write else 1)
    if short:
        assert output.payload and not output.payload.endswith(b"\n")
    elif fail_write:
        assert output.payload == b""
    else:
        assert output.payload.endswith(b"\n")
    captured = capsysbinary.readouterr()
    assert captured.err == (module.STATIC_ERROR + "\n").encode()


def test_real_subprocess_pr46_through_pr49_without_operational_pack(tmp_path) -> None:
    chain = release_tests.chain.__wrapped__()
    approval_input = approval_tests._wrapper(chain)
    real_api_root = Path(__file__).resolve().parents[1]
    repository_root = real_api_root.parents[1]
    controlled_root = tmp_path / "controlled"
    controlled_api_root = controlled_root / "apps" / "api"
    shutil.copytree(
        real_api_root / "app",
        controlled_api_root / "app",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    isolated_cwd = controlled_root / "run" / "pr49"
    isolated_cwd.mkdir(parents=True)
    env = {
        key: os.environ[key]
        for key in ("SystemRoot", "WINDIR", "COMSPEC", "TEMP", "TMP", "PATHEXT")
        if key in os.environ
    }
    env["PATH"] = os.pathsep.join(
        item
        for item in os.environ.get("PATH", "").split(os.pathsep)
        if str(repository_root).casefold() not in item.casefold()
    )
    env.update(PYTHONPATH=str(controlled_api_root), PYTHONDONTWRITEBYTECODE="1")
    assert not (controlled_root / "rule-packs").exists()
    approval_process = subprocess.run(
        (
            sys.executable,
            "-m",
            "app.api.rule_packs.iperammortamento_publication_approval_cli",
            *approval_tests._cli_args(approval_input),
        ),
        cwd=isolated_cwd,
        env=env,
        input=approval_input.model_dump_json(warnings="error").encode(),
        capture_output=True,
        check=False,
    )
    assert (approval_process.returncode, approval_process.stderr) == (0, b"")
    release_process = subprocess.run(
        (
            sys.executable,
            "-m",
            "app.api.rule_packs.iperammortamento_publication_release_cli",
            *release_tests._argv(None, **release_tests.APPROVED_ANCHORS),
        ),
        cwd=isolated_cwd,
        env=env,
        input=approval_process.stdout,
        capture_output=True,
        check=False,
    )
    assert (release_process.returncode, release_process.stderr) == (0, b"")
    registry_input = json.dumps(
        {
            "approval_outcome": json.loads(approval_process.stdout),
            "publication_release_outcome": json.loads(release_process.stdout),
        },
        separators=(",", ":"),
    ).encode()
    registry_process = subprocess.run(
        (
            sys.executable,
            "-m",
            "app.api.rule_packs.iperammortamento_governed_registry_cli",
            *registry_tests._cli_args(),
        ),
        cwd=isolated_cwd,
        env=env,
        input=registry_input,
        capture_output=True,
        check=False,
    )
    assert (registry_process.returncode, registry_process.stderr) == (0, b"")
    source_registry = RulePackReleaseRegistryV2.model_validate_json(registry_process.stdout)
    assert source_registry.registry_sha256 == registry_tests.REGISTRY_SHA256
    assert source_registry.entries[0].registry_entry_sha256 == registry_tests.ENTRY_SHA256
    activation_process = subprocess.run(
        (
            sys.executable,
            "-m",
            "app.api.rule_packs.iperammortamento_registry_activation_cli",
            *_activation_cli_args(),
        ),
        cwd=isolated_cwd,
        env=env,
        input=registry_process.stdout,
        capture_output=True,
        check=False,
    )
    assert (activation_process.returncode, activation_process.stderr) == (0, b"")
    activation = RulePackReleaseActivationOutcomeV1.model_validate_json(activation_process.stdout)
    assert activation.activated_registry is not None
    assert activation.activation_record is not None
    activated_registry = activation.activated_registry
    activated_entry = activated_registry.entries[0]
    activation_record = activation.activation_record
    assert activated_entry.registry_entry_sha256 == ACTIVATED_ENTRY_SHA256
    assert activated_registry.registry_sha256 == ACTIVATED_REGISTRY_SHA256
    assert activation_record.activation_record_sha256 == ACTIVATION_RECORD_SHA256
    assert activated_entry.registry_entry_id == source_registry.entries[0].registry_entry_id
    assert activated_registry.registry_id == runtime.EXPECTED_RESULT_REGISTRY_ID
    assert activated_registry.registry_id != source_registry.registry_id
    assert hmac.compare_digest(
        activation_record.source_registry_sha256,
        source_registry.registry_sha256,
    )
    assert hmac.compare_digest(
        activation_record.result_registry_sha256,
        activated_registry.registry_sha256,
    )
    assert all(
        hmac.compare_digest(actual, expected)
        for actual, expected in (
            (activated_entry.release_sha256, runtime.EXPECTED_RELEASE_SHA256),
            (
                activated_entry.executable_rule_pack.executable_catalog_sha256,
                runtime.EXPECTED_EXECUTABLE_CATALOG_SHA256,
            ),
            (
                activated_entry.executable_rule_pack_sha256,
                runtime.EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
            ),
        )
    )
    invalid_activation_processes = [
        subprocess.run(
            (
                sys.executable,
                "-m",
                "app.api.rule_packs.iperammortamento_registry_activation_cli",
                *_replace_cli_value(
                    _activation_cli_args(),
                    flag,
                    value,
                ),
            ),
            cwd=isolated_cwd,
            env=env,
            input=registry_process.stdout,
            capture_output=True,
            check=False,
        )
        for flag, value in (
            ("--activated-at", "2026-08-19T09:00:00+00:00"),
            ("--active-to", "2026-08-21T00:00:00Z"),
        )
    ]
    assert all(
        (process.returncode, process.stdout) == (1, b"") for process in invalid_activation_processes
    )
    activation_exit_two_script = "\n".join(
        (
            "import sys",
            "import app.api.rule_packs.iperammortamento_registry_activation_cli as cli",
            "from app.api.rule_packs.iperammortamento_governed_registry_runtime import "
            "IperammortamentoRegistryRuntimeError as Error, "
            "IperammortamentoRegistryRuntimeReasonCode as Code",
            "def reject(*args, **kwargs): raise Error(Code.REGISTRY_NOT_AUTHORIZED)",
            "cli.activate_iperammortamento_governed_registry = reject",
            "raise SystemExit(cli.main(tuple(sys.argv[1:])))",
        )
    )
    activation_exit_two_process = subprocess.run(
        (
            sys.executable,
            "-c",
            activation_exit_two_script,
            *_activation_cli_args(),
        ),
        cwd=isolated_cwd,
        env=env,
        input=registry_process.stdout,
        capture_output=True,
        check=False,
    )
    assert (activation_exit_two_process.returncode, activation_exit_two_process.stdout) == (
        2,
        b"",
    )
    statuses = []
    resolution_processes = []
    for as_of in ("2026-08-19T23:59:59Z", "2026-08-20T00:00:00Z"):
        process = subprocess.run(
            (
                sys.executable,
                "-m",
                "app.api.rule_packs.iperammortamento_registry_resolution_cli",
                *_resolution_cli_args(activation, as_of),
            ),
            cwd=isolated_cwd,
            env=env,
            input=activation_process.stdout,
            capture_output=True,
            check=False,
        )
        resolution_processes.append(process)
        assert (process.returncode, process.stderr) == (0, b"")
        resolved = IperammortamentoAuthorizedResolutionOutcomeV1.model_validate_json(process.stdout)
        statuses.append(resolved.status)
        if resolved.status is RulePackReleaseResolutionStatusV2.RESOLVED:
            released = release_tests.PublicationReleaseOutcomeV1.model_validate_json(
                release_process.stdout
            )
            assert resolved.executable_rule_pack == released.executable_rule_pack
            assert resolved.resolution_record is not None
            assert resolved.resolution_record.resolution_sha256 == RESOLVED_RECORD_SHA256
        else:
            assert resolved.not_found_record is not None
            assert resolved.not_found_record.not_found_sha256 == NOT_FOUND_RECORD_SHA256
    assert statuses == [
        RulePackReleaseResolutionStatusV2.NOT_FOUND,
        RulePackReleaseResolutionStatusV2.RESOLVED,
    ]
    invalid_resolution_process = subprocess.run(
        (
            sys.executable,
            "-m",
            "app.api.rule_packs.iperammortamento_registry_resolution_cli",
            *_replace_cli_value(
                _resolution_cli_args(activation, runtime.EXPECTED_ACTIVE_FROM),
                "--measure-version",
                "foreign-version",
            ),
        ),
        cwd=isolated_cwd,
        env=env,
        input=activation_process.stdout,
        capture_output=True,
        check=False,
    )
    assert (invalid_resolution_process.returncode, invalid_resolution_process.stdout) == (1, b"")
    resolution_exit_two_script = "\n".join(
        (
            "import sys",
            "import app.api.rule_packs.iperammortamento_registry_resolution_cli as cli",
            "from app.api.rule_packs.iperammortamento_governed_registry_runtime import "
            "IperammortamentoRegistryRuntimeError as Error, "
            "IperammortamentoRegistryRuntimeReasonCode as Code",
            "def reject(*args, **kwargs): raise Error(Code.REGISTRY_NOT_AUTHORIZED)",
            "cli.resolve_iperammortamento_governed_registry = reject",
            "raise SystemExit(cli.main(tuple(sys.argv[1:])))",
        )
    )
    resolution_exit_two_process = subprocess.run(
        (
            sys.executable,
            "-c",
            resolution_exit_two_script,
            *_resolution_cli_args(activation, runtime.EXPECTED_ACTIVE_FROM),
        ),
        cwd=isolated_cwd,
        env=env,
        input=activation_process.stdout,
        capture_output=True,
        check=False,
    )
    assert (resolution_exit_two_process.returncode, resolution_exit_two_process.stdout) == (
        2,
        b"",
    )
    all_processes = [
        approval_process,
        release_process,
        registry_process,
        activation_process,
        *invalid_activation_processes,
        activation_exit_two_process,
        *resolution_processes,
        invalid_resolution_process,
        resolution_exit_two_process,
    ]
    assert all(
        str(repository_root).casefold() not in str(argument).casefold()
        for process in all_processes
        for argument in process.args[1:]
    )
    assert all(str(repository_root).casefold() not in value.casefold() for value in env.values())
    assert Path(env["PYTHONPATH"]).is_relative_to(controlled_root)
    assert list(isolated_cwd.iterdir()) == []
