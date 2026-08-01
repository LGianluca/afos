from __future__ import annotations

from datetime import date

from release_registry_builders import registry, registry_entry, resolution_request

from afos_api.rule_packs.release_registry import resolve_executable_rule_pack
from afos_api.rule_packs.release_registry_hashes import (
    rule_pack_release_not_found_sha256,
    rule_pack_release_registry_entry_sha256,
    rule_pack_release_registry_sha256,
    rule_pack_release_resolution_sha256,
)
from afos_api.rule_packs.release_registry_models import RulePackReleaseResolutionStatus


def test_registry_hashes_are_deterministic_and_domain_separated() -> None:
    entry = registry_entry()
    snapshot = registry((entry,))
    outcome = resolve_executable_rule_pack(snapshot, resolution_request())
    assert outcome.status is RulePackReleaseResolutionStatus.RESOLVED
    assert outcome.resolution_record is not None

    entry_digest = rule_pack_release_registry_entry_sha256(entry)
    registry_digest = rule_pack_release_registry_sha256(snapshot)
    resolution_digest = rule_pack_release_resolution_sha256(outcome.resolution_record)
    assert entry_digest == entry.registry_entry_sha256
    assert registry_digest == snapshot.registry_sha256
    assert resolution_digest == outcome.resolution_record.resolution_sha256
    assert len({entry_digest, registry_digest, resolution_digest}) == 3


def test_registry_hash_golden_values() -> None:
    entry = registry_entry()
    snapshot = registry((entry,))
    outcome = resolve_executable_rule_pack(snapshot, resolution_request())
    assert outcome.resolution_record is not None
    assert entry.registry_entry_sha256 == (
        "5a77f73935c33fd7a57efa86f51ce69b8d328dce127ae048df427e7531648085"
    )
    assert snapshot.registry_sha256 == (
        "95615a0946d5f2f7b9eab46f2a683e781db4e03b06e47631cf7be06bc59faffb"
    )
    assert outcome.resolution_record.resolution_sha256 == (
        "fbc77f355bc06e30c9bf030f6e9f35e8854c3554d5ad03d48f36b632c41963ed"
    )


def test_not_found_record_binds_request_and_registry_without_replay() -> None:
    snapshot = registry()
    first = resolve_executable_rule_pack(
        snapshot, resolution_request(as_of=date(2026, 7, 30))
    )
    different_request = resolve_executable_rule_pack(
        snapshot,
        resolution_request(
            as_of=date(2026, 7, 29),
            evaluation_id="release-resolution-002",
        ),
    )
    different_registry = resolve_executable_rule_pack(
        registry(registry_id="rule-pack-registry-other"),
        resolution_request(as_of=date(2026, 7, 30)),
    )
    records = (
        first.not_found_record,
        different_request.not_found_record,
        different_registry.not_found_record,
    )
    assert all(record is not None for record in records)
    digests = tuple(record.not_found_sha256 for record in records if record is not None)
    assert len(set(digests)) == 3
    assert first.not_found_record is not None
    assert rule_pack_release_not_found_sha256(first.not_found_record) == (
        first.not_found_record.not_found_sha256
    )


def test_not_found_hash_golden_value() -> None:
    outcome = resolve_executable_rule_pack(
        registry(),
        resolution_request(as_of=date(2026, 7, 30)),
    )
    assert outcome.not_found_record is not None
    assert outcome.not_found_record.not_found_sha256 == (
        "6dbe532e5785d0a0dcebb32347118b25627015d909c111b52fefcad0555ad77e"
    )
