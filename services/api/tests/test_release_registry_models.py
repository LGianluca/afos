from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError
from release_registry_builders import (
    registry,
    registry_entry,
    release_artifacts,
    resolution_request,
)

from afos_api.rule_packs.release_registry import resolve_executable_rule_pack
from afos_api.rule_packs.release_registry_hashes import (
    rule_pack_release_not_found_record_sha256,
)
from afos_api.rule_packs.release_registry_models import (
    MAX_REGISTRY_ENTRIES,
    RulePackReleaseActivationStatus,
    RulePackReleaseNotFoundRecordV0,
    RulePackReleaseRegistryEntryV0,
    RulePackReleaseRegistryV0,
    RulePackReleaseResolutionOutcome,
)


def test_models_are_strict_frozen_extra_forbid_and_round_trip() -> None:
    snapshot = registry()
    assert RulePackReleaseRegistryV0.model_validate_json(snapshot.model_dump_json()) == snapshot
    with pytest.raises(ValidationError):
        RulePackReleaseRegistryV0.model_validate(
            {**snapshot.model_dump(), "unexpected": "value"}
        )
    with pytest.raises(ValidationError):
        snapshot.registry_id = "changed"  # type: ignore[misc]


def test_entry_rejects_inverted_interval_and_metadata_mismatch() -> None:
    entry = registry_entry()
    payload = entry.model_dump()
    payload["active_from"] = date(2027, 1, 1)
    with pytest.raises(ValidationError):
        RulePackReleaseRegistryEntryV0.model_validate(payload)
    payload = entry.model_dump()
    payload["release_id"] = "different-release"
    with pytest.raises(ValidationError):
        RulePackReleaseRegistryEntryV0.model_validate(payload)


def test_activation_day_before_release_is_rejected_and_same_day_is_accepted() -> None:
    with pytest.raises(ValidationError):
        registry_entry(active_from=date(2026, 7, 30))
    assert registry_entry(active_from=date(2026, 7, 31)).active_from == date(
        2026, 7, 31
    )


def test_registry_rejects_noncanonical_order_duplicates_and_limits() -> None:
    historical_release, historical_pack = release_artifacts(
        release_id="release-historical-001",
        released_at="2025-12-31T15:00:00Z",
        pack_version="0.0.9",
    )
    first = registry_entry(
        registry_entry_id="entry-a",
        active_from=date(2026, 1, 1),
        active_to=date(2026, 6, 30),
        release=historical_release,
        pack=historical_pack,
    )
    second = registry_entry(
        registry_entry_id="entry-b",
        active_from=date(2026, 7, 31),
    )
    snapshot = registry((first, second))
    payload = snapshot.model_dump()
    payload["entries"] = tuple(reversed(snapshot.entries))
    with pytest.raises(ValidationError):
        RulePackReleaseRegistryV0.model_validate(payload)
    payload["entries"] = (first, first)
    with pytest.raises(ValidationError):
        RulePackReleaseRegistryV0.model_validate(payload)
    with pytest.raises(ValidationError):
        RulePackReleaseRegistryV0(
            registry_id="oversized",
            entries=tuple(first for _ in range(MAX_REGISTRY_ENTRIES + 1)),
            registry_sha256="0" * 64,
        )


def test_registry_rejects_incompatible_release_or_pack_reuse() -> None:
    first = registry_entry(registry_entry_id="entry-a")
    incompatible_release, incompatible_pack = release_artifacts(
        measure_id="IT.PIE.OTHER"
    )
    second = registry_entry(
        registry_entry_id="entry-b",
        active_from=date(2026, 7, 31),
        pack=incompatible_pack,
        release=incompatible_release,
    )
    payload = registry((first,)).model_dump()
    payload["entries"] = (first, second)
    payload["registry_sha256"] = "0" * 64
    with pytest.raises(ValidationError):
        RulePackReleaseRegistryV0.model_validate(payload)


def test_strict_models_reject_noncanonical_container_and_enum_input() -> None:
    payload = registry().model_dump()
    payload["entries"] = list(payload["entries"])
    with pytest.raises(ValidationError):
        RulePackReleaseRegistryV0.model_validate(payload)
    entry_payload = registry_entry().model_dump()
    entry_payload["activation_status"] = RulePackReleaseActivationStatus.ACTIVE.value
    with pytest.raises(ValidationError):
        RulePackReleaseRegistryEntryV0.model_validate(entry_payload)


def test_not_found_record_rejects_incomplete_or_wrong_hash() -> None:
    outcome = resolve_executable_rule_pack(
        registry(), resolution_request(as_of=date(2026, 7, 30))
    )
    record = outcome.not_found_record
    assert record is not None
    payload = record.model_dump()
    payload.pop("evaluation_id")
    with pytest.raises(ValidationError):
        RulePackReleaseNotFoundRecordV0.model_validate(payload)
    payload = record.model_dump()
    payload["registry_id"] = "altered-registry"
    with pytest.raises(ValidationError):
        RulePackReleaseNotFoundRecordV0.model_validate(payload)
    payload = record.model_dump()
    payload["not_found_sha256"] = "0" * 64
    with pytest.raises(ValidationError):
        RulePackReleaseNotFoundRecordV0.model_validate(payload)


def test_hash_coherent_not_found_change_is_a_distinct_audit_record() -> None:
    outcome = resolve_executable_rule_pack(
        registry(), resolution_request(as_of=date(2026, 7, 30))
    )
    record = outcome.not_found_record
    assert record is not None
    values = {
        name: getattr(record, name)
        for name in RulePackReleaseNotFoundRecordV0.model_fields
        if name != "not_found_sha256"
    }
    values["evaluation_id"] = "different-evaluation"
    changed = RulePackReleaseNotFoundRecordV0(
        **values,
        not_found_sha256=rule_pack_release_not_found_record_sha256(**values),
    )
    assert changed.not_found_sha256 != record.not_found_sha256
    assert changed != record


def test_not_found_outcome_requires_complete_record_and_no_pack() -> None:
    outcome = resolve_executable_rule_pack(
        registry(), resolution_request(as_of=date(2026, 7, 30))
    )
    payload = outcome.model_dump()
    payload["not_found_record"] = None
    with pytest.raises(ValidationError):
        RulePackReleaseResolutionOutcome.model_validate(payload)
    payload = outcome.model_dump()
    payload["executable_rule_pack"] = registry_entry().executable_rule_pack
    with pytest.raises(ValidationError):
        RulePackReleaseResolutionOutcome.model_validate(payload)
