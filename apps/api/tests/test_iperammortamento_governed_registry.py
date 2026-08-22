from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
import test_iperammortamento_publication_approval as approval_tests
import test_iperammortamento_publication_release as release_tests
import test_release_registry_governance as generic_registry_tests

import app.api.rule_packs.iperammortamento_governed_registry as registry_module
import app.api.rule_packs.iperammortamento_governed_registry_cli as registry_cli
import app.api.rule_packs.iperammortamento_publication_release as release_module
from app.models.approval import ApprovalDecision
from app.models.release_registry import RulePackReleaseActivationStatus
from app.api.rule_packs.iperammortamento_governed_registry import (
    EXPECTED_EXECUTABLE_CATALOG_SHA256,
    EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
    EXPECTED_REGISTERED_AT,
    EXPECTED_REGISTRY_ENTRY_ID,
    EXPECTED_REGISTRY_ID,
    EXPECTED_RELEASE_SHA256,
    IperammortamentoGovernedRegistryError,
    IperammortamentoGovernedRegistryInputV1,
    IperammortamentoGovernedRegistryReasonCode,
    build_iperammortamento_governed_registry,
)
from app.api.rule_packs.release_registry_governance import (
    RulePackReleaseRegistryEntryV2,
    RulePackReleaseRegistryV2,
    build_governed_registry_genesis_v2,
    registry_entry_v2_record_sha256,
    registry_v2_record_sha256,
)

ENTRY_SHA256 = "303b2bce00a59cbedf0cfc71c45a2564c44e3a84d13badcb44809e9812a4b309"
REGISTRY_SHA256 = "9191912392bb231b0d25c92bfe62714231fa119db2c12572eb0a90ad67e1e5e6"
NOMINAL_INPUT_BYTES = 1_201_782
NOMINAL_INPUT_DEPTH = 16
NOMINAL_INPUT_NODES = 40_058
NOMINAL_STDOUT_BYTES = 51_959


def _utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


@pytest.fixture(scope="module")
def governed_chain():
    chain = release_tests.chain.__wrapped__()
    approval = release_tests._approved(chain)
    released = release_tests._release(approval, **release_tests.APPROVED_ANCHORS)
    wrapper = IperammortamentoGovernedRegistryInputV1(
        approval_outcome=approval,
        publication_release_outcome=released,
    )
    return chain, approval, released, wrapper


def _arguments(**changes) -> dict[str, str]:
    values = {
        "expected_release_sha256": EXPECTED_RELEASE_SHA256,
        "expected_executable_catalog_sha256": EXPECTED_EXECUTABLE_CATALOG_SHA256,
        "expected_executable_rule_pack_sha256": EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
        "registry_entry_id": EXPECTED_REGISTRY_ENTRY_ID,
        "registry_id": EXPECTED_REGISTRY_ID,
        "registered_at": EXPECTED_REGISTERED_AT,
    }
    values.update(changes)
    return values


def _build(wrapper, **changes) -> RulePackReleaseRegistryV2:
    return build_iperammortamento_governed_registry(wrapper, **_arguments(**changes))


def _oracle_digest(artifact_type: str, schema_version: str, payload: object) -> str:
    envelope = {
        "hash_contract": "afos.sha256/v0",
        "artifact_type": artifact_type,
        "schema_version": schema_version,
        "payload": payload,
    }
    canonical = json.dumps(
        envelope,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _canonical(value: object) -> bytes:
    return (
        json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")


def _complexity(value: object) -> tuple[int, int]:
    nodes = 0
    maximum_depth = 0
    stack = [(value, 1)]
    while stack:
        current, depth = stack.pop()
        nodes += 1
        maximum_depth = max(maximum_depth, depth)
        if type(current) is dict:
            stack.extend((item, depth + 1) for item in current.values())
        elif type(current) is list:
            stack.extend((item, depth + 1) for item in current)
    return maximum_depth, nodes


def _entry(entry: RulePackReleaseRegistryEntryV2, **changes) -> RulePackReleaseRegistryEntryV2:
    values = entry.model_dump(mode="python", exclude={"registry_entry_sha256"})
    values.update(changes)
    return RulePackReleaseRegistryEntryV2(
        **values,
        registry_entry_sha256=registry_entry_v2_record_sha256(**values),
    )


def _registry(
    value: RulePackReleaseRegistryV2,
    *,
    entries=None,
    registry_id=None,
) -> RulePackReleaseRegistryV2:
    values = {
        "schema_version": "afos.rule-pack-release-registry/v2",
        "registry_id": value.registry_id if registry_id is None else registry_id,
        "entries": value.entries if entries is None else entries,
    }
    return RulePackReleaseRegistryV2(
        **values,
        registry_sha256=registry_v2_record_sha256(**values),
    )


def test_nominal_genesis_is_exact_inactive_deterministic_and_independently_hashed(
    governed_chain,
) -> None:
    _, _, _, wrapper = governed_chain
    first = _build(wrapper)
    second = _build(wrapper)
    assert first == second
    assert len(first.entries) == 1
    entry = first.entries[0]
    assert first.registry_id == EXPECTED_REGISTRY_ID
    assert entry.registry_entry_id == EXPECTED_REGISTRY_ENTRY_ID
    assert entry.registered_at == _utc(EXPECTED_REGISTERED_AT)
    assert entry.activation_status is RulePackReleaseActivationStatus.INACTIVE
    assert (entry.activated_at, entry.active_from, entry.active_to) == (None, None, None)
    raw_entry = entry.model_dump(mode="json", exclude={"registry_entry_sha256"})
    raw_registry = first.model_dump(mode="json", exclude={"registry_sha256"})
    assert set(("activated_at", "active_from", "active_to")) <= raw_entry.keys()
    assert raw_entry["activated_at"] is raw_entry["active_from"] is raw_entry["active_to"] is None
    assert (
        entry.registry_entry_sha256
        == ENTRY_SHA256
        == _oracle_digest(
            "rule-pack-release-registry-entry-v2",
            "afos.rule-pack-release-registry-entry/v2",
            raw_entry,
        )
    )
    assert (
        first.registry_sha256
        == REGISTRY_SHA256
        == _oracle_digest(
            "rule-pack-release-registry-v2",
            "afos.rule-pack-release-registry/v2",
            raw_registry,
        )
    )


def test_nominal_measurements_are_fixed_and_have_limit_margin(governed_chain) -> None:
    _, _, _, wrapper = governed_chain
    raw = wrapper.model_dump(mode="json", warnings="error")
    registry = _build(wrapper)
    output = _canonical(registry.model_dump(mode="json", warnings="error"))
    assert len(wrapper.model_dump_json().encode("utf-8")) == NOMINAL_INPUT_BYTES
    assert _complexity(raw) == (NOMINAL_INPUT_DEPTH, NOMINAL_INPUT_NODES)
    assert len(output) == NOMINAL_STDOUT_BYTES
    assert NOMINAL_INPUT_BYTES < registry_cli.MAX_STDIN_BYTES
    assert NOMINAL_INPUT_DEPTH < registry_cli.MAX_JSON_DEPTH
    assert NOMINAL_INPUT_NODES < registry_cli.MAX_JSON_NODES
    assert NOMINAL_STDOUT_BYTES < registry_cli.MAX_STDOUT_BYTES


def test_public_pr47_validator_does_not_replay_release_core(governed_chain, monkeypatch) -> None:
    _, approval, released, _ = governed_chain

    def forbidden(*args, **kwargs):
        del args, kwargs
        raise AssertionError("release core must not be called")

    monkeypatch.setattr(release_module, "build_publication_release_v1", forbidden)
    artifacts = release_module.validate_iperammortamento_publication_release_outcome(
        approval,
        released,
        expected_release_sha256=EXPECTED_RELEASE_SHA256,
        expected_executable_catalog_sha256=EXPECTED_EXECUTABLE_CATALOG_SHA256,
        expected_executable_rule_pack_sha256=EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
    )
    assert artifacts == (
        approval.approval_governance_outcome.approval_record,
        released.rule_pack_release,
        released.executable_rule_pack,
    )


def test_public_pr47_validator_requires_trusted_expected_digests(governed_chain) -> None:
    _, approval, released, wrapper = governed_chain
    with pytest.raises(release_module.IperammortamentoPublicationReleaseError):
        release_module.validate_iperammortamento_publication_release_outcome(
            approval,
            released,
            expected_release_sha256="f" * 64,
            expected_executable_catalog_sha256=EXPECTED_EXECUTABLE_CATALOG_SHA256,
            expected_executable_rule_pack_sha256=EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
        )
    with pytest.raises(IperammortamentoGovernedRegistryError) as raised:
        _build(wrapper, expected_release_sha256="f" * 64)
    assert (
        raised.value.code is IperammortamentoGovernedRegistryReasonCode.RELEASE_FINGERPRINT_MISMATCH
    )
    assert "authorizing boundary" in (
        release_module.validate_iperammortamento_publication_release_outcome.__doc__ or ""
    )


def test_validator_and_registry_core_are_exactly_once(governed_chain, monkeypatch) -> None:
    _, _, _, wrapper = governed_chain
    calls = {"validator": 0, "core": 0}
    original_validator = registry_module.validate_iperammortamento_publication_release_outcome
    original_core = registry_module.build_governed_registry_genesis_v2

    def validator(*args, **kwargs):
        calls["validator"] += 1
        return original_validator(*args, **kwargs)

    def core(*args, **kwargs):
        calls["core"] += 1
        return original_core(*args, **kwargs)

    monkeypatch.setattr(
        registry_module,
        "validate_iperammortamento_publication_release_outcome",
        validator,
    )
    monkeypatch.setattr(registry_module, "build_governed_registry_genesis_v2", core)
    _build(wrapper)
    assert calls == {"validator": 1, "core": 1}


def test_non_exact_or_constructed_wrapper_is_content_validated(governed_chain) -> None:
    _, _, _, wrapper = governed_chain

    class WrapperSubclass(IperammortamentoGovernedRegistryInputV1):
        pass

    subclass = WrapperSubclass.model_validate(wrapper.model_dump(mode="python"))
    with pytest.raises(IperammortamentoGovernedRegistryError) as raised:
        _build(subclass)
    assert raised.value.code is IperammortamentoGovernedRegistryReasonCode.INPUT_WRAPPER_INCOHERENT

    hostile = IperammortamentoGovernedRegistryInputV1.model_construct(
        approval_outcome=wrapper.approval_outcome,
        publication_release_outcome=object(),
    )
    with pytest.raises(IperammortamentoGovernedRegistryError) as raised:
        _build(hostile)
    assert raised.value.code is IperammortamentoGovernedRegistryReasonCode.INPUT_WRAPPER_INCOHERENT

    content_tampered = IperammortamentoGovernedRegistryInputV1.model_construct(
        approval_outcome=wrapper.approval_outcome,
        publication_release_outcome=wrapper.publication_release_outcome.model_copy(
            update={"rule_pack_release": None}
        ),
    )
    with pytest.raises(IperammortamentoGovernedRegistryError) as raised:
        _build(content_tampered)
    assert raised.value.code is IperammortamentoGovernedRegistryReasonCode.INPUT_WRAPPER_INCOHERENT


@pytest.mark.parametrize(
    ("field", "code"),
    [
        (
            "expected_release_sha256",
            IperammortamentoGovernedRegistryReasonCode.RELEASE_FINGERPRINT_MISMATCH,
        ),
        (
            "expected_executable_catalog_sha256",
            IperammortamentoGovernedRegistryReasonCode.EXECUTABLE_CATALOG_FINGERPRINT_MISMATCH,
        ),
        (
            "expected_executable_rule_pack_sha256",
            IperammortamentoGovernedRegistryReasonCode.EXECUTABLE_PACK_FINGERPRINT_MISMATCH,
        ),
    ],
)
def test_each_authorized_anchor_is_pre_validator_and_reachable(
    governed_chain, field, code, monkeypatch
) -> None:
    _, _, _, wrapper = governed_chain
    calls = {"validator": 0, "core": 0}

    def validator(*args, **kwargs):
        del args, kwargs
        calls["validator"] += 1

    def core(*args, **kwargs):
        del args, kwargs
        calls["core"] += 1

    monkeypatch.setattr(
        registry_module,
        "validate_iperammortamento_publication_release_outcome",
        validator,
    )
    monkeypatch.setattr(registry_module, "build_governed_registry_genesis_v2", core)
    with pytest.raises(IperammortamentoGovernedRegistryError) as raised:
        _build(wrapper, **{field: "f" * 64})
    assert raised.value.code is code
    assert calls == {"validator": 0, "core": 0}


@pytest.mark.parametrize(
    "change",
    [
        {"registry_entry_id": "FOREIGN.REGISTRY-ENTRY.001"},
        {"registry_id": "FOREIGN.REGISTRY.001"},
        {"registered_at": "2026-08-18T16:40:01Z"},
        {"registered_at": "2026-08-18T16:40:00+00:00"},
        {"registered_at": "2026-08-18T17:40:00+01:00"},
        {"registered_at": "2026-08-18T16:40:00"},
        {"registered_at": "2026-08-18T16:40:00.0Z"},
        {"registered_at": "2026-08-18T16:40:00z"},
        {"expected_release_sha256": "invalid"},
    ],
)
def test_invalid_metadata_is_pre_core(governed_chain, monkeypatch, change) -> None:
    _, _, _, wrapper = governed_chain
    calls = 0

    def core(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1

    monkeypatch.setattr(registry_module, "build_governed_registry_genesis_v2", core)
    with pytest.raises(IperammortamentoGovernedRegistryError) as raised:
        _build(wrapper, **change)
    assert (
        raised.value.code
        is IperammortamentoGovernedRegistryReasonCode.REGISTRATION_METADATA_INVALID
    )
    assert calls == 0


def test_not_approved_and_non_release_are_not_registrable(governed_chain) -> None:
    chain, _, _, _ = governed_chain
    rejected = approval_tests._evaluate(
        approval_tests._wrapper(chain, human_decision=ApprovalDecision.REJECT)
    )
    blocked = release_tests._release(rejected, **release_tests.APPROVE_REJECT_ANCHORS)
    wrapper = IperammortamentoGovernedRegistryInputV1(
        approval_outcome=rejected,
        publication_release_outcome=blocked,
    )
    with pytest.raises(IperammortamentoGovernedRegistryError) as raised:
        _build(wrapper)
    assert raised.value.code is IperammortamentoGovernedRegistryReasonCode.RELEASE_NOT_REGISTRABLE


def test_hybrid_release_is_rejected_before_registry_core(governed_chain, monkeypatch) -> None:
    _, approval, released, _ = governed_chain
    hybrid = release_tests._changed_candidate_binding(released)
    wrapper = IperammortamentoGovernedRegistryInputV1(
        approval_outcome=approval,
        publication_release_outcome=hybrid,
    )
    calls = 0

    def core(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1

    monkeypatch.setattr(registry_module, "build_governed_registry_genesis_v2", core)
    with pytest.raises(IperammortamentoGovernedRegistryError) as raised:
        _build(wrapper)
    assert (
        raised.value.code is IperammortamentoGovernedRegistryReasonCode.RELEASE_BOUNDARY_INCOHERENT
    )
    assert calls == 0


def test_core_exception_has_no_retry_and_memory_error_propagates(
    governed_chain, monkeypatch
) -> None:
    _, _, _, wrapper = governed_chain
    calls = 0

    def failing(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1
        raise RuntimeError("SENSITIVE")

    monkeypatch.setattr(registry_module, "build_governed_registry_genesis_v2", failing)
    with pytest.raises(IperammortamentoGovernedRegistryError) as raised:
        _build(wrapper)
    assert (
        raised.value.code
        is IperammortamentoGovernedRegistryReasonCode.REGISTRY_CORE_EXECUTION_FAILED
    )
    assert calls == 1

    def memory(*args, **kwargs):
        del args, kwargs
        raise MemoryError

    monkeypatch.setattr(registry_module, "build_governed_registry_genesis_v2", memory)
    with pytest.raises(MemoryError):
        _build(wrapper)


@pytest.mark.parametrize(
    ("phase", "expected_code"),
    [
        ("wrapper", IperammortamentoGovernedRegistryReasonCode.INPUT_WRAPPER_INCOHERENT),
        (
            "validator",
            IperammortamentoGovernedRegistryReasonCode.RELEASE_BOUNDARY_EXECUTION_FAILED,
        ),
        ("core", IperammortamentoGovernedRegistryReasonCode.REGISTRY_CORE_EXECUTION_FAILED),
        ("registry", IperammortamentoGovernedRegistryReasonCode.REGISTRY_OUTCOME_INCOHERENT),
    ],
)
def test_each_boundary_phase_maps_one_ordinary_exception_without_retry(
    governed_chain, monkeypatch, phase, expected_code
) -> None:
    _, _, _, wrapper = governed_chain
    calls = 0

    def failing(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1
        raise RuntimeError("SENSITIVE")

    if phase == "wrapper":
        monkeypatch.setattr(IperammortamentoGovernedRegistryInputV1, "model_dump_json", failing)
    elif phase == "validator":
        monkeypatch.setattr(
            registry_module,
            "validate_iperammortamento_publication_release_outcome",
            failing,
        )
    elif phase == "core":
        monkeypatch.setattr(registry_module, "build_governed_registry_genesis_v2", failing)
    else:
        monkeypatch.setattr(RulePackReleaseRegistryV2, "model_dump_json", failing)

    with pytest.raises(IperammortamentoGovernedRegistryError) as raised:
        _build(wrapper)
    assert raised.value.code is expected_code
    assert calls == 1


@pytest.mark.parametrize("exception_type", [MemoryError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize("phase", ["wrapper", "validator", "core", "registry"])
def test_control_flow_exceptions_propagate_from_every_boundary_phase(
    governed_chain, monkeypatch, phase, exception_type
) -> None:
    _, _, _, wrapper = governed_chain
    calls = 0

    def failing(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1
        raise exception_type()

    if phase == "wrapper":
        monkeypatch.setattr(IperammortamentoGovernedRegistryInputV1, "model_dump_json", failing)
    elif phase == "validator":
        monkeypatch.setattr(
            registry_module,
            "validate_iperammortamento_publication_release_outcome",
            failing,
        )
    elif phase == "core":
        monkeypatch.setattr(registry_module, "build_governed_registry_genesis_v2", failing)
    else:
        monkeypatch.setattr(RulePackReleaseRegistryV2, "model_dump_json", failing)

    with pytest.raises(exception_type):
        _build(wrapper)
    assert calls == 1


def test_untrusted_core_shape_type_and_activation_are_fail_closed(
    governed_chain, tmp_path, monkeypatch
) -> None:
    _, _, _, wrapper = governed_chain
    nominal = _build(wrapper)
    entry = nominal.entries[0]
    empty = _registry(nominal, entries=())
    foreign_approval, foreign_release, foreign_pack = generic_registry_tests.artifacts(tmp_path)
    second = build_governed_registry_genesis_v2(
        foreign_approval,
        foreign_release,
        foreign_pack,
        registry_entry_id="IT.PIE.TEST.REGISTRY-ENTRY.001",
        registry_id=EXPECTED_REGISTRY_ID,
        registered_at=_utc(EXPECTED_REGISTERED_AT),
    ).entries[0]
    multiple = _registry(nominal, entries=(entry, second))
    active = _entry(
        entry,
        activation_status=RulePackReleaseActivationStatus.ACTIVE,
        activated_at=_utc("2026-08-18T17:00:00Z"),
        active_from=_utc("2026-08-18T17:00:00Z"),
        active_to=_utc("2026-12-31T23:59:59Z"),
    )
    active_registry = _registry(nominal, entries=(active,))

    class RegistrySubclass(RulePackReleaseRegistryV2):
        pass

    subclass = RegistrySubclass.model_validate(nominal.model_dump(mode="python"))
    hostile_construct = RulePackReleaseRegistryV2.model_construct(
        registry_id=EXPECTED_REGISTRY_ID,
        entries=(),
        registry_sha256="0" * 64,
    )
    temporal_entry_values = entry.model_dump(
        mode="python",
        exclude={"registry_entry_sha256"},
    )
    temporal_entry_values.update(
        activation_status=RulePackReleaseActivationStatus.ACTIVE,
        activated_at=_utc("2026-08-18T18:00:00Z"),
        active_from=_utc("2026-08-18T17:00:00Z"),
        active_to=_utc("2026-12-31T23:59:59Z"),
    )
    temporal_entry_sha256 = registry_entry_v2_record_sha256(**temporal_entry_values)
    temporal_entry = RulePackReleaseRegistryEntryV2.model_construct(
        **temporal_entry_values,
        registry_entry_sha256=temporal_entry_sha256,
    )
    temporal_registry_values = {
        "schema_version": "afos.rule-pack-release-registry/v2",
        "registry_id": EXPECTED_REGISTRY_ID,
        "entries": (temporal_entry,),
    }
    temporal_registry_hash_values = {
        **temporal_registry_values,
        "entries": (
            {
                **temporal_entry_values,
                "registry_entry_sha256": temporal_entry_sha256,
            },
        ),
    }
    temporal_construct = RulePackReleaseRegistryV2.model_construct(
        **temporal_registry_values,
        registry_sha256=registry_v2_record_sha256(**temporal_registry_hash_values),
    )
    cases = (
        (object(), IperammortamentoGovernedRegistryReasonCode.REGISTRY_OUTCOME_INCOHERENT),
        (subclass, IperammortamentoGovernedRegistryReasonCode.REGISTRY_OUTCOME_INCOHERENT),
        (hostile_construct, IperammortamentoGovernedRegistryReasonCode.REGISTRY_OUTCOME_INCOHERENT),
        (
            temporal_construct,
            IperammortamentoGovernedRegistryReasonCode.REGISTRY_OUTCOME_INCOHERENT,
        ),
        (empty, IperammortamentoGovernedRegistryReasonCode.REGISTRY_OUTCOME_INCOHERENT),
        (multiple, IperammortamentoGovernedRegistryReasonCode.REGISTRY_OUTCOME_INCOHERENT),
        (active_registry, IperammortamentoGovernedRegistryReasonCode.UNAUTHORIZED_ACTIVATION),
    )
    for supplied, expected in cases:
        calls = 0

        def hostile_core(*args, _supplied=supplied, **kwargs):
            nonlocal calls
            del args, kwargs
            calls += 1
            return _supplied

        monkeypatch.setattr(
            registry_module,
            "build_governed_registry_genesis_v2",
            hostile_core,
        )
        with pytest.raises(IperammortamentoGovernedRegistryError) as raised:
            _build(wrapper)
        assert raised.value.code is expected
        assert calls == 1


def test_untrusted_core_id_timestamp_and_artifact_binding_are_rejected(
    governed_chain, monkeypatch
) -> None:
    _, _, _, wrapper = governed_chain
    nominal = _build(wrapper)
    entry = nominal.entries[0]
    wrong_id = _registry(nominal, registry_id="FOREIGN.REGISTRY.001")
    wrong_timestamp = _registry(
        nominal,
        entries=(_entry(entry, registered_at=_utc("2026-08-18T16:40:01Z")),),
    )
    wrong_artifact_id = _registry(
        nominal,
        entries=(_entry(entry, registry_entry_id="FOREIGN.REGISTRY-ENTRY.001"),),
    )
    for supplied, expected in (
        (wrong_id, IperammortamentoGovernedRegistryReasonCode.REGISTRY_OUTCOME_INCOHERENT),
        (wrong_timestamp, IperammortamentoGovernedRegistryReasonCode.REGISTRY_OUTCOME_INCOHERENT),
        (
            wrong_artifact_id,
            IperammortamentoGovernedRegistryReasonCode.REGISTRY_OUTCOME_INCOHERENT,
        ),
    ):
        monkeypatch.setattr(
            registry_module,
            "build_governed_registry_genesis_v2",
            lambda *args, _value=supplied, **kwargs: _value,
        )
        with pytest.raises(IperammortamentoGovernedRegistryError) as raised:
            _build(wrapper)
        assert raised.value.code is expected


def test_untrusted_core_foreign_coherent_artifacts_are_rejected(
    governed_chain, tmp_path, monkeypatch
) -> None:
    _, _, _, wrapper = governed_chain
    approval, release, pack = generic_registry_tests.artifacts(tmp_path)
    foreign = build_governed_registry_genesis_v2(
        approval,
        release,
        pack,
        registry_entry_id=EXPECTED_REGISTRY_ENTRY_ID,
        registry_id=EXPECTED_REGISTRY_ID,
        registered_at=_utc(EXPECTED_REGISTERED_AT),
    )
    monkeypatch.setattr(
        registry_module,
        "build_governed_registry_genesis_v2",
        lambda *args, **kwargs: foreign,
    )
    with pytest.raises(IperammortamentoGovernedRegistryError) as raised:
        _build(wrapper)
    assert (
        raised.value.code
        is IperammortamentoGovernedRegistryReasonCode.REGISTRY_ARTIFACT_BINDING_MISMATCH
    )


class _Input:
    def __init__(self, payload: bytes) -> None:
        self.buffer = io.BytesIO(payload)


class _Output:
    def __init__(
        self, *, short_bytes: int | None = None, flush_error: Exception | None = None
    ) -> None:
        self.buffer = self
        self.short_bytes = short_bytes
        self.flush_error = flush_error
        self.writes = 0
        self.flushes = 0
        self.payload = b""

    def write(self, payload: bytes) -> int:
        self.writes += 1
        written = len(payload) if self.short_bytes is None else self.short_bytes
        self.payload += payload[:written]
        return written

    def flush(self) -> None:
        self.flushes += 1
        if self.flush_error is not None:
            raise self.flush_error


def _cli_args(**changes) -> tuple[str, ...]:
    values = _arguments(**changes)
    return (
        "--expected-release-sha256",
        values["expected_release_sha256"],
        "--expected-executable-catalog-sha256",
        values["expected_executable_catalog_sha256"],
        "--expected-executable-rule-pack-sha256",
        values["expected_executable_rule_pack_sha256"],
        "--registry-entry-id",
        values["registry_entry_id"],
        "--registry-id",
        values["registry_id"],
        "--registered-at",
        values["registered_at"],
    )


def test_cli_nominal_is_canonical_and_single_write(
    governed_chain, monkeypatch, capsysbinary
) -> None:
    _, _, _, wrapper = governed_chain
    payload = wrapper.model_dump_json().encode("utf-8")
    monkeypatch.setattr(registry_cli.sys, "stdin", _Input(payload))
    code = registry_cli.main(_cli_args())
    captured = capsysbinary.readouterr()
    assert (code, captured.err) == (0, b"")
    registry = RulePackReleaseRegistryV2.model_validate_json(captured.out, strict=True)
    assert registry.registry_sha256 == REGISTRY_SHA256
    assert captured.out == _canonical(registry.model_dump(mode="json"))


def test_cli_stdout_is_single_write_flush_and_never_retries(governed_chain, monkeypatch) -> None:
    _, _, _, wrapper = governed_chain
    payload = wrapper.model_dump_json().encode("utf-8")
    output = _Output()
    monkeypatch.setattr(registry_cli.sys, "stdin", _Input(payload))
    monkeypatch.setattr(registry_cli.sys, "stdout", output)
    assert registry_cli.main(_cli_args()) == 0
    assert (output.writes, output.flushes, len(output.payload)) == (
        1,
        1,
        NOMINAL_STDOUT_BYTES,
    )

    short = _Output(short_bytes=17)
    monkeypatch.setattr(registry_cli.sys, "stdin", _Input(payload))
    monkeypatch.setattr(registry_cli.sys, "stdout", short)
    assert registry_cli.main(_cli_args()) == 1
    assert (short.writes, short.flushes, len(short.payload)) == (1, 0, 17)

    flush_failure = _Output(flush_error=OSError("SENSITIVE"))
    monkeypatch.setattr(registry_cli.sys, "stdin", _Input(payload))
    monkeypatch.setattr(registry_cli.sys, "stdout", flush_failure)
    assert registry_cli.main(_cli_args()) == 1
    assert (flush_failure.writes, flush_failure.flushes) == (1, 1)
    assert len(flush_failure.payload) == NOMINAL_STDOUT_BYTES


def test_cli_output_limit_fails_before_stdout(governed_chain, monkeypatch) -> None:
    _, _, _, wrapper = governed_chain
    output = _Output()
    monkeypatch.setattr(
        registry_cli.sys,
        "stdin",
        _Input(wrapper.model_dump_json().encode("utf-8")),
    )
    monkeypatch.setattr(registry_cli.sys, "stdout", output)

    def oversized(value):
        del value
        raise registry_cli._CliInputError("oversized")

    monkeypatch.setattr(registry_cli, "_canonical_json", oversized)
    assert registry_cli.main(_cli_args()) == 1
    assert (output.writes, output.flushes, output.payload) == (0, 0, b"")


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"\xef\xbb\xbf{}",
        b'{"x":1,"x":2}',
        b'{"x":1.0}',
        b'{"x":1e2}',
        b'{"x":NaN}',
        b'{"x":Infinity}',
        b'{"x":-Infinity}',
        b'{"x":"\xff"}',
        b"{} trailing",
        b"[]",
    ],
)
def test_cli_hostile_json_has_static_error_and_empty_stdout(
    payload, monkeypatch, capsysbinary
) -> None:
    monkeypatch.setattr(registry_cli.sys, "stdin", _Input(payload))
    assert registry_cli.main(_cli_args()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (registry_cli.STATIC_ERROR + "\n").encode()


@pytest.mark.parametrize(
    "argv",
    [
        (),
        ("--unknown", "SENSITIVE"),
        _cli_args() + ("POSITIONAL",),
        _cli_args()[:-2],
        ("--registry-id", "A", "--registry-id", "B"),
    ],
)
def test_cli_argv_prescan_is_exact(argv, monkeypatch, capsysbinary) -> None:
    monkeypatch.setattr(registry_cli.sys, "stdin", _Input(b"SENSITIVE"))
    assert registry_cli.main(argv) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (registry_cli.STATIC_ERROR + "\n").encode()


def test_cli_transport_limits_are_exact(monkeypatch) -> None:
    argv = _cli_args()
    assert len(argv) == registry_cli.MAX_ARGV_ITEMS == 12
    assert registry_cli._bounded_argv(argv) == argv
    with pytest.raises(registry_cli._CliInputError):
        registry_cli._bounded_argv(argv + ("EXTRA",))

    at_token_limit = list(argv)
    at_token_limit[1] = "a" * registry_cli.MAX_TOKEN_CHARS
    assert registry_cli._bounded_argv(tuple(at_token_limit))[1] == at_token_limit[1]
    at_token_limit[1] += "a"
    with pytest.raises(registry_cli._CliInputError):
        registry_cli._bounded_argv(tuple(at_token_limit))

    exact = b"x" * registry_cli.MAX_STDIN_BYTES
    monkeypatch.setattr(registry_cli.sys, "stdin", _Input(exact))
    assert len(registry_cli._read_bounded_stdin()) == registry_cli.MAX_STDIN_BYTES
    monkeypatch.setattr(registry_cli.sys, "stdin", _Input(exact + b"x"))
    with pytest.raises(registry_cli._CliInputError):
        registry_cli._read_bounded_stdin()


def test_cli_numeric_complexity_and_stdout_limits_are_exact() -> None:
    assert registry_cli._bounded_integer("9" * registry_cli.MAX_INTEGER_DIGITS) > 0
    with pytest.raises(registry_cli._CliInputError):
        registry_cli._bounded_integer("9" * (registry_cli.MAX_INTEGER_DIGITS + 1))

    depth_32: object = 0
    for _ in range(registry_cli.MAX_JSON_DEPTH - 1):
        depth_32 = [depth_32]
    registry_cli._validate_json_complexity(depth_32)
    with pytest.raises(registry_cli._CliInputError):
        registry_cli._validate_json_complexity([depth_32])

    registry_cli._validate_json_complexity([0] * (registry_cli.MAX_JSON_NODES - 1))
    with pytest.raises(registry_cli._CliInputError):
        registry_cli._validate_json_complexity([0] * registry_cli.MAX_JSON_NODES)

    overhead = len(registry_cli._canonical_json({"x": ""}))
    exact = registry_cli._canonical_json({"x": "a" * (registry_cli.MAX_STDOUT_BYTES - overhead)})
    assert len(exact) == registry_cli.MAX_STDOUT_BYTES
    with pytest.raises(registry_cli._CliInputError):
        registry_cli._canonical_json({"x": "a" * (registry_cli.MAX_STDOUT_BYTES - overhead + 1)})


def test_cli_extreme_json_depth_is_static_and_never_reaches_core(monkeypatch, capsysbinary) -> None:
    calls = 0

    def core(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1

    payload = b"[" * 2_000 + b"0" + b"]" * 2_000
    monkeypatch.setattr(registry_cli.sys, "stdin", _Input(payload))
    monkeypatch.setattr(registry_cli, "build_iperammortamento_governed_registry", core)
    assert registry_cli.main(_cli_args()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (registry_cli.STATIC_ERROR + "\n").encode()
    assert calls == 0


@pytest.mark.parametrize(
    "reason_code",
    [
        IperammortamentoGovernedRegistryReasonCode.REGISTRY_CORE_EXECUTION_FAILED,
        IperammortamentoGovernedRegistryReasonCode.RELEASE_BOUNDARY_EXECUTION_FAILED,
    ],
)
def test_cli_blocked_and_stdout_limit_have_empty_stdout(
    governed_chain, monkeypatch, capsysbinary, reason_code
) -> None:
    _, _, _, wrapper = governed_chain
    payload = wrapper.model_dump_json().encode("utf-8")
    monkeypatch.setattr(registry_cli.sys, "stdin", _Input(payload))
    monkeypatch.setattr(
        registry_cli,
        "build_iperammortamento_governed_registry",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            IperammortamentoGovernedRegistryError(reason_code)
        ),
    )
    assert registry_cli.main(_cli_args()) == 2
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (registry_cli.STATIC_BLOCKED + "\n").encode()

    with pytest.raises(registry_cli._CliInputError):
        registry_cli._canonical_json({"x": "a" * registry_cli.MAX_STDOUT_BYTES})


def test_real_subprocess_pipe_pr46_through_pr48(tmp_path) -> None:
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
    isolated_cwd = controlled_root / "run" / "pr48"
    isolated_cwd.mkdir(parents=True)

    env = {
        key: os.environ[key]
        for key in (
            "SystemRoot",
            "WINDIR",
            "COMSPEC",
            "TEMP",
            "TMP",
            "LOCALAPPDATA",
            "APPDATA",
            "PATHEXT",
        )
        if key in os.environ
    }
    env["PATH"] = os.pathsep.join(
        item
        for item in os.environ.get("PATH", "").split(os.pathsep)
        if str(repository_root).casefold() not in item.casefold()
    )
    env.update(
        PYTHONPATH=str(controlled_api_root),
        PYTHONDONTWRITEBYTECODE="1",
    )
    assert not (controlled_root / "rule-packs").exists()
    assert not (controlled_api_root / "rule-packs").exists()
    assert all(str(repository_root).casefold() not in value.casefold() for value in env.values())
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
            *release_tests._argv(
                None,
                **release_tests.APPROVED_ANCHORS,
            ),
        ),
        cwd=isolated_cwd,
        env=env,
        input=approval_process.stdout,
        capture_output=True,
        check=False,
    )
    assert (release_process.returncode, release_process.stderr) == (0, b"")
    released = release_tests.PublicationReleaseOutcomeV1.model_validate_json(release_process.stdout)
    assert released.rule_pack_release is not None
    assert released.executable_rule_pack is not None
    assert released.rule_pack_release.release_sha256 == EXPECTED_RELEASE_SHA256
    assert (
        released.executable_rule_pack.executable_catalog_sha256
        == EXPECTED_EXECUTABLE_CATALOG_SHA256
    )
    assert (
        released.executable_rule_pack.executable_rule_pack_sha256
        == EXPECTED_EXECUTABLE_RULE_PACK_SHA256
    )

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
            *_cli_args(),
        ),
        cwd=isolated_cwd,
        env=env,
        input=registry_input,
        capture_output=True,
        check=False,
    )
    assert (registry_process.returncode, registry_process.stderr) == (0, b"")
    registry = RulePackReleaseRegistryV2.model_validate_json(
        registry_process.stdout,
        strict=True,
    )
    assert registry.registry_sha256 == REGISTRY_SHA256
    assert registry.entries[0].registry_entry_sha256 == ENTRY_SHA256
    assert registry.entries[0].activation_status is RulePackReleaseActivationStatus.INACTIVE
    assert (
        registry.entries[0].activated_at,
        registry.entries[0].active_from,
        registry.entries[0].active_to,
    ) == (None, None, None)
    assert list(isolated_cwd.iterdir()) == []
