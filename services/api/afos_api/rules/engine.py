from collections.abc import Mapping
from typing import Any

from afos_api.rules.models import EvidenceState, Operator, Rule, RuleResult

MISSING = object()


def _read_path(facts: Mapping[str, Any], path: str) -> Any:
    current: Any = facts
    for segment in path.split("."):
        if not isinstance(current, Mapping) or segment not in current:
            return MISSING
        current = current[segment]
    return current


def evaluate_rule(rule: Rule, facts: Mapping[str, Any]) -> RuleResult:
    """Evaluate one rule without inference or side effects."""
    observed = _read_path(facts, rule.fact_path)
    if observed is MISSING or observed is None:
        return RuleResult(
            rule_id=rule.id,
            state=EvidenceState.UNKNOWN,
            message=rule.message_unknown,
            expected=rule.expected,
        )

    passed = _apply_operator(rule.operator, observed, rule.expected)
    return RuleResult(
        rule_id=rule.id,
        state=EvidenceState.PASS if passed else EvidenceState.FAIL,
        message=rule.message_pass if passed else rule.message_fail,
        observed=observed,
        expected=rule.expected,
    )


def _apply_operator(operator: Operator, observed: Any, expected: Any) -> bool:
    if operator is Operator.EQUALS:
        return observed == expected
    if operator is Operator.GTE:
        return observed >= expected
    if operator is Operator.LTE:
        return observed <= expected
    if operator is Operator.EXISTS:
        return observed is not None
    raise ValueError(f"Unsupported operator: {operator}")

