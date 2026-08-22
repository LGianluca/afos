from __future__ import annotations

import hmac
from datetime import datetime

from app.models.governed_evaluation import (
    CORE_BLOCKING_MESSAGES,
    GOVERNED_EVALUATION_CONTRACT_VERSION,
    MAX_EVIDENCE_ITEMS,
    EvaluatedRuleIdentityV1,
    ExcludedEvidenceV1,
    GovernedEvaluationBlockingFinding,
    GovernedEvaluationBlockingReasonCode,
    GovernedEvaluationContextV1,
    GovernedEvaluationOutcomeV1,
    GovernedEvaluationSnapshotV1,
    GovernedEvaluationStatus,
    GovernedEvidenceSnapshotV1,
    GovernedResolutionProofV1,
    authoritative_evidence_completeness,
    authoritative_governed_evidence_projection,
    authoritative_rule_result_matches,
    canonical_utc_z,
)
from app.models.rules import (
    AggregateReasonCode,
    AggregateResult,
    AggregateState,
    EvaluationContext,
    FactSet,
    Rule,
    RuleEvaluationStage,
    RuleResult,
    RuleState,
    RuleStateCounts,
    Severity,
)
from app.rule_packs.governed_evaluation_hashes import (
    governed_evaluated_fact_set_sha256,
    governed_evaluation_content_id,
    governed_evaluation_snapshot_record_sha256,
)
from app.rules.engine import aggregate_results, evaluate_rule


def evaluate_governed_resolved_pack(
    resolution_proof: GovernedResolutionProofV1,
    evidence_snapshot: GovernedEvidenceSnapshotV1,
) -> GovernedEvaluationOutcomeV1:
    """Evaluate one already-resolved executable pack exactly once per rule."""
    if _presented_evidence_count(evidence_snapshot) > MAX_EVIDENCE_ITEMS:
        return _blocked(GovernedEvaluationBlockingReasonCode.INPUT_LIMIT_EXCEEDED)
    try:
        if type(resolution_proof) is not GovernedResolutionProofV1:
            raise TypeError
        resolution = GovernedResolutionProofV1.model_validate_json(
            resolution_proof.model_dump_json(warnings="error"), strict=True
        )
        if resolution != resolution_proof:
            raise ValueError
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        return _blocked(GovernedEvaluationBlockingReasonCode.INPUT_RESOLUTION_INCOHERENT)
    try:
        if type(evidence_snapshot) is not GovernedEvidenceSnapshotV1:
            raise TypeError
        evidence = GovernedEvidenceSnapshotV1.model_validate_json(
            evidence_snapshot.model_dump_json(warnings="error"), strict=True
        )
        if evidence != evidence_snapshot:
            raise ValueError
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        return _blocked(GovernedEvaluationBlockingReasonCode.INPUT_EVIDENCE_SNAPSHOT_INCOHERENT)

    if not _pack_binding_matches(resolution):
        return _blocked(GovernedEvaluationBlockingReasonCode.PACK_BINDING_MISMATCH)

    record = resolution.resolution_record
    pack = resolution.executable_rule_pack
    evaluation_id = governed_evaluation_content_id(
        record.resolution_sha256, evidence.evidence_snapshot_sha256
    )
    context = EvaluationContext(as_of=record.as_of.date(), evaluation_id=evaluation_id)
    try:
        facts, exclusions = project_governed_evidence(evidence, as_of=record.as_of)
        fact_digest = governed_evaluated_fact_set_sha256(facts)
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        return _blocked(GovernedEvaluationBlockingReasonCode.INPUT_EVIDENCE_SNAPSHOT_INCOHERENT)

    results: list[RuleResult] = []
    for entry in pack.entries:
        try:
            supplied = evaluate_rule(entry.rule, facts, context)
        except (KeyboardInterrupt, SystemExit, MemoryError):
            raise
        except Exception:
            return _blocked(GovernedEvaluationBlockingReasonCode.RULE_ENGINE_EXECUTION_FAILED)
        try:
            if type(supplied) is not RuleResult:
                raise TypeError
            result = RuleResult.model_validate_json(
                supplied.model_dump_json(warnings="error"), strict=True
            )
            if not _result_binding_matches(
                result,
                entry.rule,
                facts,
                context,
            ):
                raise ValueError
        except (KeyboardInterrupt, SystemExit, MemoryError):
            raise
        except Exception:
            return _blocked(GovernedEvaluationBlockingReasonCode.RULE_RESULT_INCOHERENT)
        results.append(result)

    ordered_results = tuple(results)
    try:
        supplied_aggregate = aggregate_results(ordered_results, context)
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        return _blocked(GovernedEvaluationBlockingReasonCode.RULE_ENGINE_EXECUTION_FAILED)
    try:
        if type(supplied_aggregate) is not AggregateResult:
            raise TypeError
        aggregate = AggregateResult.model_validate_json(
            supplied_aggregate.model_dump_json(warnings="error"), strict=True
        )
        expected_aggregate = _independent_aggregate_oracle(ordered_results, context)
        if not _aggregate_matches_expected(aggregate, expected_aggregate):
            raise ValueError
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        return _blocked(GovernedEvaluationBlockingReasonCode.AGGREGATE_MISMATCH)

    try:
        completeness = authoritative_evidence_completeness(
            pack.entries, ordered_results, exclusions
        )
        identities = tuple(
            EvaluatedRuleIdentityV1(
                rule_id=entry.rule_id,
                rule_version=entry.rule_version,
                executable_rule_sha256=entry.executable_rule_sha256,
            )
            for entry in pack.entries
        )
        governed_context = GovernedEvaluationContextV1(
            resolution_as_of=record.as_of,
            rule_engine_context=context,
        )
        values = {
            "schema_version": "afos.governed-evaluation-snapshot/v1",
            "contract_version": GOVERNED_EVALUATION_CONTRACT_VERSION,
            "evaluation_id": evaluation_id,
            "resolution_proof": resolution,
            "context": governed_context,
            "evidence_snapshot": evidence,
            "evidence_snapshot_sha256": evidence.evidence_snapshot_sha256,
            "evaluated_fact_set": facts,
            "evaluated_fact_set_sha256": fact_digest,
            "excluded_evidence": exclusions,
            "evaluated_rules": identities,
            "rule_results": ordered_results,
            "aggregate_result": aggregate,
            "legal_eligibility": aggregate.aggregate_state,
            "evidence_completeness": completeness,
        }
        digest = governed_evaluation_snapshot_record_sha256(**values)
        snapshot = GovernedEvaluationSnapshotV1(
            **values, governed_evaluation_snapshot_sha256=digest
        )
        snapshot = GovernedEvaluationSnapshotV1.model_validate_json(
            snapshot.model_dump_json(warnings="error"), strict=True
        )
        if not hmac.compare_digest(snapshot.governed_evaluation_snapshot_sha256, digest):
            raise ValueError
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        return _blocked(GovernedEvaluationBlockingReasonCode.SNAPSHOT_BUILD_FAILED)
    return GovernedEvaluationOutcomeV1(
        status=GovernedEvaluationStatus.COMPLETED,
        snapshot=snapshot,
        blocking_findings=(),
    )


def project_governed_evidence(
    evidence_snapshot: GovernedEvidenceSnapshotV1,
    *,
    as_of: datetime,
) -> tuple[FactSet, tuple[ExcludedEvidenceV1, ...]]:
    canonical_utc_z(as_of)
    try:
        if type(evidence_snapshot) is not GovernedEvidenceSnapshotV1:
            raise TypeError
        validated = GovernedEvidenceSnapshotV1.model_validate_json(
            evidence_snapshot.model_dump_json(warnings="error"), strict=True
        )
        if validated.evidence_items != evidence_snapshot.evidence_items or not hmac.compare_digest(
            validated.evidence_snapshot_sha256,
            evidence_snapshot.evidence_snapshot_sha256,
        ):
            raise ValueError
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception as error:
        raise ValueError("governed evidence snapshot input is not coherent") from error
    return authoritative_governed_evidence_projection(validated, as_of=as_of)


def _presented_evidence_count(value: object) -> int:
    try:
        items = value.evidence_items  # type: ignore[attr-defined]
        return len(items) if type(items) is tuple else MAX_EVIDENCE_ITEMS + 1
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        return 0


def _pack_binding_matches(proof: GovernedResolutionProofV1) -> bool:
    record = proof.resolution_record
    pack = proof.executable_rule_pack
    return (
        proof.registry_id == record.registry_id
        and proof.registry_entry_id == record.registry_entry_id
        and hmac.compare_digest(proof.registry_sha256, record.registry_sha256)
        and hmac.compare_digest(proof.registry_entry_sha256, record.registry_entry_sha256)
        and (pack.measure_id, pack.measure_version) == (record.measure_id, record.measure_version)
        and hmac.compare_digest(pack.release_sha256, record.release_sha256)
        and hmac.compare_digest(pack.executable_catalog_sha256, record.executable_catalog_sha256)
        and hmac.compare_digest(
            pack.executable_rule_pack_sha256, record.executable_rule_pack_sha256
        )
    )


def _result_binding_matches(
    result: RuleResult,
    rule: Rule,
    facts: FactSet,
    context: EvaluationContext,
) -> bool:
    return authoritative_rule_result_matches(result, rule, facts, context)


def _independent_aggregate_oracle(
    results: tuple[RuleResult, ...], context: EvaluationContext
) -> AggregateResult:
    ordered = tuple(sorted(results, key=lambda item: item.rule_id))
    counts = RuleStateCounts(
        passed=sum(item.state is RuleState.PASS for item in ordered),
        failed=sum(item.state is RuleState.FAIL for item in ordered),
        unknown=sum(item.state is RuleState.UNKNOWN for item in ordered),
        not_applicable=sum(item.state is RuleState.NOT_APPLICABLE for item in ordered),
        conflict=sum(item.state is RuleState.CONFLICT for item in ordered),
    )
    blocking = tuple(
        item.rule_id
        for item in ordered
        if item.state is RuleState.FAIL and item.severity is Severity.HARD
    )
    unknown = tuple(item.rule_id for item in ordered if item.state is RuleState.UNKNOWN)
    conflicts = tuple(item.rule_id for item in ordered if item.state is RuleState.CONFLICT)
    applicable = tuple(
        item.rule_id for item in ordered if item.evaluation_stage is RuleEvaluationStage.REQUIREMENT
    )
    if blocking:
        state, reason = AggregateState.NOT_ELIGIBLE, AggregateReasonCode.HARD_FAIL_PRESENT
    elif unknown or conflicts:
        state, reason = (
            AggregateState.NOT_DETERMINABLE,
            AggregateReasonCode.UNRESOLVED_RULE_RESULTS,
        )
    elif ordered and counts.not_applicable == len(ordered):
        state, reason = (
            AggregateState.NOT_DETERMINABLE,
            AggregateReasonCode.NO_APPLICABLE_REQUIREMENTS,
        )
    elif ordered:
        state, reason = AggregateState.ELIGIBLE, AggregateReasonCode.ALL_APPLICABLE_RULES_PASSED
    else:
        state, reason = AggregateState.NOT_DETERMINABLE, AggregateReasonCode.NO_RULE_RESULTS
    return AggregateResult(
        evaluation_id=context.evaluation_id,
        as_of=context.as_of,
        aggregate_state=state,
        aggregate_reason_code=reason,
        total_rules=len(ordered),
        counts=counts,
        evaluated_rule_ids=tuple(item.rule_id for item in ordered),
        blocking_rule_ids=blocking,
        unknown_rule_ids=unknown,
        conflicting_rule_ids=conflicts,
        applicable_rule_ids=applicable,
    )


def _aggregate_matches_expected(actual: AggregateResult, expected: AggregateResult) -> bool:
    return hmac.compare_digest(actual.evaluation_id, expected.evaluation_id) and (
        actual.as_of,
        actual.aggregate_state,
        actual.aggregate_reason_code,
        actual.total_rules,
        actual.counts,
        actual.evaluated_rule_ids,
        actual.blocking_rule_ids,
        actual.unknown_rule_ids,
        actual.conflicting_rule_ids,
        actual.applicable_rule_ids,
    ) == (
        expected.as_of,
        expected.aggregate_state,
        expected.aggregate_reason_code,
        expected.total_rules,
        expected.counts,
        expected.evaluated_rule_ids,
        expected.blocking_rule_ids,
        expected.unknown_rule_ids,
        expected.conflicting_rule_ids,
        expected.applicable_rule_ids,
    )


def _blocked(code: GovernedEvaluationBlockingReasonCode) -> GovernedEvaluationOutcomeV1:
    return GovernedEvaluationOutcomeV1(
        status=GovernedEvaluationStatus.BLOCKED,
        snapshot=None,
        blocking_findings=(
            GovernedEvaluationBlockingFinding(
                reason_code=code,
                message=CORE_BLOCKING_MESSAGES[code],
            ),
        ),
    )
