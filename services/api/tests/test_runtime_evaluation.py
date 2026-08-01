from __future__ import annotations

import inspect
import json
from datetime import date
from typing import ClassVar

import pytest
from rule_pack_builders import (
    executable_rule_pack,
    runtime_evaluation_context,
    runtime_fact_set,
    valid_evidence,
)

import afos_api.rule_packs.runtime_evaluation as runtime
from afos_api.rule_packs import evaluate_executable_rule_pack
from afos_api.rule_packs.runtime_evaluation_models import (
    MAX_RUNTIME_EVIDENCE_IDS,
    MAX_RUNTIME_FACTS,
    MAX_RUNTIME_OBSERVATIONS,
    RuntimeEvaluationBlockingReasonCode,
    RuntimeEvaluationStatus,
)
from afos_api.rules import engine
from afos_api.rules.models import AggregateResult, EvaluationContext, FactSet, RuleResult


def _assert_blocked(outcome, code, marker: str | None = None) -> None:
    assert outcome.status is RuntimeEvaluationStatus.BLOCKED
    assert outcome.report is None
    assert len(outcome.blocking_findings) == 1
    assert outcome.blocking_findings[0].reason_code is code
    if marker is not None:
        assert marker not in outcome.model_dump_json()


def test_valid_single_and_multiple_rule_packs_complete() -> None:
    for count in (1, 3):
        outcome = evaluate_executable_rule_pack(
            executable_rule_pack(count), runtime_fact_set(), runtime_evaluation_context()
        )
        assert outcome.status is RuntimeEvaluationStatus.COMPLETED
        assert outcome.report is not None
        assert len(outcome.report.rule_results) == count
        assert outcome.report.aggregate_result.aggregate_state == "ELIGIBLE"


def test_not_eligible_unknown_conflict_and_not_applicable_aggregates() -> None:
    failed = evaluate_executable_rule_pack(
        executable_rule_pack(),
        runtime_fact_set(value="IT-25"),
        runtime_evaluation_context(),
    )
    assert failed.report is not None
    assert failed.report.aggregate_result.aggregate_state == "NOT_ELIGIBLE"

    unknown = evaluate_executable_rule_pack(
        executable_rule_pack(),
        FactSet(facts=()),
        runtime_evaluation_context(),
    )
    assert unknown.report is not None
    assert unknown.report.aggregate_result.aggregate_state == "NOT_DETERMINABLE"

    conflict_payload = json.loads(runtime_fact_set().model_dump_json())
    other = conflict_payload["facts"][0]["observations"][0].copy()
    other["value"] = {"type": "string", "value": "IT-25"}
    other["evidence"] = valid_evidence("ev-runtime-002")
    conflict_payload["facts"][0]["observations"].append(other)
    conflict = evaluate_executable_rule_pack(
        executable_rule_pack(),
        FactSet.model_validate_json(json.dumps(conflict_payload)),
        runtime_evaluation_context(),
    )
    assert conflict.report is not None
    assert conflict.report.aggregate_result.aggregate_state == "NOT_DETERMINABLE"
    assert conflict.report.aggregate_result.counts.conflict == 1

    early_context = EvaluationContext(
        evaluation_id="runtime-evaluation-001", as_of=date(2025, 12, 31)
    )
    not_applicable = evaluate_executable_rule_pack(
        executable_rule_pack(3), runtime_fact_set(), early_context
    )
    assert not_applicable.report is not None
    assert not_applicable.report.aggregate_result.aggregate_reason_code == (
        "NO_APPLICABLE_REQUIREMENTS"
    )


def test_evidence_snapshot_is_global_sorted_and_collision_blocks() -> None:
    payload = json.loads(runtime_fact_set(evidence_id="ev-z").model_dump_json())
    payload["facts"].append(
        {
            "path": "company.name",
            "observations": [
                {
                    "value": {"type": "string", "value": "AFOS"},
                    "evidence": valid_evidence("ev-a"),
                    "observed_at": "2026-07-30T10:00:00Z",
                    "effective_date": None,
                    "observation_version": "runtime-v1",
                }
            ],
        }
    )
    facts = FactSet.model_validate_json(json.dumps(payload))
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), facts, runtime_evaluation_context()
    )
    assert outcome.report is not None
    assert outcome.report.available_evidence_ids == ("ev-a", "ev-z")
    payload["facts"][1]["observations"][0]["evidence"] = valid_evidence("ev-z")
    collision = evaluate_executable_rule_pack(
        executable_rule_pack(),
        FactSet.model_validate_json(json.dumps(payload)),
        runtime_evaluation_context(),
    )
    _assert_blocked(
        collision, RuntimeEvaluationBlockingReasonCode.EVIDENCE_ID_COLLISION
    )


@pytest.mark.parametrize(
    ("position", "code"),
    [
        (0, RuntimeEvaluationBlockingReasonCode.INPUT_EXECUTABLE_RULE_PACK_INCOHERENT),
        (1, RuntimeEvaluationBlockingReasonCode.INPUT_FACT_SET_INCOHERENT),
        (2, RuntimeEvaluationBlockingReasonCode.INPUT_EVALUATION_CONTEXT_INCOHERENT),
    ],
)
def test_foreign_objects_for_each_input_block(position: int, code) -> None:
    inputs = [executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()]
    inputs[position] = object()
    outcome = evaluate_executable_rule_pack(*inputs)
    _assert_blocked(outcome, code)


@pytest.mark.parametrize("position", [0, 1, 2])
def test_hostile_serialization_is_accessed_and_sanitized(position: int) -> None:
    marker = f"SENSITIVE-SERIALIZATION-{position}"

    class Hostile:
        calls = 0

        def model_dump_json(self):
            self.calls += 1
            raise RuntimeError(marker)

    hostile = Hostile()
    inputs = [executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()]
    inputs[position] = hostile
    outcome = evaluate_executable_rule_pack(*inputs)
    assert hostile.calls == 1
    _assert_blocked(outcome, outcome.blocking_findings[0].reason_code, marker)


def test_hostile_property_and_subclass_are_accessed_then_blocked() -> None:
    property_marker = "SENSITIVE-HOSTILE-PROPERTY"

    class HostileProperty:
        accesses = 0

        @property
        def model_dump_json(self):
            self.accesses += 1
            raise RuntimeError(property_marker)

    hostile = HostileProperty()
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), hostile, runtime_evaluation_context()
    )
    assert hostile.accesses == 1
    _assert_blocked(
        outcome,
        RuntimeEvaluationBlockingReasonCode.INPUT_FACT_SET_INCOHERENT,
        property_marker,
    )

    class FactSetSubclass(FactSet):
        calls: ClassVar[int] = 0

        def model_dump_json(self, *args, **kwargs):
            type(self).calls += 1
            return super().model_dump_json(*args, **kwargs)

    subclass = FactSetSubclass(facts=runtime_fact_set().facts)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), subclass, runtime_evaluation_context()
    )
    assert FactSetSubclass.calls == 1
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.INPUT_FACT_SET_INCOHERENT
    )


def test_rule_engine_orchestration_once_and_validation_replays_counted(monkeypatch) -> None:
    rule_calls: list[str] = []
    orchestration_calls = 0
    validation_replay_calls = 0
    orchestration_impl = runtime.aggregate_results
    replay_impl = engine.aggregate_results

    def counted_rule(rule, facts, context):
        rule_calls.append(rule.id)
        return engine.evaluate_rule(rule, facts, context)

    def counted_orchestration(results, context):
        nonlocal orchestration_calls
        orchestration_calls += 1
        return orchestration_impl(results, context)

    def counted_validation_replay(results, context):
        nonlocal validation_replay_calls
        validation_replay_calls += 1
        return replay_impl(results, context)

    monkeypatch.setattr(runtime, "evaluate_rule", counted_rule)
    monkeypatch.setattr(runtime, "aggregate_results", counted_orchestration)
    monkeypatch.setattr(engine, "aggregate_results", counted_validation_replay)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(3), runtime_fact_set(), runtime_evaluation_context()
    )
    assert outcome.status is RuntimeEvaluationStatus.COMPLETED
    assert rule_calls == ["IT.PIE.TEST.001", "IT.PIE.TEST.002", "IT.PIE.TEST.003"]
    assert orchestration_calls == 1
    assert validation_replay_calls == 4


def _two_fact_set(
    *,
    region_count: int = 1,
    region_conflict: bool = False,
    name_count: int = 1,
    name_conflict: bool = False,
) -> FactSet:
    payload = json.loads(runtime_fact_set(evidence_id="ev-region-1").model_dump_json())
    if region_conflict and region_count < 2:
        region_count = 2
    for index in range(2, region_count + 1):
        additional = payload["facts"][0]["observations"][0].copy()
        additional["evidence"] = valid_evidence(f"ev-region-{index}")
        additional["observation_version"] = f"runtime-v{index}"
        if region_conflict and index == region_count:
            additional["value"] = {"type": "string", "value": "IT-25"}
        payload["facts"][0]["observations"].append(additional)
    name_observations = []
    for index in range(1, name_count + 1):
        name_value = "OTHER" if name_conflict and index == name_count else "AFOS"
        name_observations.append(
            {
                "value": {"type": "string", "value": name_value},
                "evidence": valid_evidence(f"ev-name-{index}"),
                "observed_at": "2026-07-30T10:00:00Z",
                "effective_date": None,
                "observation_version": f"runtime-v{index}",
            }
        )
    payload["facts"].append(
        {"path": "company.name", "observations": name_observations}
    )
    return FactSet.model_validate_json(json.dumps(payload))


def test_correct_requirement_and_applicability_evidence_distribution_completes() -> None:
    pack = executable_rule_pack(
        applicability={
            "mode": "predicate",
            "fact_path": "company.name",
            "operator": "equals",
            "expected": {"type": "string", "value": "AFOS"},
        }
    )
    outcome = evaluate_executable_rule_pack(
        pack, _two_fact_set(), runtime_evaluation_context()
    )
    assert outcome.status is RuntimeEvaluationStatus.COMPLETED
    assert outcome.report is not None
    result = outcome.report.rule_results[0]
    assert result.applicability_evidence_ids == ("ev-name-1",)
    assert result.used_evidence_ids == ("ev-name-1", "ev-region-1")


def test_complete_requirement_evidence_omission_after_applicability_blocks(
    monkeypatch,
) -> None:
    pack = executable_rule_pack(
        applicability={
            "mode": "predicate",
            "fact_path": "company.name",
            "operator": "equals",
            "expected": {"type": "string", "value": "AFOS"},
        }
    )

    def omit_requirement(rule, facts, context):
        payload = json.loads(engine.evaluate_rule(rule, facts, context).model_dump_json())
        payload["used_evidence_ids"] = list(payload["applicability_evidence_ids"])
        return RuleResult.model_validate_json(json.dumps(payload))

    monkeypatch.setattr(runtime, "evaluate_rule", omit_requirement)
    outcome = evaluate_executable_rule_pack(
        pack, _two_fact_set(), runtime_evaluation_context()
    )
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH
    )


def test_partial_requirement_evidence_omission_blocks(monkeypatch) -> None:
    pack = executable_rule_pack(
        applicability={
            "mode": "predicate",
            "fact_path": "company.name",
            "operator": "equals",
            "expected": {"type": "string", "value": "AFOS"},
        }
    )

    def omit_one_requirement(rule, facts, context):
        payload = json.loads(engine.evaluate_rule(rule, facts, context).model_dump_json())
        payload["used_evidence_ids"] = ["ev-name-1", "ev-region-1"]
        return RuleResult.model_validate_json(json.dumps(payload))

    monkeypatch.setattr(runtime, "evaluate_rule", omit_one_requirement)
    outcome = evaluate_executable_rule_pack(
        pack, _two_fact_set(region_count=2), runtime_evaluation_context()
    )
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH
    )


def test_complete_applicability_evidence_omission_blocks(monkeypatch) -> None:
    pack = executable_rule_pack(
        applicability={
            "mode": "predicate",
            "fact_path": "company.name",
            "operator": "equals",
            "expected": {"type": "string", "value": "AFOS"},
        }
    )

    def omit_applicability(rule, facts, context):
        payload = json.loads(engine.evaluate_rule(rule, facts, context).model_dump_json())
        payload["applicability_evidence_ids"] = []
        payload["used_evidence_ids"] = ["ev-region-1"]
        return RuleResult.model_validate_json(json.dumps(payload))

    monkeypatch.setattr(runtime, "evaluate_rule", omit_applicability)
    outcome = evaluate_executable_rule_pack(
        pack, _two_fact_set(), runtime_evaluation_context()
    )
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH
    )


def test_partial_applicability_evidence_omission_blocks(monkeypatch) -> None:
    pack = executable_rule_pack(
        applicability={
            "mode": "predicate",
            "fact_path": "company.name",
            "operator": "equals",
            "expected": {"type": "string", "value": "AFOS"},
        }
    )

    def omit_one_applicability(rule, facts, context):
        payload = json.loads(engine.evaluate_rule(rule, facts, context).model_dump_json())
        payload["applicability_evidence_ids"] = ["ev-name-1"]
        payload["used_evidence_ids"] = ["ev-name-1", "ev-region-1"]
        return RuleResult.model_validate_json(json.dumps(payload))

    monkeypatch.setattr(runtime, "evaluate_rule", omit_one_applicability)
    outcome = evaluate_executable_rule_pack(
        pack, _two_fact_set(name_count=2), runtime_evaluation_context()
    )
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH
    )


def test_conflicting_evidence_omission_blocks(monkeypatch) -> None:
    def omit_one_conflict(rule, facts, context):
        payload = json.loads(engine.evaluate_rule(rule, facts, context).model_dump_json())
        payload["conflicting_evidence_ids"] = ["ev-region-1", "ev-region-2"]
        payload["used_evidence_ids"] = ["ev-region-1", "ev-region-2"]
        return RuleResult.model_validate_json(json.dumps(payload))

    monkeypatch.setattr(runtime, "evaluate_rule", omit_one_conflict)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(),
        _two_fact_set(region_count=3, region_conflict=True),
        runtime_evaluation_context(),
    )
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH
    )


def test_evidence_on_correct_path_but_unused_by_temporal_stage_blocks(
    monkeypatch,
) -> None:
    context = EvaluationContext(
        evaluation_id="runtime-evaluation-001", as_of=date(2025, 12, 31)
    )

    def add_temporally_unused(rule, facts, evaluation_context):
        payload = json.loads(
            engine.evaluate_rule(rule, facts, evaluation_context).model_dump_json()
        )
        payload["used_evidence_ids"] = ["ev-runtime-001"]
        return RuleResult.model_validate_json(json.dumps(payload))

    monkeypatch.setattr(runtime, "evaluate_rule", add_temporally_unused)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), context
    )
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH
    )


def test_missing_fact_requires_exactly_empty_evidence_sets() -> None:
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), FactSet(facts=()), runtime_evaluation_context()
    )
    assert outcome.status is RuntimeEvaluationStatus.COMPLETED
    assert outcome.report is not None
    result = outcome.report.rule_results[0]
    assert result.applicability_evidence_ids == ()
    assert result.used_evidence_ids == ()
    assert result.conflicting_evidence_ids == ()


def test_same_applicability_and_requirement_fact_path_deduplicates_evidence() -> None:
    pack = executable_rule_pack(
        applicability={
            "mode": "predicate",
            "fact_path": "operating_unit.region_code",
            "operator": "equals",
            "expected": {"type": "string", "value": "IT-21"},
        }
    )
    outcome = evaluate_executable_rule_pack(
        pack,
        _two_fact_set(region_count=2),
        runtime_evaluation_context(),
    )
    assert outcome.status is RuntimeEvaluationStatus.COMPLETED
    assert outcome.report is not None
    result = outcome.report.rule_results[0]
    expected = ("ev-region-1", "ev-region-2")
    assert result.applicability_evidence_ids == expected
    assert result.used_evidence_ids == expected
    assert result.conflicting_evidence_ids == ()


def test_predicate_applicability_conflict_uses_complete_evidence_set() -> None:
    pack = executable_rule_pack(
        applicability={
            "mode": "predicate",
            "fact_path": "company.name",
            "operator": "equals",
            "expected": {"type": "string", "value": "AFOS"},
        }
    )
    outcome = evaluate_executable_rule_pack(
        pack,
        _two_fact_set(name_count=2, name_conflict=True),
        runtime_evaluation_context(),
    )
    assert outcome.status is RuntimeEvaluationStatus.COMPLETED
    assert outcome.report is not None
    result = outcome.report.rule_results[0]
    expected = ("ev-name-1", "ev-name-2")
    assert result.evaluation_stage == "APPLICABILITY"
    assert result.applicability_evidence_ids == expected
    assert result.used_evidence_ids == expected
    assert result.conflicting_evidence_ids == expected


def test_missing_predicate_applicability_fact_uses_empty_evidence_sets() -> None:
    pack = executable_rule_pack(
        applicability={
            "mode": "predicate",
            "fact_path": "company.name",
            "operator": "equals",
            "expected": {"type": "string", "value": "AFOS"},
        }
    )
    outcome = evaluate_executable_rule_pack(
        pack, runtime_fact_set(), runtime_evaluation_context()
    )
    assert outcome.status is RuntimeEvaluationStatus.COMPLETED
    assert outcome.report is not None
    result = outcome.report.rule_results[0]
    assert result.evaluation_stage == "APPLICABILITY"
    assert result.applicability_evidence_ids == ()
    assert result.used_evidence_ids == ()
    assert result.conflicting_evidence_ids == ()


def test_requirement_evidence_from_another_fact_path_blocks(monkeypatch) -> None:
    def wrong_requirement(rule, facts, context):
        payload = json.loads(engine.evaluate_rule(rule, facts, context).model_dump_json())
        payload["used_evidence_ids"] = ["ev-name-1"]
        return RuleResult.model_validate_json(json.dumps(payload))

    monkeypatch.setattr(runtime, "evaluate_rule", wrong_requirement)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), _two_fact_set(), runtime_evaluation_context()
    )
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH
    )


def test_applicability_evidence_from_another_fact_path_blocks(monkeypatch) -> None:
    pack = executable_rule_pack(
        applicability={
            "mode": "predicate",
            "fact_path": "company.name",
            "operator": "equals",
            "expected": {"type": "string", "value": "AFOS"},
        }
    )

    def wrong_applicability(rule, facts, context):
        payload = json.loads(engine.evaluate_rule(rule, facts, context).model_dump_json())
        payload["applicability_evidence_ids"] = ["ev-region-1"]
        payload["used_evidence_ids"] = ["ev-region-1"]
        return RuleResult.model_validate_json(json.dumps(payload))

    monkeypatch.setattr(runtime, "evaluate_rule", wrong_applicability)
    outcome = evaluate_executable_rule_pack(
        pack, _two_fact_set(), runtime_evaluation_context()
    )
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH
    )


def test_conflicting_evidence_from_another_fact_path_blocks(monkeypatch) -> None:
    def wrong_conflict(rule, facts, context):
        payload = json.loads(engine.evaluate_rule(rule, facts, context).model_dump_json())
        payload["used_evidence_ids"] = ["ev-name-1", "ev-name-2"]
        payload["conflicting_evidence_ids"] = ["ev-name-1", "ev-name-2"]
        return RuleResult.model_validate_json(json.dumps(payload))

    monkeypatch.setattr(runtime, "evaluate_rule", wrong_conflict)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(),
        _two_fact_set(region_conflict=True, name_count=2),
        runtime_evaluation_context(),
    )
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH
    )


def test_intermediate_rule_failure_stops_and_exposes_no_partial_report(monkeypatch) -> None:
    marker = "SENSITIVE-INTERMEDIATE-RULE"
    calls = 0

    def fails_second(rule, facts, context):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError(marker)
        return engine.evaluate_rule(rule, facts, context)

    monkeypatch.setattr(runtime, "evaluate_rule", fails_second)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(3), runtime_fact_set(), runtime_evaluation_context()
    )
    assert calls == 2
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.RULE_EVALUATION_FAILED, marker
    )


def test_first_rule_failure_stops_before_any_later_rule(monkeypatch) -> None:
    marker = "SENSITIVE-FIRST-RULE"
    calls = 0

    def fail_first(*args):
        nonlocal calls
        calls += 1
        raise RuntimeError(marker)

    monkeypatch.setattr(runtime, "evaluate_rule", fail_first)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(3), runtime_fact_set(), runtime_evaluation_context()
    )
    assert calls == 1
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.RULE_EVALUATION_FAILED, marker
    )


@pytest.mark.parametrize(
    ("field", "replacement"),
    [
        ("rule_id", "IT.PIE.TEST.999"),
        ("rule_version", "9.9.9"),
        ("evaluation_id", "other-evaluation"),
        ("as_of", "2026-07-30"),
    ],
)
def test_cross_binding_rule_results_block(monkeypatch, field, replacement) -> None:
    def mismatched(rule, facts, context):
        result = engine.evaluate_rule(rule, facts, context)
        payload = json.loads(result.model_dump_json())
        payload[field] = replacement
        return RuleResult.model_validate_json(json.dumps(payload))

    monkeypatch.setattr(runtime, "evaluate_rule", mismatched)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH
    )


@pytest.mark.parametrize(
    "state",
    ["PASS", "FAIL", "UNKNOWN", "NOT_APPLICABLE", "CONFLICT"],
)
def test_message_must_match_rule_state(monkeypatch, state: str) -> None:
    pack = executable_rule_pack()
    facts = runtime_fact_set()
    context = runtime_evaluation_context()
    if state == "FAIL":
        facts = runtime_fact_set(value="IT-25")
    elif state == "UNKNOWN":
        facts = FactSet(facts=())
    elif state == "NOT_APPLICABLE":
        context = EvaluationContext(
            evaluation_id="runtime-evaluation-001", as_of=date(2025, 12, 31)
        )
    elif state == "CONFLICT":
        facts = _two_fact_set(region_conflict=True)

    def fabricated_message(rule, fact_set, evaluation_context):
        result = engine.evaluate_rule(rule, fact_set, evaluation_context)
        assert result.state == state
        payload = json.loads(result.model_dump_json())
        payload["message"] = "fabricated but structurally valid result"
        return RuleResult.model_validate_json(json.dumps(payload))

    monkeypatch.setattr(runtime, "evaluate_rule", fabricated_message)
    outcome = evaluate_executable_rule_pack(pack, facts, context)
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH
    )


def test_foreign_evidence_from_rule_result_blocks(monkeypatch) -> None:
    def foreign_evidence(rule, facts, context):
        payload = json.loads(engine.evaluate_rule(rule, facts, context).model_dump_json())
        payload["used_evidence_ids"] = ["ev-foreign"]
        return RuleResult.model_validate_json(json.dumps(payload))

    monkeypatch.setattr(runtime, "evaluate_rule", foreign_evidence)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH
    )


def test_rule_result_serialization_failure_is_sanitized(monkeypatch) -> None:
    marker = "SENSITIVE-RULE-RESULT-SERIALIZATION"

    class HostileResult:
        calls = 0

        def model_dump_json(self):
            self.calls += 1
            raise RuntimeError(marker)

    hostile = HostileResult()
    monkeypatch.setattr(runtime, "evaluate_rule", lambda *args: hostile)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    assert hostile.calls == 1
    _assert_blocked(
        outcome,
        RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH,
        marker,
    )


def test_aggregation_exception_and_mismatch_are_fail_closed(monkeypatch) -> None:
    marker = "SENSITIVE-AGGREGATION"

    def explode(*args):
        raise RuntimeError(marker)

    monkeypatch.setattr(runtime, "aggregate_results", explode)
    failed = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    _assert_blocked(
        failed, RuntimeEvaluationBlockingReasonCode.AGGREGATION_FAILED, marker
    )

    def wrong_context(results, context):
        original = engine.aggregate_results(results, context)
        payload = json.loads(original.model_dump_json())
        payload["evaluation_id"] = "other-evaluation"
        return AggregateResult.model_validate_json(json.dumps(payload))

    monkeypatch.setattr(runtime, "aggregate_results", wrong_context)
    mismatched = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    _assert_blocked(
        mismatched, RuntimeEvaluationBlockingReasonCode.AGGREGATE_RESULT_MISMATCH
    )


@pytest.mark.parametrize("kind", ["incomplete", "manipulated"])
def test_semantically_wrong_aggregate_is_rejected(monkeypatch, kind: str) -> None:
    def wrong_aggregate(results, context):
        original = engine.aggregate_results(results, context)
        payload = json.loads(original.model_dump_json())
        if kind == "incomplete":
            payload.update(
                aggregate_state="NOT_DETERMINABLE",
                aggregate_reason_code="NO_RULE_RESULTS",
                total_rules=0,
                counts={
                    "passed": 0,
                    "failed": 0,
                    "unknown": 0,
                    "not_applicable": 0,
                    "conflict": 0,
                },
                evaluated_rule_ids=[],
                blocking_rule_ids=[],
                unknown_rule_ids=[],
                conflicting_rule_ids=[],
                applicable_rule_ids=[],
            )
        else:
            payload.update(
                aggregate_state="NOT_ELIGIBLE",
                aggregate_reason_code="HARD_FAIL_PRESENT",
                counts={
                    "passed": 0,
                    "failed": 1,
                    "unknown": 0,
                    "not_applicable": 0,
                    "conflict": 0,
                },
                blocking_rule_ids=["IT.PIE.TEST.001"],
                applicable_rule_ids=["IT.PIE.TEST.001"],
            )
        return AggregateResult.model_validate_json(json.dumps(payload))

    monkeypatch.setattr(runtime, "aggregate_results", wrong_aggregate)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.AGGREGATE_RESULT_MISMATCH
    )


def test_aggregate_serialization_failure_is_sanitized(monkeypatch) -> None:
    marker = "SENSITIVE-AGGREGATE-SERIALIZATION"

    class HostileAggregate:
        calls = 0

        def model_dump_json(self):
            self.calls += 1
            raise RuntimeError(marker)

    hostile = HostileAggregate()
    monkeypatch.setattr(runtime, "aggregate_results", lambda *args: hostile)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    assert hostile.calls == 1
    _assert_blocked(
        outcome,
        RuntimeEvaluationBlockingReasonCode.AGGREGATE_RESULT_MISMATCH,
        marker,
    )


def test_report_hash_failure_is_sanitized(monkeypatch) -> None:
    marker = "SENSITIVE-REPORT-HASH"

    def explode(**values):
        raise RuntimeError(marker)

    monkeypatch.setattr(runtime, "runtime_evaluation_report_record_sha256", explode)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.REPORT_BUILD_FAILED, marker
    )


def test_fact_hash_and_report_construction_fail_closed(monkeypatch) -> None:
    fact_marker = "SENSITIVE-FACT-HASH"

    def fail_fact_hash(*args):
        raise RuntimeError(fact_marker)

    monkeypatch.setattr(runtime, "fact_set_sha256", fail_fact_hash)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    _assert_blocked(
        outcome,
        RuntimeEvaluationBlockingReasonCode.INPUT_FACT_SET_INCOHERENT,
        fact_marker,
    )

    monkeypatch.undo()
    report_marker = "SENSITIVE-REPORT-CONSTRUCTION"

    def fail_report(*args, **kwargs):
        raise RuntimeError(report_marker)

    monkeypatch.setattr(runtime, "RuntimeEvaluationReport", fail_report)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    _assert_blocked(
        outcome,
        RuntimeEvaluationBlockingReasonCode.REPORT_BUILD_FAILED,
        report_marker,
    )


def test_inputs_are_not_mutated() -> None:
    pack = executable_rule_pack(3)
    facts = runtime_fact_set()
    context = runtime_evaluation_context()
    before = tuple(item.model_dump_json() for item in (pack, facts, context))
    outcome = evaluate_executable_rule_pack(pack, facts, context)
    assert outcome.status is RuntimeEvaluationStatus.COMPLETED
    assert tuple(item.model_dump_json() for item in (pack, facts, context)) == before


def _empty_facts(count: int) -> FactSet:
    payload = {
        "facts": [
            {"path": f"runtime_fact_{index:04}", "observations": []}
            for index in range(count)
        ]
    }
    return FactSet.model_validate_json(json.dumps(payload))


def _facts_with_observations(count: int) -> FactSet:
    base = json.loads(runtime_fact_set().model_dump_json())
    template = base["facts"][0]["observations"][0]
    observations = []
    for index in range(count):
        observation = dict(template)
        observation["evidence"] = valid_evidence(f"ev-limit-{index:05}")
        observation["observation_version"] = f"runtime-limit-{index:05}"
        observations.append(observation)
    base["facts"][0]["observations"] = observations
    return FactSet.model_validate_json(json.dumps(base))


def test_runtime_limit_constants_are_explicit() -> None:
    assert MAX_RUNTIME_FACTS == 1000
    assert MAX_RUNTIME_OBSERVATIONS == 10000
    assert MAX_RUNTIME_EVIDENCE_IDS == 10000


@pytest.mark.parametrize("facts", [_empty_facts(MAX_RUNTIME_FACTS)])
def test_exact_fact_limit_is_allowed(monkeypatch, facts: FactSet) -> None:
    calls = {"hash": 0, "rule": 0, "aggregate": 0}
    hash_impl = runtime.fact_set_sha256
    rule_impl = runtime.evaluate_rule
    aggregate_impl = runtime.aggregate_results

    def count_hash(value):
        calls["hash"] += 1
        return hash_impl(value)

    def count_rule(*args):
        calls["rule"] += 1
        return rule_impl(*args)

    def count_aggregate(*args):
        calls["aggregate"] += 1
        return aggregate_impl(*args)

    monkeypatch.setattr(runtime, "fact_set_sha256", count_hash)
    monkeypatch.setattr(runtime, "evaluate_rule", count_rule)
    monkeypatch.setattr(runtime, "aggregate_results", count_aggregate)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), facts, runtime_evaluation_context()
    )
    assert outcome.status is RuntimeEvaluationStatus.COMPLETED
    assert calls == {"hash": 1, "rule": 1, "aggregate": 1}


@pytest.mark.parametrize(
    "facts",
    [
        _empty_facts(MAX_RUNTIME_FACTS + 1),
        _facts_with_observations(MAX_RUNTIME_OBSERVATIONS + 1),
    ],
    ids=["facts", "observations-and-evidence"],
)
def test_limit_plus_one_blocks_before_hash_or_rule_engine(
    monkeypatch, facts: FactSet
) -> None:
    calls = {"hash": 0, "rule": 0, "aggregate": 0}

    def count_hash(*args):
        calls["hash"] += 1
        raise AssertionError("hash must not run")

    def count_rule(*args):
        calls["rule"] += 1
        raise AssertionError("rule engine must not run")

    def count_aggregate(*args):
        calls["aggregate"] += 1
        raise AssertionError("aggregation must not run")

    monkeypatch.setattr(runtime, "fact_set_sha256", count_hash)
    monkeypatch.setattr(runtime, "evaluate_rule", count_rule)
    monkeypatch.setattr(runtime, "aggregate_results", count_aggregate)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), facts, runtime_evaluation_context()
    )
    _assert_blocked(
        outcome, RuntimeEvaluationBlockingReasonCode.INPUT_FACT_SET_LIMIT_EXCEEDED
    )
    assert calls == {"hash": 0, "rule": 0, "aggregate": 0}


@pytest.mark.parametrize(
    "facts", [_facts_with_observations(MAX_RUNTIME_OBSERVATIONS)]
)
def test_exact_observation_and_evidence_limit_is_allowed(facts: FactSet) -> None:
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), facts, runtime_evaluation_context()
    )
    assert outcome.status is RuntimeEvaluationStatus.COMPLETED
    assert outcome.report is not None
    assert len(outcome.report.available_evidence_ids) == MAX_RUNTIME_EVIDENCE_IDS


def test_outer_hash_recalculation_cannot_hide_incoherent_entry() -> None:
    from afos_api.rule_packs.release_hashes import (
        executable_rule_catalog_sha256,
        executable_rule_pack_sha256,
        executable_rule_sha256,
    )

    pack = executable_rule_pack()
    entry = pack.entries[0]
    object.__setattr__(entry.rule, "id", "IT.PIE.TEST.999")
    object.__setattr__(entry, "executable_rule_sha256", executable_rule_sha256(entry))
    object.__setattr__(
        pack, "executable_catalog_sha256", executable_rule_catalog_sha256(pack.entries)
    )
    object.__setattr__(
        pack, "executable_rule_pack_sha256", executable_rule_pack_sha256(pack)
    )
    outcome = evaluate_executable_rule_pack(
        pack, runtime_fact_set(), runtime_evaluation_context()
    )
    _assert_blocked(
        outcome,
        RuntimeEvaluationBlockingReasonCode.INPUT_EXECUTABLE_RULE_PACK_INCOHERENT,
    )


def test_runtime_module_has_no_io_or_upstream_orchestration_dependencies() -> None:
    source = inspect.getsource(runtime)
    for forbidden in (
        "run_candidate_tests",
        "evaluate_publication_policy",
        "evaluate_approval_record",
        "build_publication_release",
        "open(",
        "requests",
        "socket",
        "database",
    ):
        assert forbidden not in source


def test_runtime_does_not_replay_upstream_workflows(monkeypatch) -> None:
    import afos_api.rule_packs.approval as approval
    import afos_api.rule_packs.publication_policy as policy
    import afos_api.rule_packs.release as release
    import afos_api.rule_packs.runner as runner

    marker = "UPSTREAM-WORKFLOW-MUST-NOT-RUN"

    def forbidden(*args, **kwargs):
        raise AssertionError(marker)

    monkeypatch.setattr(runner, "run_candidate_tests", forbidden)
    monkeypatch.setattr(policy, "evaluate_publication_policy", forbidden)
    monkeypatch.setattr(approval, "evaluate_approval_record", forbidden)
    monkeypatch.setattr(release, "build_publication_release", forbidden)
    outcome = evaluate_executable_rule_pack(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    assert outcome.status is RuntimeEvaluationStatus.COMPLETED
    assert marker not in outcome.model_dump_json()
