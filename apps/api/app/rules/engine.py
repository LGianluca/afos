from __future__ import annotations

from dataclasses import dataclass

from app.models.rules import (
    AggregateReasonCode,
    AggregateResult,
    AggregateState,
    AlwaysApplicability,
    DateValue,
    DecimalValue,
    EvaluationContext,
    ExpectedValue,
    FactSet,
    IntegerValue,
    Operator,
    PredicateApplicability,
    QualifiedEvidencePolicy,
    ReasonCode,
    Rule,
    RuleEvaluationStage,
    RuleResult,
    RuleState,
    RuleStateCounts,
    Severity,
    TypedValue,
)


class RuleNotExecutableError(ValueError):
    """Raised when a rule is not approved, validated, and normatively traceable."""


@dataclass(frozen=True)
class _ResolvedFact:
    value: TypedValue | None
    reason_code: ReasonCode | None
    evidence_ids: tuple[str, ...]
    conflicting_evidence_ids: tuple[str, ...] = ()


def evaluate_rule(rule: Rule, facts: FactSet, context: EvaluationContext) -> RuleResult:
    """Evaluate one executable rule without inference, side effects, or implicit time."""
    _ensure_executable(rule)

    if context.as_of < rule.effective_from or (
        rule.effective_to is not None and context.as_of > rule.effective_to
    ):
        return _result(
            rule,
            context,
            state=RuleState.NOT_APPLICABLE,
            reason_code=ReasonCode.RULE_OUTSIDE_EFFECTIVE_PERIOD,
            evaluation_stage=RuleEvaluationStage.TEMPORAL,
            message=rule.messages.not_applicable,
        )

    applicability_result, applicability_evidence_ids = _evaluate_applicability(rule, facts, context)
    if applicability_result is not None:
        return applicability_result

    resolved = _resolve_fact(rule.fact_path, facts, policy=rule.requirement_evidence_policy)
    if resolved.reason_code is ReasonCode.EVIDENCE_CONFLICT:
        return _result(
            rule,
            context,
            state=RuleState.CONFLICT,
            reason_code=ReasonCode.EVIDENCE_CONFLICT,
            evaluation_stage=RuleEvaluationStage.REQUIREMENT,
            message=rule.messages.conflict,
            applicability_evidence_ids=applicability_evidence_ids,
            conflicting_evidence_ids=resolved.conflicting_evidence_ids,
        )
    if resolved.reason_code is not None:
        return _result(
            rule,
            context,
            state=RuleState.UNKNOWN,
            reason_code=resolved.reason_code,
            evaluation_stage=RuleEvaluationStage.REQUIREMENT,
            message=rule.messages.unknown,
            applicability_evidence_ids=applicability_evidence_ids,
            used_evidence_ids=resolved.evidence_ids,
        )

    assert resolved.value is not None
    passed = _apply_operator(rule.operator, resolved.value, rule.expected)
    if passed is None:
        return _result(
            rule,
            context,
            state=RuleState.UNKNOWN,
            reason_code=ReasonCode.TYPE_MISMATCH,
            evaluation_stage=RuleEvaluationStage.REQUIREMENT,
            message=rule.messages.unknown,
            observed=resolved.value,
            applicability_evidence_ids=applicability_evidence_ids,
            used_evidence_ids=resolved.evidence_ids,
        )

    return _result(
        rule,
        context,
        state=RuleState.PASS if passed else RuleState.FAIL,
        reason_code=(
            ReasonCode.PREDICATE_SATISFIED if passed else ReasonCode.PREDICATE_NOT_SATISFIED
        ),
        evaluation_stage=RuleEvaluationStage.REQUIREMENT,
        message=rule.messages.pass_message if passed else rule.messages.fail,
        observed=resolved.value,
        applicability_evidence_ids=applicability_evidence_ids,
        used_evidence_ids=resolved.evidence_ids,
    )


def aggregate_results(
    results: tuple[RuleResult, ...], context: EvaluationContext
) -> AggregateResult:
    """Aggregate rule results with deterministic, probability-free precedence."""
    _validate_aggregate_input(results, context)

    ordered = tuple(sorted(results, key=lambda result: result.rule_id))
    counts = RuleStateCounts(
        passed=sum(result.state is RuleState.PASS for result in ordered),
        failed=sum(result.state is RuleState.FAIL for result in ordered),
        unknown=sum(result.state is RuleState.UNKNOWN for result in ordered),
        not_applicable=sum(result.state is RuleState.NOT_APPLICABLE for result in ordered),
        conflict=sum(result.state is RuleState.CONFLICT for result in ordered),
    )
    blocking_rule_ids = tuple(
        result.rule_id
        for result in ordered
        if result.state is RuleState.FAIL and result.severity is Severity.HARD
    )
    unknown_rule_ids = tuple(
        result.rule_id for result in ordered if result.state is RuleState.UNKNOWN
    )
    conflicting_rule_ids = tuple(
        result.rule_id for result in ordered if result.state is RuleState.CONFLICT
    )
    applicable_rule_ids = tuple(
        result.rule_id
        for result in ordered
        if result.evaluation_stage is RuleEvaluationStage.REQUIREMENT
    )

    if not ordered:
        aggregate_state = AggregateState.NOT_DETERMINABLE
        reason_code = AggregateReasonCode.NO_RULE_RESULTS
    elif blocking_rule_ids:
        aggregate_state = AggregateState.NOT_ELIGIBLE
        reason_code = AggregateReasonCode.HARD_FAIL_PRESENT
    elif unknown_rule_ids or conflicting_rule_ids:
        aggregate_state = AggregateState.NOT_DETERMINABLE
        reason_code = AggregateReasonCode.UNRESOLVED_RULE_RESULTS
    elif counts.not_applicable == len(ordered):
        aggregate_state = AggregateState.NOT_DETERMINABLE
        reason_code = AggregateReasonCode.NO_APPLICABLE_REQUIREMENTS
    else:
        aggregate_state = AggregateState.ELIGIBLE
        reason_code = AggregateReasonCode.ALL_APPLICABLE_RULES_PASSED

    return AggregateResult(
        evaluation_id=context.evaluation_id,
        as_of=context.as_of,
        aggregate_state=aggregate_state,
        aggregate_reason_code=reason_code,
        total_rules=len(ordered),
        counts=counts,
        evaluated_rule_ids=tuple(result.rule_id for result in ordered),
        blocking_rule_ids=blocking_rule_ids,
        unknown_rule_ids=unknown_rule_ids,
        conflicting_rule_ids=conflicting_rule_ids,
        applicable_rule_ids=applicable_rule_ids,
    )


def _ensure_executable(rule: Rule) -> None:
    if not rule.is_executable:
        raise RuleNotExecutableError(
            f"Rule {rule.id}@{rule.rule_version} is not APPROVED, VALIDATED, "
            "and backed by complete normative references"
        )


def _evaluate_applicability(
    rule: Rule, facts: FactSet, context: EvaluationContext
) -> tuple[RuleResult | None, tuple[str, ...]]:
    applicability = rule.applicability
    if isinstance(applicability, AlwaysApplicability):
        return None, ()
    assert isinstance(applicability, PredicateApplicability)

    resolved = _resolve_fact(
        applicability.fact_path,
        facts,
        policy=rule.applicability_evidence_policy,
    )
    if resolved.reason_code is ReasonCode.EVIDENCE_CONFLICT:
        return (
            _result(
                rule,
                context,
                state=RuleState.CONFLICT,
                reason_code=ReasonCode.EVIDENCE_CONFLICT,
                evaluation_stage=RuleEvaluationStage.APPLICABILITY,
                message=rule.messages.conflict,
                applicability_evidence_ids=resolved.conflicting_evidence_ids,
                conflicting_evidence_ids=resolved.conflicting_evidence_ids,
            ),
            resolved.conflicting_evidence_ids,
        )
    if resolved.reason_code is ReasonCode.EVIDENCE_NOT_QUALIFIED:
        return (
            _result(
                rule,
                context,
                state=RuleState.UNKNOWN,
                reason_code=ReasonCode.EVIDENCE_NOT_QUALIFIED,
                evaluation_stage=RuleEvaluationStage.APPLICABILITY,
                message=rule.messages.unknown,
                applicability_evidence_ids=resolved.evidence_ids,
                used_evidence_ids=resolved.evidence_ids,
            ),
            resolved.evidence_ids,
        )
    if resolved.reason_code is not None:
        return (
            _result(
                rule,
                context,
                state=RuleState.UNKNOWN,
                reason_code=ReasonCode.APPLICABILITY_UNDETERMINED,
                evaluation_stage=RuleEvaluationStage.APPLICABILITY,
                message=rule.messages.unknown,
                applicability_evidence_ids=resolved.evidence_ids,
                used_evidence_ids=resolved.evidence_ids,
            ),
            resolved.evidence_ids,
        )

    assert resolved.value is not None
    applicable = _apply_operator(applicability.operator, resolved.value, applicability.expected)
    if applicable is None:
        return (
            _result(
                rule,
                context,
                state=RuleState.UNKNOWN,
                reason_code=ReasonCode.APPLICABILITY_UNDETERMINED,
                evaluation_stage=RuleEvaluationStage.APPLICABILITY,
                message=rule.messages.unknown,
                observed=resolved.value,
                applicability_evidence_ids=resolved.evidence_ids,
                used_evidence_ids=resolved.evidence_ids,
            ),
            resolved.evidence_ids,
        )
    if not applicable:
        return (
            _result(
                rule,
                context,
                state=RuleState.NOT_APPLICABLE,
                reason_code=ReasonCode.APPLICABILITY_NOT_MET,
                evaluation_stage=RuleEvaluationStage.APPLICABILITY,
                message=rule.messages.not_applicable,
                observed=resolved.value,
                applicability_evidence_ids=resolved.evidence_ids,
                used_evidence_ids=resolved.evidence_ids,
            ),
            resolved.evidence_ids,
        )
    return None, resolved.evidence_ids


def _resolve_fact(
    path: str,
    facts: FactSet,
    *,
    policy: QualifiedEvidencePolicy | None = None,
) -> _ResolvedFact:
    fact = facts.get(path)
    if fact is None or not fact.observations:
        return _ResolvedFact(None, ReasonCode.MISSING_FACT, ())

    evidence_ids = tuple(
        sorted(observation.evidence.evidence_id for observation in fact.observations)
    )
    if policy is not None and any(
        not policy.allows(observation.evidence) for observation in fact.observations
    ):
        return _ResolvedFact(
            None,
            ReasonCode.EVIDENCE_NOT_QUALIFIED,
            evidence_ids,
        )
    values = tuple(observation.value for observation in fact.observations)
    if any(value is None for value in values):
        return _ResolvedFact(None, ReasonCode.NULL_VALUE, evidence_ids)

    non_null_values = tuple(value for value in values if value is not None)
    first = non_null_values[0]
    if any(value != first for value in non_null_values[1:]):
        return _ResolvedFact(
            None,
            ReasonCode.EVIDENCE_CONFLICT,
            (),
            evidence_ids,
        )
    return _ResolvedFact(first, None, evidence_ids)


def _apply_operator(
    operator: Operator, observed: TypedValue, expected: ExpectedValue
) -> bool | None:
    if operator is Operator.EXISTS:
        return True

    if operator is Operator.IN:
        assert isinstance(expected, tuple)
        if not expected or type(observed) is not type(expected[0]):
            return None
        return observed in expected

    assert expected is not None and not isinstance(expected, tuple)
    if type(observed) is not type(expected):
        return None
    if operator is Operator.EQUALS:
        return observed.value == expected.value
    if operator is Operator.NOT_EQUALS:
        return observed.value != expected.value
    if operator is Operator.GTE:
        if not isinstance(observed, (IntegerValue, DecimalValue, DateValue)):
            return None
        return observed.value >= expected.value
    if operator is Operator.LTE:
        if not isinstance(observed, (IntegerValue, DecimalValue, DateValue)):
            return None
        return observed.value <= expected.value
    raise AssertionError(f"Unsupported validated operator: {operator}")


def _result(
    rule: Rule,
    context: EvaluationContext,
    *,
    state: RuleState,
    reason_code: ReasonCode,
    evaluation_stage: RuleEvaluationStage,
    message: str,
    observed: TypedValue | None = None,
    applicability_evidence_ids: tuple[str, ...] = (),
    used_evidence_ids: tuple[str, ...] = (),
    conflicting_evidence_ids: tuple[str, ...] = (),
) -> RuleResult:
    all_used_evidence_ids = tuple(
        sorted(
            set(applicability_evidence_ids) | set(used_evidence_ids) | set(conflicting_evidence_ids)
        )
    )
    return RuleResult(
        evaluation_id=context.evaluation_id,
        rule_id=rule.id,
        rule_version=rule.rule_version,
        state=state,
        reason_code=reason_code,
        evaluation_stage=evaluation_stage,
        severity=rule.severity,
        message=message,
        observed=observed,
        expected=rule.expected,
        applicability_evidence_ids=tuple(sorted(set(applicability_evidence_ids))),
        used_evidence_ids=all_used_evidence_ids,
        conflicting_evidence_ids=conflicting_evidence_ids,
        normative_references=rule.normative_references,
        as_of=context.as_of,
    )


def _validate_aggregate_input(results: tuple[RuleResult, ...], context: EvaluationContext) -> None:
    rule_ids = [result.rule_id for result in results]
    if len(rule_ids) != len(set(rule_ids)):
        raise ValueError("aggregate input contains duplicate rule IDs")
    if any(
        result.evaluation_id != context.evaluation_id or result.as_of != context.as_of
        for result in results
    ):
        raise ValueError("all rule results must match the evaluation context")
