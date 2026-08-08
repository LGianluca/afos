from piemonte_approval_governance_builders import synthetic_piemonte_governance_inputs
from rule_pack_builders import (
    completed_policy_evaluation,
    completed_test_report,
    prepared_candidate,
    valid_publication_policy,
)

from afos_api.rule_packs.approval_governance import evaluate_approval_governance
from afos_api.rule_packs.approval_governance_models import (
    ActorKind,
    ApprovalRecordV1Status,
    AssuranceLevel,
    GovernanceProfile,
    GovernanceRole,
)


def test_synthetic_piemonte_future_process_has_one_accountable_human(tmp_path) -> None:
    candidate = prepared_candidate(tmp_path / "synthetic-pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    evaluation = completed_policy_evaluation(candidate, report, policy)
    humans, evidence, profile, assurance = synthetic_piemonte_governance_inputs(
        candidate, report, policy, evaluation
    )
    assert humans[0].actor_kind is ActorKind.HUMAN
    assert humans[0].actor_id == "YEPA_RESEARCH_GIANLUCA_LAMMINO"
    assert humans[0].role is GovernanceRole.ACCOUNTABLE_PUBLISHER
    assert evidence[0].actor_kind is ActorKind.AUTOMATED_SYSTEM
    assert evidence[0].reviewer_id == "YEPA_RESEARCH_LLM_REVIEWER"
    assert profile is GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER
    assert assurance is AssuranceLevel.HUMAN_CONFIRMED
    outcome = evaluate_approval_governance(
        candidate,
        report,
        policy,
        evaluation,
        humans,
        evidence,
        governance_profile=profile,
        assurance_level=assurance,
        approval_record_id="synthetic-not-real-approval",
        recorded_at="2026-07-31T14:00:00Z",
        recorded_by="synthetic-test-recorder",
    )
    assert outcome.approval_record is not None
    assert outcome.approval_record.status is ApprovalRecordV1Status.APPROVED
