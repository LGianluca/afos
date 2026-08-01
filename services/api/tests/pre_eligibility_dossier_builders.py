from __future__ import annotations

from pre_eligibility_evaluation_builders import evaluation_inputs

from afos_api.rule_packs.pre_eligibility_dossier import build_pre_eligibility_dossier
from afos_api.rule_packs.pre_eligibility_dossier_hashes import (
    pre_eligibility_dossier_record_sha256,
)
from afos_api.rule_packs.pre_eligibility_dossier_models import PreEligibilityDossier
from afos_api.rule_packs.pre_eligibility_evaluation import evaluate_pre_eligibility_case


def dossier_inputs(*, rule_count: int = 1, value: str | None = "IT-21"):
    snapshot, pack = evaluation_inputs(rule_count=rule_count, value=value)
    evaluation = evaluate_pre_eligibility_case(snapshot, pack)
    return snapshot, pack, evaluation


def completed_dossier(*, rule_count: int = 1, value: str | None = "IT-21"):
    snapshot, pack, evaluation = dossier_inputs(rule_count=rule_count, value=value)
    outcome = build_pre_eligibility_dossier(snapshot, pack, evaluation)
    assert outcome.dossier is not None
    return outcome.dossier


def dossier_values(dossier: PreEligibilityDossier) -> dict[str, object]:
    return {
        name: getattr(dossier, name)
        for name in PreEligibilityDossier.model_fields
        if name != "pre_eligibility_dossier_sha256"
    }


def rebound_dossier(dossier: PreEligibilityDossier, **changes: object):
    values = {**dossier_values(dossier), **changes}
    return PreEligibilityDossier(
        **values,
        pre_eligibility_dossier_sha256=pre_eligibility_dossier_record_sha256(**values),
    )
