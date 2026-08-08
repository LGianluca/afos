from __future__ import annotations

from rule_pack_builders import (
    completed_governed_approval_record,
    completed_governed_publication_release,
    completed_policy_evaluation,
    completed_test_report,
    prepared_candidate,
    valid_publication_policy,
)

from afos_api.rule_packs.approval_governance_models import AssuranceLevel, GovernanceProfile
from afos_api.rule_packs.release_governance import build_publication_release_v1
from afos_api.rule_packs.release_governance_models import ExecutableRulePackV1, RulePackReleaseV1
from afos_api.rule_packs.release_models import PublicationReleaseOutcomeStatus


def bundle(tmp_path):
    candidate = prepared_candidate(tmp_path / "pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    evaluation = completed_policy_evaluation(candidate, report, policy)
    approval = completed_governed_approval_record(candidate, report, policy, evaluation)
    return candidate, report, policy, evaluation, approval


def test_governed_release_propagates_assurance(tmp_path) -> None:
    values = bundle(tmp_path)
    release, pack = completed_governed_publication_release(*values)
    assert release.governance_profile is GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER
    assert pack.assurance_level is AssuranceLevel.HUMAN_CONFIRMED
    assert RulePackReleaseV1.model_validate_json(release.model_dump_json()) == release
    assert ExecutableRulePackV1.model_validate_json(pack.model_dump_json()) == pack


def test_v1_release_rejects_v0_approval(tmp_path) -> None:
    candidate, report, policy, evaluation, _ = bundle(tmp_path)
    from rule_pack_builders import completed_approval_record

    legacy = completed_approval_record(candidate, report, policy, evaluation)
    outcome = build_publication_release_v1(
        candidate,
        report,
        policy,
        evaluation,
        legacy,
        release_id="release-001",
        released_at="2026-07-31T15:00:00Z",
        released_by="operator-id",
        decision_record_id="decision-001",
    )
    assert outcome.status is PublicationReleaseOutcomeStatus.BLOCKED
    assert outcome.rule_pack_release is None
    assert outcome.executable_rule_pack is None


def test_governance_tampering_is_hash_rejected(tmp_path) -> None:
    release, pack = completed_governed_publication_release(*bundle(tmp_path))
    assert pack.model_copy(update={"assurance_level": AssuranceLevel.PROVISIONAL})
    try:
        ExecutableRulePackV1.model_validate_json(
            pack.model_copy(
                update={"assurance_level": AssuranceLevel.PROVISIONAL}
            ).model_dump_json()
        )
    except Exception:
        pass
    else:
        raise AssertionError("tampered governed pack was accepted")
    assert release.assurance_level is AssuranceLevel.HUMAN_CONFIRMED
