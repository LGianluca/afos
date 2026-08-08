from __future__ import annotations

import hashlib
import hmac
from typing import Literal

from pydantic import Field, model_validator

from afos_api.rule_packs.approval_governance_models import (
    ApprovalRecordV1Status,
    AssuranceLevel,
    GovernanceProfile,
)
from afos_api.rule_packs.canonical import canonicalize_semantic_projection
from afos_api.rule_packs.release_governance_models import ExecutableRulePackV1
from afos_api.rule_packs.release_models import MAX_RULES, ExecutableRuleEntry
from afos_api.rule_packs.runtime_evaluation import _evidence_binding_matches
from afos_api.rule_packs.runtime_evaluation_hashes import (
    fact_set_sha256,
    runtime_evaluation_report_record_projection,
)
from afos_api.rule_packs.runtime_evaluation_models import (
    BLOCKING_MESSAGES,
    MAX_RUNTIME_EVIDENCE_IDS,
    MAX_RUNTIME_FACTS,
    MAX_RUNTIME_OBSERVATIONS,
    EvaluatedRuleIdentity,
    RuntimeEvaluationBlockingFinding,
    RuntimeEvaluationBlockingReasonCode,
    RuntimeEvaluationModel,
    RuntimeEvaluationReport,
    RuntimeEvaluationStatus,
)
from afos_api.rules import engine as rule_engine
from afos_api.rules.engine import aggregate_results, evaluate_rule
from afos_api.rules.models import (
    AggregateResult,
    EvaluationContext,
    Fact,
    FactSet,
    Observation,
    Rule,
    RuleResult,
)

RUNTIME_GOVERNANCE_CONTRACT_VERSION = "afos.executable-rule-pack-runtime-evaluation/v1"


class RuntimeEvaluationReportV1(RuntimeEvaluationReport):
    schema_version: Literal["afos.runtime-evaluation-report/v1"] = (
        "afos.runtime-evaluation-report/v1"
    )
    runtime_contract_version: Literal[RUNTIME_GOVERNANCE_CONTRACT_VERSION] = (
        RUNTIME_GOVERNANCE_CONTRACT_VERSION
    )
    governance_profile: GovernanceProfile
    assurance_level: AssuranceLevel
    approval_status: ApprovalRecordV1Status

    @model_validator(mode="after")
    def validate_governance_hash(self):
        if not hmac.compare_digest(
            runtime_evaluation_report_v1_sha256(self), self.runtime_evaluation_report_sha256
        ):
            raise ValueError("governed runtime report hash mismatch")
        return self


class RuntimeEvaluationOutcomeV1(RuntimeEvaluationModel):
    schema_version: Literal["afos.runtime-evaluation-outcome/v1"] = (
        "afos.runtime-evaluation-outcome/v1"
    )
    status: RuntimeEvaluationStatus
    report: RuntimeEvaluationReportV1 | None
    blocking_findings: tuple[RuntimeEvaluationBlockingFinding, ...] = Field(max_length=20)

    @model_validator(mode="after")
    def validate_state(self):
        if self.status is RuntimeEvaluationStatus.COMPLETED:
            if self.report is None or self.blocking_findings:
                raise ValueError("completed v1 runtime requires only report")
        elif self.report is not None or not self.blocking_findings:
            raise ValueError("blocked v1 runtime requires only findings")
        return self


def runtime_evaluation_report_v1_projection(report: RuntimeEvaluationReportV1) -> dict[str, object]:
    base = runtime_evaluation_report_record_projection(
        **{
            name: getattr(report, name)
            for name in RuntimeEvaluationReport.model_fields
            if name != "runtime_evaluation_report_sha256"
        }
    )
    base.update(
        {
            "governance_profile": report.governance_profile,
            "assurance_level": report.assurance_level,
            "approval_status": report.approval_status,
        }
    )
    return base


def runtime_evaluation_report_v1_sha256(report: RuntimeEvaluationReportV1) -> str:
    envelope = {
        "hash_contract": "afos.sha256/v0",
        "artifact_type": "runtime-evaluation-report",
        "schema_version": report.schema_version,
        "payload": runtime_evaluation_report_v1_projection(report),
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def evaluate_executable_rule_pack_v1(pack, facts, context) -> RuntimeEvaluationOutcomeV1:
    try:
        _preflight_pack(pack)
        pack = ExecutableRulePackV1.model_validate_json(pack.model_dump_json())
    except Exception:
        return _blocked(RuntimeEvaluationBlockingReasonCode.INPUT_EXECUTABLE_RULE_PACK_INCOHERENT)
    try:
        _preflight_facts(facts)
        facts = FactSet.model_validate_json(facts.model_dump_json())
    except ValueError:
        return _blocked(RuntimeEvaluationBlockingReasonCode.INPUT_FACT_SET_LIMIT_EXCEEDED)
    except Exception:
        return _blocked(RuntimeEvaluationBlockingReasonCode.INPUT_FACT_SET_INCOHERENT)
    try:
        if type(context) is not EvaluationContext:
            raise TypeError
        context = EvaluationContext.model_validate_json(context.model_dump_json())
    except Exception:
        return _blocked(RuntimeEvaluationBlockingReasonCode.INPUT_EVALUATION_CONTEXT_INCOHERENT)

    evidence_ids = tuple(
        observation.evidence.evidence_id
        for fact in facts.facts
        for observation in fact.observations
    )
    if len(evidence_ids) != len(set(evidence_ids)):
        return _blocked(RuntimeEvaluationBlockingReasonCode.EVIDENCE_ID_COLLISION)
    available_evidence_ids = tuple(sorted(evidence_ids))
    evidence_ids_by_fact_path = {
        fact.path: frozenset(item.evidence.evidence_id for item in fact.observations)
        for fact in facts.facts
    }
    try:
        facts_digest = fact_set_sha256(facts)
    except Exception:
        return _blocked(RuntimeEvaluationBlockingReasonCode.INPUT_FACT_SET_INCOHERENT)

    results: list[RuleResult] = []
    for entry in pack.entries:
        try:
            raw = evaluate_rule(entry.rule, facts, context)
        except Exception:
            return _blocked(RuntimeEvaluationBlockingReasonCode.RULE_EVALUATION_FAILED)
        try:
            result = RuleResult.model_validate_json(raw.model_dump_json())
        except Exception:
            return _blocked(RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH)
        used = (
            set(result.applicability_evidence_ids)
            | set(result.used_evidence_ids)
            | set(result.conflicting_evidence_ids)
        )
        if (
            result.evaluation_id != context.evaluation_id
            or result.as_of != context.as_of
            or result.rule_id != entry.rule_id
            or result.rule_version != entry.rule_version
            or result.severity != entry.rule.severity
            or result.expected != entry.rule.expected
            or result.normative_references != entry.rule.normative_references
            or not used.issubset(set(available_evidence_ids))
            or not _evidence_binding_matches(result, entry.rule, evidence_ids_by_fact_path)
            or any(existing.rule_id == result.rule_id for existing in results)
        ):
            return _blocked(RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH)
        results.append(result)
    ordered_results = tuple(results)
    if tuple((x.rule_id, x.rule_version) for x in ordered_results) != tuple(
        (x.rule_id, x.rule_version) for x in pack.entries
    ):
        return _blocked(RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH)
    try:
        raw_aggregate = aggregate_results(ordered_results, context)
    except Exception:
        return _blocked(RuntimeEvaluationBlockingReasonCode.AGGREGATION_FAILED)
    try:
        aggregate = AggregateResult.model_validate_json(raw_aggregate.model_dump_json())
        replayed = rule_engine.aggregate_results(ordered_results, context)
    except Exception:
        return _blocked(RuntimeEvaluationBlockingReasonCode.AGGREGATE_RESULT_MISMATCH)
    if (
        aggregate != replayed
        or aggregate.evaluation_id != context.evaluation_id
        or aggregate.as_of != context.as_of
        or aggregate.total_rules != len(pack.entries)
        or aggregate.evaluated_rule_ids != tuple(x.rule_id for x in pack.entries)
    ):
        return _blocked(RuntimeEvaluationBlockingReasonCode.AGGREGATE_RESULT_MISMATCH)
    try:
        values = {
            "schema_version": "afos.runtime-evaluation-report/v1",
            "runtime_contract_version": RUNTIME_GOVERNANCE_CONTRACT_VERSION,
            "release_id": pack.release_id,
            "release_sha256": pack.release_sha256,
            "pack_id": pack.pack_id,
            "pack_version": pack.pack_version,
            "measure_id": pack.measure_id,
            "measure_version": pack.measure_version,
            "executable_catalog_sha256": pack.executable_catalog_sha256,
            "executable_rule_pack_sha256": pack.executable_rule_pack_sha256,
            "evaluation_id": context.evaluation_id,
            "as_of": context.as_of,
            "fact_set_sha256": facts_digest,
            "available_evidence_ids": available_evidence_ids,
            "evaluated_rules": tuple(
                EvaluatedRuleIdentity(
                    rule_id=x.rule_id,
                    rule_version=x.rule_version,
                    executable_rule_sha256=x.executable_rule_sha256,
                )
                for x in pack.entries
            ),
            "rule_results": ordered_results,
            "aggregate_result": aggregate,
            "governance_profile": pack.governance_profile,
            "assurance_level": pack.assurance_level,
            "approval_status": pack.approval_status,
        }
        provisional = RuntimeEvaluationReportV1.model_construct(
            **values, runtime_evaluation_report_sha256="0" * 64
        )
        report = RuntimeEvaluationReportV1(
            **values,
            runtime_evaluation_report_sha256=runtime_evaluation_report_v1_sha256(provisional),
        )
        return RuntimeEvaluationOutcomeV1(
            status=RuntimeEvaluationStatus.COMPLETED, report=report, blocking_findings=()
        )
    except Exception:
        return _blocked(RuntimeEvaluationBlockingReasonCode.REPORT_BUILD_FAILED)


def _preflight_pack(pack: object) -> None:
    if type(pack) is not ExecutableRulePackV1 or type(pack.entries) is not tuple:
        raise TypeError
    if not 1 <= len(pack.entries) <= MAX_RULES:
        raise ValueError
    for entry in pack.entries:
        if type(entry) is not ExecutableRuleEntry or type(entry.rule) is not Rule:
            raise TypeError


def _preflight_facts(facts: object) -> None:
    if type(facts) is not FactSet or type(facts.facts) is not tuple:
        raise TypeError
    if len(facts.facts) > MAX_RUNTIME_FACTS:
        raise ValueError
    observations = 0
    for fact in facts.facts:
        if type(fact) is not Fact or type(fact.observations) is not tuple:
            raise TypeError
        if any(type(item) is not Observation for item in fact.observations):
            raise TypeError
        observations += len(fact.observations)
    if observations > MAX_RUNTIME_OBSERVATIONS or observations > MAX_RUNTIME_EVIDENCE_IDS:
        raise ValueError


def _blocked(code: RuntimeEvaluationBlockingReasonCode) -> RuntimeEvaluationOutcomeV1:
    finding = RuntimeEvaluationBlockingFinding(reason_code=code, message=BLOCKING_MESSAGES[code])
    return RuntimeEvaluationOutcomeV1(
        status=RuntimeEvaluationStatus.BLOCKED,
        report=None,
        blocking_findings=(finding,),
    )
