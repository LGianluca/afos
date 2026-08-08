from __future__ import annotations

import pytest
from pre_eligibility_api_builders import api_envelope
from pre_eligibility_dossier_builders import completed_dossier, rebound_dossier
from pre_eligibility_evaluation_builders import evaluation_inputs
from pydantic import ValidationError

import afos_api.application.pre_eligibility_models as application_models
from afos_api.application.pre_eligibility import execute_pre_eligibility_workflow
from afos_api.application.pre_eligibility_models import (
    WORKFLOW_FINDING_MESSAGES,
    PreEligibilityApiRequest,
    PreEligibilityWorkflowFinding,
    PreEligibilityWorkflowOutcome,
    PreEligibilityWorkflowReasonCode,
    PreEligibilityWorkflowStatus,
)
from afos_api.rule_packs.pre_eligibility_dossier_markdown import (
    render_pre_eligibility_dossier_markdown,
)
from afos_api.rule_packs.pre_eligibility_dossier_models import (
    MAX_MARKDOWN_BYTES,
    DossierScopeAndLimitations,
)
from afos_api.rule_packs.pre_eligibility_evaluation import evaluate_pre_eligibility_case


def finding():
    code = PreEligibilityWorkflowReasonCode.INPUT_REVALIDATION_FAILED
    return PreEligibilityWorkflowFinding(reason_code=code, message=WORKFLOW_FINDING_MESSAGES[code])


def test_models_are_strict_frozen_extra_forbid_and_require_builtin_tuple():
    envelope = api_envelope()
    with pytest.raises(ValidationError):
        envelope.snapshot = envelope.snapshot
    payload = envelope.model_dump(mode="python")
    payload["extra"] = True
    with pytest.raises(ValidationError):
        PreEligibilityApiRequest.model_validate(payload)
    with pytest.raises(ValidationError):
        PreEligibilityWorkflowOutcome(
            status=PreEligibilityWorkflowStatus.BLOCKED,
            evaluation=None,
            dossier=None,
            markdown=None,
            blocking_findings=[finding()],
        )


@pytest.mark.parametrize(
    "values",
    [
        {
            "status": "COMPLETED",
            "evaluation": None,
            "dossier": None,
            "markdown": None,
            "blocking_findings": (),
        },
        {
            "status": "BLOCKED",
            "evaluation": None,
            "dossier": None,
            "markdown": None,
            "blocking_findings": (),
        },
    ],
)
def test_state_machine_rejects_basic_contradictions(values):
    with pytest.raises(ValidationError):
        PreEligibilityWorkflowOutcome(**values)


def test_state_machine_rejects_every_partial_artifact():
    snapshot, pack = evaluation_inputs()
    completed = execute_pre_eligibility_workflow(snapshot, pack)
    for field in ("evaluation", "dossier", "markdown"):
        values = {
            "status": PreEligibilityWorkflowStatus.BLOCKED,
            "evaluation": None,
            "dossier": None,
            "markdown": None,
            "blocking_findings": (finding(),),
        }
        values[field] = getattr(completed, field)
        with pytest.raises(ValidationError):
            PreEligibilityWorkflowOutcome(**values)


@pytest.mark.parametrize("markdown", ["", "no newline", "double\n\n"])
def test_markdown_shape_is_bounded(markdown):
    snapshot, pack = evaluation_inputs()
    evaluation = evaluate_pre_eligibility_case(snapshot, pack).evaluation
    dossier = completed_dossier()
    with pytest.raises(ValidationError):
        PreEligibilityWorkflowOutcome(
            status=PreEligibilityWorkflowStatus.COMPLETED,
            evaluation=evaluation,
            dossier=dossier,
            markdown=markdown,
            blocking_findings=(),
        )


def test_markdown_byte_limit_rejects_multibyte_content():
    snapshot, pack = evaluation_inputs()
    completed = execute_pre_eligibility_workflow(snapshot, pack)
    assert completed.evaluation is not None and completed.dossier is not None
    oversized = "é" * (MAX_MARKDOWN_BYTES // 2 + 1) + "\n"
    with pytest.raises(ValidationError):
        PreEligibilityWorkflowOutcome(
            status=PreEligibilityWorkflowStatus.COMPLETED,
            evaluation=completed.evaluation,
            dossier=completed.dossier,
            markdown=oversized,
            blocking_findings=(),
        )


@pytest.mark.parametrize("markdown", ["# arbitrary but valid\n", "altered dossier output\n"])
def test_completed_outcome_rejects_formally_valid_unbound_markdown(markdown):
    snapshot, pack = evaluation_inputs()
    completed = execute_pre_eligibility_workflow(snapshot, pack)
    assert completed.evaluation is not None and completed.dossier is not None
    with pytest.raises(ValidationError):
        PreEligibilityWorkflowOutcome(
            status=PreEligibilityWorkflowStatus.COMPLETED,
            evaluation=completed.evaluation,
            dossier=completed.dossier,
            markdown=markdown,
            blocking_findings=(),
        )


def test_completed_outcome_rejects_evaluation_dossier_measure_mismatch():
    snapshot, pack = evaluation_inputs()
    completed = execute_pre_eligibility_workflow(snapshot, pack)
    assert completed.evaluation is not None and completed.dossier is not None
    scope = completed.dossier.scope_and_limitations
    changed_scope = DossierScopeAndLimitations(
        measure_id="IT.PIE.OTHER",
        measure_version=scope.measure_version,
        as_of=scope.as_of,
        pack_version=scope.pack_version,
        missing_fact_paths=scope.missing_fact_paths,
    )
    changed = rebound_dossier(
        completed.dossier,
        measure_id="IT.PIE.OTHER",
        scope_and_limitations=changed_scope,
    )
    with pytest.raises(ValidationError):
        PreEligibilityWorkflowOutcome(
            status=PreEligibilityWorkflowStatus.COMPLETED,
            evaluation=completed.evaluation,
            dossier=changed,
            markdown=render_pre_eligibility_dossier_markdown(changed),
            blocking_findings=(),
        )


def test_completed_outcome_sanitizes_sensitive_renderer_exception(monkeypatch):
    snapshot, pack = evaluation_inputs()
    completed = execute_pre_eligibility_workflow(snapshot, pack)
    marker = "C:/customer/private-renderer-input.pdf"

    def explode(_dossier):
        raise RuntimeError(marker)

    monkeypatch.setattr(application_models, "render_pre_eligibility_dossier_markdown", explode)
    with pytest.raises(ValidationError) as captured:
        PreEligibilityWorkflowOutcome.model_validate_json(completed.model_dump_json())
    assert marker not in str(captured.value)
    assert "markdown binding validation failed" in str(captured.value)


def test_duplicate_unsorted_findings_and_hostile_public_inputs_are_rejected():
    item = finding()
    for invalid in ((item, item),):
        with pytest.raises(ValidationError):
            PreEligibilityWorkflowOutcome(
                status=PreEligibilityWorkflowStatus.BLOCKED,
                evaluation=None,
                dossier=None,
                markdown=None,
                blocking_findings=invalid,
            )
    snapshot, pack = evaluation_inputs()

    class SnapshotSubclass(type(snapshot)):
        pass

    subclass = SnapshotSubclass.model_validate_json(snapshot.model_dump_json())
    assert execute_pre_eligibility_workflow(subclass, pack).evaluation is None
    constructed = type(snapshot).model_construct(
        **{**snapshot.__dict__, "case_snapshot_sha256": "0" * 64}
    )
    assert execute_pre_eligibility_workflow(constructed, pack).evaluation is None
