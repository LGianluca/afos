from __future__ import annotations

from datetime import datetime

import pytest
from pre_eligibility_evaluation_builders import evaluation_inputs
from pydantic import ValidationError

from afos_api.rule_packs import evaluate_pre_eligibility_case
from afos_api.rule_packs.pre_eligibility_evaluation_models import (
    FINDING_MESSAGES,
    PreEligibilityEvaluation,
    PreEligibilityEvaluationFinding,
    PreEligibilityEvaluationOutcome,
    PreEligibilityEvaluationReasonCode,
    PreEligibilityEvaluationStatus,
)


def _completed():
    outcome = evaluate_pre_eligibility_case(*evaluation_inputs())
    assert outcome.evaluation is not None
    return outcome


def test_models_are_strict_frozen_extra_forbid_and_round_trip():
    outcome = _completed()
    evaluation = outcome.evaluation
    assert evaluation is not None
    assert PreEligibilityEvaluation.model_validate_json(evaluation.model_dump_json()) == evaluation
    assert PreEligibilityEvaluationOutcome.model_validate_json(outcome.model_dump_json()) == outcome
    with pytest.raises(ValidationError):
        PreEligibilityEvaluation.model_validate({**evaluation.model_dump(), "extra": True})
    with pytest.raises(ValidationError):
        PreEligibilityEvaluation.model_validate(
            {**evaluation.model_dump(), "evaluated_rule_ids": list(evaluation.evaluated_rule_ids)}
        )
    with pytest.raises(ValidationError):
        evaluation.case_id = "changed"  # type: ignore[misc]


def test_state_machine_rejects_contradictions():
    outcome = _completed()
    evaluation = outcome.evaluation
    assert evaluation is not None
    finding = PreEligibilityEvaluationFinding(
        reason_code=PreEligibilityEvaluationReasonCode.RESULT_CONSTRUCTION_FAILED,
        message=FINDING_MESSAGES[PreEligibilityEvaluationReasonCode.RESULT_CONSTRUCTION_FAILED],
    )
    contradictory = (
        (PreEligibilityEvaluationStatus.COMPLETED, None, ()),
        (PreEligibilityEvaluationStatus.COMPLETED, evaluation, (finding,)),
        (PreEligibilityEvaluationStatus.BLOCKED, evaluation, (finding,)),
        (PreEligibilityEvaluationStatus.BLOCKED, None, ()),
    )
    for status, artifact, findings in contradictory:
        with pytest.raises(ValidationError):
            PreEligibilityEvaluationOutcome(
                status=status,
                evaluation=artifact,
                blocking_findings=findings,
            )


def test_recalculated_hash_cannot_hide_runtime_binding_mismatch():
    evaluation = _completed().evaluation
    assert evaluation is not None
    from afos_api.rule_packs.pre_eligibility_evaluation_hashes import (
        pre_eligibility_evaluation_record_sha256,
    )

    values = {
        name: getattr(evaluation, name)
        for name in PreEligibilityEvaluation.model_fields
        if name != "pre_eligibility_evaluation_sha256"
    }
    values["release_sha256"] = "0" * 64
    digest = pre_eligibility_evaluation_record_sha256(**values)
    with pytest.raises(ValidationError):
        PreEligibilityEvaluation(**values, pre_eligibility_evaluation_sha256=digest)


@pytest.mark.parametrize(
    ("field", "value"),
    [("measure_id", "IT.PIE.OTHER"), ("measure_version", "other-version")],
)
def test_recalculated_hash_cannot_hide_measure_runtime_mismatch(field, value):
    evaluation = _completed().evaluation
    assert evaluation is not None
    from afos_api.rule_packs.pre_eligibility_evaluation_hashes import (
        pre_eligibility_evaluation_record_sha256,
    )

    values = {
        name: getattr(evaluation, name)
        for name in PreEligibilityEvaluation.model_fields
        if name != "pre_eligibility_evaluation_sha256"
    }
    values[field] = value
    digest = pre_eligibility_evaluation_record_sha256(**values)
    with pytest.raises(ValidationError):
        PreEligibilityEvaluation(**values, pre_eligibility_evaluation_sha256=digest)


@pytest.mark.parametrize("value", ["", "\t", "x" * 101, 1])
def test_evaluation_measure_version_is_strict_non_blank_and_bounded(value):
    evaluation = _completed().evaluation
    assert evaluation is not None
    payload = evaluation.model_dump(mode="json")
    payload["measure_version"] = value
    with pytest.raises(ValidationError):
        PreEligibilityEvaluation.model_validate(payload)


def test_finding_messages_are_closed_and_ordered():
    with pytest.raises(ValidationError):
        PreEligibilityEvaluationFinding(
            reason_code=PreEligibilityEvaluationReasonCode.INPUT_REVALIDATION_FAILED,
            message="user-controlled",
        )
    first = PreEligibilityEvaluationFinding(
        reason_code=PreEligibilityEvaluationReasonCode.RUNTIME_EVALUATION_MISMATCH,
        message=FINDING_MESSAGES[PreEligibilityEvaluationReasonCode.RUNTIME_EVALUATION_MISMATCH],
    )
    second = PreEligibilityEvaluationFinding(
        reason_code=PreEligibilityEvaluationReasonCode.INPUT_REVALIDATION_FAILED,
        message=FINDING_MESSAGES[PreEligibilityEvaluationReasonCode.INPUT_REVALIDATION_FAILED],
    )
    with pytest.raises(ValidationError):
        PreEligibilityEvaluationOutcome(
            status=PreEligibilityEvaluationStatus.BLOCKED,
            evaluation=None,
            blocking_findings=(first, second),
        )


def test_prepared_at_accepts_only_semantically_valid_canonical_utc():
    evaluation = _completed().evaluation
    assert evaluation is not None
    assert evaluation.prepared_at == "2026-07-31T10:00:00Z"


@pytest.mark.parametrize(
    "invalid",
    [
        "2026-13-31T10:00:00Z",
        "2026-02-30T10:00:00Z",
        "2026-07-31T24:00:00Z",
        "2026-07-31T10:00:00+00:00",
        "2026-07-31T10:00:00+02:00",
        "2026-07-31T10:00:00.1Z",
        "2026-07-31 10:00:00Z",
        " 2026-07-31T10:00:00Z",
        "2026-07-31T10:00:00Z ",
        datetime(2026, 7, 31, 10, 0, 0),
    ],
)
def test_prepared_at_rejects_invalid_timestamp_even_with_recalculated_hash(invalid):
    evaluation = _completed().evaluation
    assert evaluation is not None
    from afos_api.rule_packs.pre_eligibility_evaluation_hashes import (
        pre_eligibility_evaluation_record_sha256,
    )

    values = {
        name: getattr(evaluation, name)
        for name in PreEligibilityEvaluation.model_fields
        if name != "pre_eligibility_evaluation_sha256"
    }
    values["prepared_at"] = invalid
    with pytest.raises((TypeError, ValidationError)):
        digest = pre_eligibility_evaluation_record_sha256(**values)
        PreEligibilityEvaluation(**values, pre_eligibility_evaluation_sha256=digest)
