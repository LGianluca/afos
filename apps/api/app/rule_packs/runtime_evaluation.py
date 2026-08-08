from __future__ import annotations

import hmac

from afos_api.rule_packs.release_models import ExecutableRulePack
from afos_api.rule_packs.runtime_evaluation_hashes import (
    fact_set_sha256,
    runtime_evaluation_report_record_sha256,
)
from afos_api.rule_packs.runtime_evaluation_models import (
    BLOCKING_MESSAGES,
    MAX_RUNTIME_EVIDENCE_IDS,
    MAX_RUNTIME_FACTS,
    MAX_RUNTIME_OBSERVATIONS,
    EvaluatedRuleIdentity,
    RuntimeEvaluationBlockingFinding,
    RuntimeEvaluationBlockingReasonCode,
    RuntimeEvaluationOutcome,
    RuntimeEvaluationReport,
    RuntimeEvaluationStatus,
)
from afos_api.rules import engine as rule_engine
from afos_api.rules.engine import aggregate_results, evaluate_rule
from afos_api.rules.models import (
    AggregateResult,
    AlwaysApplicability,
    EvaluationContext,
    FactSet,
    PredicateApplicability,
    Rule,
    RuleEvaluationStage,
    RuleResult,
    RuleState,
)


def evaluate_executable_rule_pack(
    executable_rule_pack: ExecutableRulePack,
    facts: FactSet,
    context: EvaluationContext,
) -> RuntimeEvaluationOutcome:
    """Evaluate a released executable pack without trusting caller-owned instances."""
    try:
        pack_json = executable_rule_pack.model_dump_json()
        if type(executable_rule_pack) is not ExecutableRulePack:
            raise TypeError("unsupported executable rule pack instance")
        pack = ExecutableRulePack.model_validate_json(pack_json)
    except Exception:
        return _blocked(
            RuntimeEvaluationBlockingReasonCode.INPUT_EXECUTABLE_RULE_PACK_INCOHERENT
        )
    try:
        facts_json = facts.model_dump_json()
        if type(facts) is not FactSet:
            raise TypeError("unsupported fact set instance")
        validated_facts = FactSet.model_validate_json(facts_json)
    except Exception:
        return _blocked(RuntimeEvaluationBlockingReasonCode.INPUT_FACT_SET_INCOHERENT)
    try:
        context_json = context.model_dump_json()
        if type(context) is not EvaluationContext:
            raise TypeError("unsupported evaluation context instance")
        validated_context = EvaluationContext.model_validate_json(context_json)
    except Exception:
        return _blocked(
            RuntimeEvaluationBlockingReasonCode.INPUT_EVALUATION_CONTEXT_INCOHERENT
        )

    observation_count = sum(
        len(fact.observations) for fact in validated_facts.facts
    )
    if (
        len(validated_facts.facts) > MAX_RUNTIME_FACTS
        or observation_count > MAX_RUNTIME_OBSERVATIONS
    ):
        return _blocked(
            RuntimeEvaluationBlockingReasonCode.INPUT_FACT_SET_LIMIT_EXCEEDED
        )
    evidence_ids = tuple(
        observation.evidence.evidence_id
        for fact in validated_facts.facts
        for observation in fact.observations
    )
    if len(evidence_ids) > MAX_RUNTIME_EVIDENCE_IDS:
        return _blocked(
            RuntimeEvaluationBlockingReasonCode.INPUT_FACT_SET_LIMIT_EXCEEDED
        )
    if len(evidence_ids) != len(set(evidence_ids)):
        return _blocked(RuntimeEvaluationBlockingReasonCode.EVIDENCE_ID_COLLISION)
    available_evidence_ids = tuple(sorted(evidence_ids))
    evidence_ids_by_fact_path = {
        fact.path: frozenset(
            observation.evidence.evidence_id for observation in fact.observations
        )
        for fact in sorted(validated_facts.facts, key=lambda item: item.path)
    }
    try:
        facts_digest = fact_set_sha256(validated_facts)
    except Exception:
        return _blocked(RuntimeEvaluationBlockingReasonCode.INPUT_FACT_SET_INCOHERENT)

    results: list[RuleResult] = []
    available_evidence = set(available_evidence_ids)
    for entry in pack.entries:
        try:
            raw_result = evaluate_rule(entry.rule, validated_facts, validated_context)
        except Exception:
            return _blocked(RuntimeEvaluationBlockingReasonCode.RULE_EVALUATION_FAILED)
        try:
            result = RuleResult.model_validate_json(raw_result.model_dump_json())
        except Exception:
            return _blocked(
                RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH
            )
        used_evidence = (
            set(result.applicability_evidence_ids)
            | set(result.used_evidence_ids)
            | set(result.conflicting_evidence_ids)
        )
        if (
            result.evaluation_id != validated_context.evaluation_id
            or result.as_of != validated_context.as_of
            or result.rule_id != entry.rule_id
            or result.rule_version != entry.rule_version
            or result.severity != entry.rule.severity
            or result.expected != entry.rule.expected
            or result.normative_references != entry.rule.normative_references
            or not used_evidence.issubset(available_evidence)
            or not _evidence_binding_matches(
                result, entry.rule, evidence_ids_by_fact_path
            )
            or any(existing.rule_id == result.rule_id for existing in results)
        ):
            return _blocked(
                RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH
            )
        results.append(result)

    ordered_results = tuple(results)
    expected_keys = tuple((entry.rule_id, entry.rule_version) for entry in pack.entries)
    actual_keys = tuple((result.rule_id, result.rule_version) for result in ordered_results)
    if actual_keys != expected_keys:
        return _blocked(RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH)

    try:
        raw_aggregate = aggregate_results(ordered_results, validated_context)
    except Exception:
        return _blocked(RuntimeEvaluationBlockingReasonCode.AGGREGATION_FAILED)
    try:
        aggregate = AggregateResult.model_validate_json(raw_aggregate.model_dump_json())
        replayed = rule_engine.aggregate_results(ordered_results, validated_context)
    except Exception:
        return _blocked(RuntimeEvaluationBlockingReasonCode.AGGREGATE_RESULT_MISMATCH)
    if (
        aggregate != replayed
        or aggregate.evaluation_id != validated_context.evaluation_id
        or aggregate.as_of != validated_context.as_of
        or aggregate.total_rules != len(pack.entries)
        or aggregate.evaluated_rule_ids != tuple(entry.rule_id for entry in pack.entries)
    ):
        return _blocked(RuntimeEvaluationBlockingReasonCode.AGGREGATE_RESULT_MISMATCH)

    identities = tuple(
        EvaluatedRuleIdentity(
            rule_id=entry.rule_id,
            rule_version=entry.rule_version,
            executable_rule_sha256=entry.executable_rule_sha256,
        )
        for entry in pack.entries
    )
    values = {
        "schema_version": "afos.runtime-evaluation-report/v0",
        "runtime_contract_version": (
            "afos.executable-rule-pack-runtime-evaluation/v0"
        ),
        "release_id": pack.release_id,
        "release_sha256": pack.release_sha256,
        "pack_id": pack.pack_id,
        "pack_version": pack.pack_version,
        "measure_id": pack.measure_id,
        "measure_version": pack.measure_version,
        "executable_catalog_sha256": pack.executable_catalog_sha256,
        "executable_rule_pack_sha256": pack.executable_rule_pack_sha256,
        "evaluation_id": validated_context.evaluation_id,
        "as_of": validated_context.as_of,
        "fact_set_sha256": facts_digest,
        "available_evidence_ids": available_evidence_ids,
        "evaluated_rules": identities,
        "rule_results": ordered_results,
        "aggregate_result": aggregate,
    }
    try:
        digest = runtime_evaluation_report_record_sha256(**values)
        report = RuntimeEvaluationReport(
            **values, runtime_evaluation_report_sha256=digest
        )
        report = RuntimeEvaluationReport.model_validate_json(report.model_dump_json())
    except Exception:
        return _blocked(RuntimeEvaluationBlockingReasonCode.REPORT_BUILD_FAILED)
    if not hmac.compare_digest(
        report.runtime_evaluation_report_sha256, digest
    ):
        return _blocked(RuntimeEvaluationBlockingReasonCode.REPORT_BUILD_FAILED)
    return RuntimeEvaluationOutcome(
        status=RuntimeEvaluationStatus.COMPLETED,
        report=report,
        blocking_findings=(),
    )


def _blocked(code: RuntimeEvaluationBlockingReasonCode) -> RuntimeEvaluationOutcome:
    finding = RuntimeEvaluationBlockingFinding(
        reason_code=code,
        message=BLOCKING_MESSAGES[code],
    )
    return RuntimeEvaluationOutcome(
        status=RuntimeEvaluationStatus.BLOCKED,
        report=None,
        blocking_findings=(finding,),
    )


def _evidence_binding_matches(
    result: RuleResult,
    rule: Rule,
    evidence_ids_by_fact_path: dict[str, frozenset[str]],
) -> bool:
    expected_message = {
        RuleState.PASS: rule.messages.pass_message,
        RuleState.FAIL: rule.messages.fail,
        RuleState.UNKNOWN: rule.messages.unknown,
        RuleState.NOT_APPLICABLE: rule.messages.not_applicable,
        RuleState.CONFLICT: rule.messages.conflict,
    }[result.state]
    if result.message != expected_message:
        return False
    if result.evaluation_stage is RuleEvaluationStage.TEMPORAL:
        return (
            result.applicability_evidence_ids == ()
            and result.used_evidence_ids == ()
            and result.conflicting_evidence_ids == ()
        )

    applicability = rule.applicability
    if result.evaluation_stage is RuleEvaluationStage.APPLICABILITY:
        if not isinstance(applicability, PredicateApplicability):
            return False
        expected_applicability_ids = tuple(
            sorted(evidence_ids_by_fact_path.get(applicability.fact_path, frozenset()))
        )
        expected_conflicting_ids = (
            expected_applicability_ids if result.state is RuleState.CONFLICT else ()
        )
        return (
            result.applicability_evidence_ids == expected_applicability_ids
            and result.used_evidence_ids == expected_applicability_ids
            and result.conflicting_evidence_ids == expected_conflicting_ids
        )

    if result.evaluation_stage is not RuleEvaluationStage.REQUIREMENT:
        return False
    expected_requirement_ids = tuple(
        sorted(evidence_ids_by_fact_path.get(rule.fact_path, frozenset()))
    )
    if isinstance(applicability, AlwaysApplicability):
        expected_applicability_ids: tuple[str, ...] = ()
    else:
        assert isinstance(applicability, PredicateApplicability)
        expected_applicability_ids = tuple(
            sorted(evidence_ids_by_fact_path.get(applicability.fact_path, frozenset()))
        )
    expected_used_ids = tuple(
        sorted(set(expected_applicability_ids) | set(expected_requirement_ids))
    )
    expected_conflicting_ids = (
        expected_requirement_ids if result.state is RuleState.CONFLICT else ()
    )
    return (
        result.applicability_evidence_ids == expected_applicability_ids
        and result.used_evidence_ids == expected_used_ids
        and result.conflicting_evidence_ids == expected_conflicting_ids
    )
