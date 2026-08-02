from __future__ import annotations

from rule_pack_builders import (
    valid_automated_review_evidence,
    valid_human_approval_attestation,
)

from afos_api.rule_packs.approval_governance_models import (
    ActorKind,
    AssuranceLevel,
    GovernanceProfile,
    GovernanceRole,
)

PIEMONTE_AUTOMATED_REVIEWER_ID = "YEPA_RESEARCH_LLM_REVIEWER"
PIEMONTE_ACCOUNTABLE_PUBLISHER_ID = "YEPA_RESEARCH_GIANLUCA_LAMMINO"
PIEMONTE_GOVERNANCE_PROFILE = GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER
PIEMONTE_ASSURANCE_LEVEL = AssuranceLevel.HUMAN_CONFIRMED


def synthetic_piemonte_governance_inputs(candidate, report, policy, evaluation):
    """Return synthetic future inputs; never a real approval or release."""
    evidence = valid_automated_review_evidence(
        candidate,
        report,
        policy,
        evaluation,
        reviewer_id=PIEMONTE_AUTOMATED_REVIEWER_ID,
        actor_kind=ActorKind.AUTOMATED_SYSTEM,
    )
    human = valid_human_approval_attestation(
        candidate,
        report,
        policy,
        evaluation,
        actor_id=PIEMONTE_ACCOUNTABLE_PUBLISHER_ID,
        actor_kind=ActorKind.HUMAN,
        role=GovernanceRole.ACCOUNTABLE_PUBLISHER,
    )
    return (human,), (evidence,), PIEMONTE_GOVERNANCE_PROFILE, PIEMONTE_ASSURANCE_LEVEL
