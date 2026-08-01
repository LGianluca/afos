from __future__ import annotations

import pytest
from pydantic import ValidationError
from rule_pack_builders import (
    completed_approval_record,
    completed_policy_evaluation,
    completed_publication_release,
    completed_test_report,
    prepared_candidate,
    prepared_candidate_with_rule_count,
    valid_publication_policy,
)

from afos_api.rule_packs.release_hashes import (
    executable_rule_catalog_sha256,
    executable_rule_pack_record_sha256,
    rule_pack_release_record_sha256,
)
from afos_api.rule_packs.release_models import (
    ExecutableRulePack,
    PublicationReleaseBlockingFinding,
    PublicationReleaseBlockingReasonCode,
    PublicationReleaseOutcome,
    PublicationReleaseOutcomeStatus,
    PublicationReleaseViolation,
    PublicationReleaseViolationCode,
    RuleLifecycleTransition,
    RulePackRelease,
)


def _released(tmp_path, *, second_rule=False):
    candidate = prepared_candidate(tmp_path / "pack", second_rule=second_rule)
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    evaluation = completed_policy_evaluation(candidate, report, policy)
    approval = completed_approval_record(candidate, report, policy, evaluation)
    outcome = completed_publication_release(
        candidate, report, policy, evaluation, approval
    )
    assert outcome.rule_pack_release is not None
    assert outcome.executable_rule_pack is not None
    return outcome


def test_models_are_strict_frozen_extra_forbid_and_json_round_trip(tmp_path):
    outcome = _released(tmp_path)
    release = outcome.rule_pack_release
    pack = outcome.executable_rule_pack
    assert release is not None and pack is not None
    assert RulePackRelease.model_validate_json(release.model_dump_json()) == release
    assert ExecutableRulePack.model_validate_json(pack.model_dump_json()) == pack
    with pytest.raises(ValidationError):
        RulePackRelease.model_validate({**release.model_dump(), "extra": True})
    with pytest.raises(ValidationError):
        ExecutableRulePack.model_validate(
            {**pack.model_dump(), "entries": list(pack.entries)}
        )
    with pytest.raises(ValidationError):
        PublicationReleaseOutcome.model_validate(
            {**outcome.model_dump(), "status": "RELEASED"}
        )
    with pytest.raises(ValidationError):
        release.release_id = "changed"  # type: ignore[misc]


def test_unknown_enums_and_non_static_messages_are_rejected():
    with pytest.raises(ValidationError):
        PublicationReleaseViolation(
            reason_code="UNKNOWN",  # type: ignore[arg-type]
            message="unknown",
        )
    with pytest.raises(ValidationError):
        PublicationReleaseBlockingFinding(
            reason_code=PublicationReleaseBlockingReasonCode.RELEASE_BUILD_FAILED,
            message="free text",
        )


def test_state_machine_rejects_hash_coherent_contradictions(tmp_path):
    outcome = _released(tmp_path)
    release = outcome.rule_pack_release
    pack = outcome.executable_rule_pack
    assert release is not None and pack is not None
    violation = PublicationReleaseViolation(
        reason_code=PublicationReleaseViolationCode.APPROVAL_RECORD_NOT_APPROVED,
        message="approval record does not authorize release",
    )
    finding = PublicationReleaseBlockingFinding(
        reason_code=PublicationReleaseBlockingReasonCode.RELEASE_BUILD_FAILED,
        message="rule pack release construction failed",
    )
    contradictory = [
        {
            "status": PublicationReleaseOutcomeStatus.RELEASED,
            "rule_pack_release": release,
            "executable_rule_pack": pack,
            "release_violations": (violation,),
            "blocking_findings": (),
        },
        {
            "status": PublicationReleaseOutcomeStatus.NOT_RELEASED,
            "rule_pack_release": release,
            "executable_rule_pack": pack,
            "release_violations": (violation,),
            "blocking_findings": (),
        },
        {
            "status": PublicationReleaseOutcomeStatus.BLOCKED,
            "rule_pack_release": None,
            "executable_rule_pack": None,
            "release_violations": (violation,),
            "blocking_findings": (finding,),
        },
    ]
    for values in contradictory:
        with pytest.raises(ValidationError):
            PublicationReleaseOutcome(**values)


def test_duplicate_entries_are_rejected_even_with_rehashed_pack(tmp_path):
    pack = _released(tmp_path).executable_rule_pack
    assert pack is not None
    entries = (pack.entries[0], pack.entries[0])
    values = {
        **pack.model_dump(exclude={"executable_rule_pack_sha256"}),
        "entries": entries,
        "executable_catalog_sha256": executable_rule_catalog_sha256(entries),
    }
    digest = executable_rule_pack_record_sha256(**values)
    with pytest.raises(ValidationError):
        ExecutableRulePack(**values, executable_rule_pack_sha256=digest)


def test_unordered_entries_are_rejected_with_rehashed_catalog_and_pack(tmp_path):
    pack = _released(tmp_path, second_rule=True).executable_rule_pack
    assert pack is not None and len(pack.entries) == 2
    entries = tuple(reversed(pack.entries))
    values = {
        **pack.model_dump(exclude={"executable_rule_pack_sha256"}),
        "entries": entries,
        "executable_catalog_sha256": executable_rule_catalog_sha256(entries),
    }
    digest = executable_rule_pack_record_sha256(**values)
    with pytest.raises(ValidationError):
        ExecutableRulePack(**values, executable_rule_pack_sha256=digest)


def test_duplicate_transitions_are_rejected_with_rehashed_release(tmp_path):
    release = _released(tmp_path).rule_pack_release
    assert release is not None
    transitions = (release.transitions[0], release.transitions[0])
    values = {
        **release.model_dump(exclude={"release_sha256"}),
        "transitions": transitions,
    }
    digest = rule_pack_release_record_sha256(**values)
    with pytest.raises(ValidationError):
        RulePackRelease(**values, release_sha256=digest)


def test_same_rule_id_with_two_versions_is_rejected_with_rehashed_release(tmp_path):
    release = _released(tmp_path).rule_pack_release
    assert release is not None
    first = release.transitions[0]
    second = RuleLifecycleTransition.model_validate(
        {**first.model_dump(), "rule_version": "2.0.0"}
    )
    transitions = (first, second)
    assert tuple((item.rule_id, item.rule_version) for item in transitions) == tuple(
        sorted((item.rule_id, item.rule_version) for item in transitions)
    )
    values = {
        **release.model_dump(exclude={"release_sha256"}),
        "transitions": transitions,
    }
    digest = rule_pack_release_record_sha256(**values)
    with pytest.raises(ValidationError):
        RulePackRelease(**values, release_sha256=digest)


def test_unordered_transitions_are_rejected_with_rehashed_release(tmp_path):
    release = _released(tmp_path, second_rule=True).rule_pack_release
    assert release is not None and len(release.transitions) == 2
    transitions = tuple(reversed(release.transitions))
    values = {
        **release.model_dump(exclude={"release_sha256"}),
        "transitions": transitions,
    }
    digest = rule_pack_release_record_sha256(**values)
    with pytest.raises(ValidationError):
        RulePackRelease(**values, release_sha256=digest)


def test_empty_and_101_entry_packs_are_rejected(tmp_path):
    pack = _released(tmp_path).executable_rule_pack
    assert pack is not None
    for entries in ((), pack.entries * 101):
        values = {
            **pack.model_dump(exclude={"executable_rule_pack_sha256"}),
            "entries": entries,
            "executable_catalog_sha256": executable_rule_catalog_sha256(entries),
        }
        digest = executable_rule_pack_record_sha256(**values)
        with pytest.raises(ValidationError):
            ExecutableRulePack(**values, executable_rule_pack_sha256=digest)


def test_100_rule_release_is_accepted(tmp_path):
    candidate = prepared_candidate_with_rule_count(tmp_path / "pack", 100)
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    evaluation = completed_policy_evaluation(candidate, report, policy)
    approval = completed_approval_record(candidate, report, policy, evaluation)
    outcome = completed_publication_release(
        candidate, report, policy, evaluation, approval
    )
    assert outcome.status is PublicationReleaseOutcomeStatus.RELEASED
    assert outcome.executable_rule_pack is not None
    assert len(outcome.executable_rule_pack.entries) == 100


def test_release_and_pack_binding_mismatch_is_rejected(tmp_path):
    outcome = _released(tmp_path)
    pack = outcome.executable_rule_pack
    release = outcome.rule_pack_release
    assert pack is not None and release is not None
    values = {
        **pack.model_dump(exclude={"executable_rule_pack_sha256"}),
        "release_id": "release-other",
        "entries": pack.entries,
    }
    digest = executable_rule_pack_record_sha256(**values)
    other_pack = ExecutableRulePack(**values, executable_rule_pack_sha256=digest)
    with pytest.raises(ValidationError):
        PublicationReleaseOutcome(
            status=PublicationReleaseOutcomeStatus.RELEASED,
            rule_pack_release=release,
            executable_rule_pack=other_pack,
            release_violations=(),
            blocking_findings=(),
        )
