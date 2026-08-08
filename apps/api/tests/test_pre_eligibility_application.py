from __future__ import annotations

from pathlib import Path

import pytest
from pre_eligibility_api_builders import api_inputs
from pre_eligibility_evaluation_builders import rebound_snapshot

import afos_api.application.pre_eligibility as boundary
import afos_api.rule_packs.pre_eligibility_dossier as dossier_boundary
from afos_api.application.pre_eligibility_models import (
    PreEligibilityWorkflowReasonCode,
    PreEligibilityWorkflowStatus,
)
from afos_api.rule_packs.pre_eligibility_dossier_models import (
    DOSSIER_FINDING_MESSAGES,
    PreEligibilityDossierFinding,
    PreEligibilityDossierOutcome,
    PreEligibilityDossierReasonCode,
    PreEligibilityDossierStatus,
)
from afos_api.rule_packs.pre_eligibility_evaluation_models import (
    FINDING_MESSAGES,
    PreEligibilityEvaluationFinding,
    PreEligibilityEvaluationOutcome,
    PreEligibilityEvaluationReasonCode,
    PreEligibilityEvaluationStatus,
)
from afos_api.rules.models import AggregateState


@pytest.mark.parametrize(
    ("value", "state"),
    [
        ("IT-21", AggregateState.ELIGIBLE),
        ("IT-99", AggregateState.NOT_ELIGIBLE),
        (None, AggregateState.NOT_DETERMINABLE),
    ],
)
def test_completed_workflow_is_coherent_deterministic_and_immutable(value, state):
    snapshot, pack = api_inputs(value=value)
    before = (snapshot.model_dump_json(), pack.model_dump_json())
    first = boundary.execute_pre_eligibility_workflow(snapshot, pack)
    second = boundary.execute_pre_eligibility_workflow(snapshot, pack)
    assert first.status is PreEligibilityWorkflowStatus.COMPLETED
    assert first.evaluation is not None and first.evaluation.aggregate_state is state
    assert first.dossier is not None and first.dossier.eligibility_state is state
    assert first.markdown is not None and f"**{state.value}**" in first.markdown
    assert first == second
    assert type(first).model_validate_json(first.model_dump_json()) == first
    assert (snapshot.model_dump_json(), pack.model_dump_json()) == before


def test_evaluation_block_stops_downstream_and_returns_no_partial_artifacts(monkeypatch):
    snapshot, pack = api_inputs()
    finding = PreEligibilityEvaluationFinding(
        reason_code=PreEligibilityEvaluationReasonCode.INPUT_REVALIDATION_FAILED,
        message=FINDING_MESSAGES[PreEligibilityEvaluationReasonCode.INPUT_REVALIDATION_FAILED],
    )
    blocked = PreEligibilityEvaluationOutcome(
        status=PreEligibilityEvaluationStatus.BLOCKED,
        evaluation=None,
        blocking_findings=(finding,),
    )
    calls = {"dossier": 0, "renderer": 0}
    monkeypatch.setattr(boundary, "evaluate_pre_eligibility_case", lambda *_args: blocked)
    monkeypatch.setattr(
        boundary,
        "build_pre_eligibility_dossier",
        lambda *_args: calls.__setitem__("dossier", calls["dossier"] + 1),
    )
    monkeypatch.setattr(
        boundary,
        "render_pre_eligibility_dossier_markdown",
        lambda *_args: calls.__setitem__("renderer", calls["renderer"] + 1),
    )
    outcome = boundary.execute_pre_eligibility_workflow(snapshot, pack)
    assert outcome.evaluation is outcome.dossier is outcome.markdown is None
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityWorkflowReasonCode.EVALUATION_BLOCKED
    )
    assert calls == {"dossier": 0, "renderer": 0}


@pytest.mark.parametrize(
    ("field", "value"),
    [("measure_id", "IT.PIE.OTHER"), ("measure_version", "other-version")],
)
def test_measure_mismatch_stops_dossier_and_renderer(monkeypatch, field, value):
    snapshot, pack = api_inputs()
    snapshot = rebound_snapshot(snapshot, **{field: value})
    calls = {"dossier": 0, "renderer": 0}
    monkeypatch.setattr(
        boundary,
        "build_pre_eligibility_dossier",
        lambda *_args: calls.__setitem__("dossier", calls["dossier"] + 1),
    )
    monkeypatch.setattr(
        boundary,
        "render_pre_eligibility_dossier_markdown",
        lambda *_args: calls.__setitem__("renderer", calls["renderer"] + 1),
    )
    outcome = boundary.execute_pre_eligibility_workflow(snapshot, pack)
    assert outcome.status is PreEligibilityWorkflowStatus.BLOCKED
    assert outcome.evaluation is outcome.dossier is outcome.markdown is None
    assert calls == {"dossier": 0, "renderer": 0}


def test_dossier_block_stops_renderer_and_discards_evaluation(monkeypatch):
    snapshot, pack = api_inputs()
    finding = PreEligibilityDossierFinding(
        reason_code=PreEligibilityDossierReasonCode.REPLAY_FAILED,
        message=DOSSIER_FINDING_MESSAGES[PreEligibilityDossierReasonCode.REPLAY_FAILED],
    )
    blocked = PreEligibilityDossierOutcome(
        status=PreEligibilityDossierStatus.BLOCKED,
        dossier=None,
        blocking_findings=(finding,),
    )
    monkeypatch.setattr(boundary, "build_pre_eligibility_dossier", lambda *_args: blocked)
    monkeypatch.setattr(
        boundary,
        "render_pre_eligibility_dossier_markdown",
        lambda *_args: pytest.fail("renderer called"),
    )
    outcome = boundary.execute_pre_eligibility_workflow(snapshot, pack)
    assert outcome.evaluation is outcome.dossier is outcome.markdown is None
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityWorkflowReasonCode.DOSSIER_BLOCKED
    )


@pytest.mark.parametrize("hostile", [object(), "wrong", 1])
def test_wrong_boundary_outputs_are_sanitized(monkeypatch, hostile):
    snapshot, pack = api_inputs()
    monkeypatch.setattr(boundary, "evaluate_pre_eligibility_case", lambda *_args: hostile)
    outcome = boundary.execute_pre_eligibility_workflow(snapshot, pack)
    assert outcome.status is PreEligibilityWorkflowStatus.BLOCKED
    assert outcome.evaluation is outcome.dossier is outcome.markdown is None


@pytest.mark.parametrize("hostile", [object(), "wrong", 1])
def test_wrong_dossier_outputs_are_sanitized(monkeypatch, hostile):
    snapshot, pack = api_inputs()
    monkeypatch.setattr(boundary, "build_pre_eligibility_dossier", lambda *_args: hostile)
    outcome = boundary.execute_pre_eligibility_workflow(snapshot, pack)
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityWorkflowReasonCode.DOSSIER_BLOCKED
    )
    assert outcome.evaluation is outcome.dossier is outcome.markdown is None


@pytest.mark.parametrize("hostile", [object(), b"markdown\n", "missing newline", "double\n\n"])
def test_wrong_renderer_outputs_are_sanitized(monkeypatch, hostile):
    snapshot, pack = api_inputs()
    monkeypatch.setattr(
        boundary, "render_pre_eligibility_dossier_markdown", lambda *_args: hostile
    )
    outcome = boundary.execute_pre_eligibility_workflow(snapshot, pack)
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityWorkflowReasonCode.MARKDOWN_RENDERING_FAILED
    )
    assert outcome.evaluation is outcome.dossier is outcome.markdown is None


def test_sensitive_renderer_exception_is_sanitized(monkeypatch):
    snapshot, pack = api_inputs()
    marker = "C:/customer/private-offer.pdf"

    def explode(_dossier):
        raise RuntimeError(marker)

    monkeypatch.setattr(boundary, "render_pre_eligibility_dossier_markdown", explode)
    outcome = boundary.execute_pre_eligibility_workflow(snapshot, pack)
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityWorkflowReasonCode.MARKDOWN_RENDERING_FAILED
    )
    assert marker not in outcome.model_dump_json()
    assert outcome.evaluation is outcome.dossier is outcome.markdown is None


def test_result_construction_failure_is_sanitized(monkeypatch):
    snapshot, pack = api_inputs()
    real_outcome = boundary.PreEligibilityWorkflowOutcome

    def fail_completed(**values):
        if values["status"] is PreEligibilityWorkflowStatus.COMPLETED:
            raise RuntimeError("C:/customer/result-construction.pdf")
        return real_outcome(**values)

    monkeypatch.setattr(boundary, "PreEligibilityWorkflowOutcome", fail_completed)
    outcome = boundary.execute_pre_eligibility_workflow(snapshot, pack)
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityWorkflowReasonCode.RESULT_CONSTRUCTION_FAILED
    )
    assert "customer" not in outcome.model_dump_json()


def test_one_application_evaluation_and_one_internal_replay(monkeypatch):
    snapshot, pack = api_inputs()
    real_application = boundary.evaluate_pre_eligibility_case
    real_replay = dossier_boundary.evaluate_pre_eligibility_case
    calls = {"application": 0, "replay": 0}

    def application_call(*args):
        calls["application"] += 1
        return real_application(*args)

    def replay_call(*args):
        calls["replay"] += 1
        return real_replay(*args)

    monkeypatch.setattr(boundary, "evaluate_pre_eligibility_case", application_call)
    monkeypatch.setattr(dossier_boundary, "evaluate_pre_eligibility_case", replay_call)
    assert boundary.execute_pre_eligibility_workflow(snapshot, pack).dossier is not None
    assert calls == {"application": 1, "replay": 1}
    source = Path(boundary.__file__).read_text(encoding="utf-8")
    assert "afos_api.rules.engine" not in source
    assert "evaluate_rule" not in source
    assert "aggregate_results" not in source
