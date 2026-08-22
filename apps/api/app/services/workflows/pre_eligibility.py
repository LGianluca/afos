from __future__ import annotations

from app.models.case_intake import PreEligibilityCaseSnapshot
from app.models.pre_eligibility import (
    PRE_ELIGIBILITY_WORKFLOW_OUTCOME_VERSION,
    WORKFLOW_FINDING_MESSAGES,
    PreEligibilityWorkflowFinding,
    PreEligibilityWorkflowOutcome,
    PreEligibilityWorkflowReasonCode,
    PreEligibilityWorkflowStatus,
)
from app.models.pre_eligibility_dossier import (
    MAX_MARKDOWN_BYTES,
    PreEligibilityDossierOutcome,
    PreEligibilityDossierStatus,
)
from app.models.pre_eligibility_evaluation import (
    PreEligibilityEvaluationOutcome,
    PreEligibilityEvaluationStatus,
)
from app.models.release import ExecutableRulePack
from app.api.rule_packs.pre_eligibility_dossier import build_pre_eligibility_dossier
from app.api.rule_packs.pre_eligibility_dossier_markdown import (
    render_pre_eligibility_dossier_markdown,
)
from app.api.rule_packs.pre_eligibility_evaluation import evaluate_pre_eligibility_case


def execute_pre_eligibility_workflow(
    snapshot: PreEligibilityCaseSnapshot,
    executable_rule_pack: ExecutableRulePack,
) -> PreEligibilityWorkflowOutcome:
    """Evaluate, build and render one deterministic pre-eligibility dossier.

    The coordinator intentionally runs twice in v0: once here and once as the
    dossier builder's integrity replay. No partial artifact crosses this boundary.
    """
    try:
        if type(snapshot) is not PreEligibilityCaseSnapshot:
            raise TypeError("unsupported snapshot")
        case = PreEligibilityCaseSnapshot.model_validate_json(
            PreEligibilityCaseSnapshot.model_dump_json(snapshot)
        )
        if type(executable_rule_pack) is not ExecutableRulePack:
            raise TypeError("unsupported executable pack")
        pack = ExecutableRulePack.model_validate_json(
            ExecutableRulePack.model_dump_json(executable_rule_pack)
        )
    except Exception:
        return _blocked(PreEligibilityWorkflowReasonCode.INPUT_REVALIDATION_FAILED)

    try:
        raw_evaluation = evaluate_pre_eligibility_case(case, pack)
        if type(raw_evaluation) is not PreEligibilityEvaluationOutcome:
            raise TypeError("unsupported evaluation outcome")
        evaluation_outcome = PreEligibilityEvaluationOutcome.model_validate_json(
            PreEligibilityEvaluationOutcome.model_dump_json(raw_evaluation)
        )
    except Exception:
        return _blocked(PreEligibilityWorkflowReasonCode.EVALUATION_BLOCKED)
    if evaluation_outcome.status is not PreEligibilityEvaluationStatus.COMPLETED:
        return _blocked(PreEligibilityWorkflowReasonCode.EVALUATION_BLOCKED)

    try:
        raw_dossier = build_pre_eligibility_dossier(case, pack, evaluation_outcome)
        if type(raw_dossier) is not PreEligibilityDossierOutcome:
            raise TypeError("unsupported dossier outcome")
        dossier_outcome = PreEligibilityDossierOutcome.model_validate_json(
            PreEligibilityDossierOutcome.model_dump_json(raw_dossier)
        )
    except Exception:
        return _blocked(PreEligibilityWorkflowReasonCode.DOSSIER_BLOCKED)
    if dossier_outcome.status is not PreEligibilityDossierStatus.COMPLETED:
        return _blocked(PreEligibilityWorkflowReasonCode.DOSSIER_BLOCKED)
    evaluation = evaluation_outcome.evaluation
    dossier = dossier_outcome.dossier
    if evaluation is None or dossier is None:
        return _blocked(PreEligibilityWorkflowReasonCode.DOSSIER_BLOCKED)

    try:
        markdown = render_pre_eligibility_dossier_markdown(dossier)
        if (
            type(markdown) is not str
            or not markdown
            or len(markdown.encode("utf-8")) > MAX_MARKDOWN_BYTES
            or not markdown.endswith("\n")
            or markdown.endswith("\n\n")
        ):
            raise ValueError("unsupported markdown")
    except Exception:
        return _blocked(PreEligibilityWorkflowReasonCode.MARKDOWN_RENDERING_FAILED)

    try:
        return PreEligibilityWorkflowOutcome(
            schema_version=PRE_ELIGIBILITY_WORKFLOW_OUTCOME_VERSION,
            status=PreEligibilityWorkflowStatus.COMPLETED,
            evaluation=evaluation,
            dossier=dossier,
            markdown=markdown,
            blocking_findings=(),
        )
    except Exception:
        return _blocked(PreEligibilityWorkflowReasonCode.RESULT_CONSTRUCTION_FAILED)


def _blocked(reason_code: PreEligibilityWorkflowReasonCode) -> PreEligibilityWorkflowOutcome:
    finding = PreEligibilityWorkflowFinding(
        reason_code=reason_code,
        message=WORKFLOW_FINDING_MESSAGES[reason_code],
    )
    return PreEligibilityWorkflowOutcome(
        status=PreEligibilityWorkflowStatus.BLOCKED,
        evaluation=None,
        dossier=None,
        markdown=None,
        blocking_findings=(finding,),
    )
