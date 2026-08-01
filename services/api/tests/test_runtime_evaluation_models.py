from __future__ import annotations

import json

import pytest
from pydantic import ValidationError
from rule_pack_builders import (
    executable_rule_pack,
    runtime_evaluation_context,
    runtime_fact_set,
)

from afos_api.rule_packs import evaluate_executable_rule_pack
from afos_api.rule_packs.runtime_evaluation_models import (
    BLOCKING_MESSAGES,
    EvaluatedRuleIdentity,
    RuntimeEvaluationBlockingFinding,
    RuntimeEvaluationBlockingReasonCode,
    RuntimeEvaluationOutcome,
    RuntimeEvaluationReport,
    RuntimeEvaluationStatus,
)


def _report() -> RuntimeEvaluationReport:
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    assert outcome.report is not None
    return outcome.report


def test_models_are_frozen_strict_and_extra_forbid() -> None:
    identity = _report().evaluated_rules[0]
    with pytest.raises(ValidationError):
        identity.rule_id = "IT.PIE.TEST.999"
    with pytest.raises(ValidationError):
        EvaluatedRuleIdentity.model_validate(
            {
                "rule_id": "IT.PIE.TEST.001",
                "rule_version": "1.0.0",
                "executable_rule_sha256": "a" * 64,
                "extra": True,
            }
        )


def test_python_contract_requires_tuples() -> None:
    payload = json.loads(_report().model_dump_json())
    with pytest.raises(ValidationError):
        RuntimeEvaluationReport.model_validate(payload)


def test_blank_strings_and_bad_bounds_are_rejected() -> None:
    with pytest.raises(ValidationError):
        RuntimeEvaluationBlockingFinding(
            reason_code=RuntimeEvaluationBlockingReasonCode.REPORT_BUILD_FAILED,
            message=" ",
        )
    payload = json.loads(_report().model_dump_json())
    payload["evaluated_rules"] = []
    payload["rule_results"] = []
    with pytest.raises(ValidationError):
        RuntimeEvaluationReport.model_validate_json(json.dumps(payload))


def test_one_and_one_hundred_rules_are_accepted() -> None:
    assert len(_report().evaluated_rules) == 1
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(100), runtime_fact_set(), runtime_evaluation_context()
    )
    assert outcome.status is RuntimeEvaluationStatus.COMPLETED
    assert outcome.report is not None
    assert len(outcome.report.evaluated_rules) == 100


def test_one_hundred_and_one_rules_are_rejected() -> None:
    with pytest.raises(ValidationError):
        executable_rule_pack(101)


def test_static_finding_message_is_closed() -> None:
    code = RuntimeEvaluationBlockingReasonCode.AGGREGATION_FAILED
    finding = RuntimeEvaluationBlockingFinding(
        reason_code=code, message=BLOCKING_MESSAGES[code]
    )
    assert finding.message == "rule result aggregation did not complete"
    with pytest.raises(ValidationError):
        RuntimeEvaluationBlockingFinding(reason_code=code, message="internal detail")


def test_outcome_rejects_contradictory_combinations() -> None:
    finding = RuntimeEvaluationBlockingFinding(
        reason_code=RuntimeEvaluationBlockingReasonCode.REPORT_BUILD_FAILED,
        message=BLOCKING_MESSAGES[
            RuntimeEvaluationBlockingReasonCode.REPORT_BUILD_FAILED
        ],
    )
    with pytest.raises(ValidationError):
        RuntimeEvaluationOutcome(
            status=RuntimeEvaluationStatus.COMPLETED,
            report=None,
            blocking_findings=(),
        )
    with pytest.raises(ValidationError):
        RuntimeEvaluationOutcome(
            status=RuntimeEvaluationStatus.BLOCKED,
            report=_report(),
            blocking_findings=(finding,),
        )


def test_report_rejects_tampering_and_duplicate_catalog() -> None:
    payload = json.loads(_report().model_dump_json())
    payload["release_id"] = "release-tampered"
    with pytest.raises(ValidationError):
        RuntimeEvaluationReport.model_validate_json(json.dumps(payload))
    payload = json.loads(_report().model_dump_json())
    payload["evaluated_rules"].append(payload["evaluated_rules"][0])
    payload["rule_results"].append(payload["rule_results"][0])
    with pytest.raises(ValidationError):
        RuntimeEvaluationReport.model_validate_json(json.dumps(payload))
