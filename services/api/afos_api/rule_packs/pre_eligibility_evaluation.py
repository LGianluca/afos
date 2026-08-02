from __future__ import annotations

import hmac

from afos_api.rule_packs.case_intake_models import (
    CASE_INTAKE_CONTRACT_VERSION,
    CaseFactRole,
    CaseFactValueType,
    ExpectedCaseFact,
    PreEligibilityCaseSnapshot,
)
from afos_api.rule_packs.pre_eligibility_evaluation_hashes import (
    pre_eligibility_evaluation_record_sha256,
)
from afos_api.rule_packs.pre_eligibility_evaluation_models import (
    FINDING_MESSAGES,
    PRE_ELIGIBILITY_EVALUATION_CONTRACT_VERSION,
    PreEligibilityEvaluation,
    PreEligibilityEvaluationFinding,
    PreEligibilityEvaluationOutcome,
    PreEligibilityEvaluationReasonCode,
    PreEligibilityEvaluationStatus,
)
from afos_api.rule_packs.release_models import (
    RELEASE_CONTRACT_VERSION,
    ExecutableRulePack,
)
from afos_api.rule_packs.runtime_evaluation import evaluate_executable_rule_pack
from afos_api.rule_packs.runtime_evaluation_hashes import fact_set_sha256
from afos_api.rule_packs.runtime_evaluation_models import (
    RUNTIME_CONTRACT_VERSION,
    RuntimeEvaluationOutcome,
    RuntimeEvaluationStatus,
)
from afos_api.rules.models import (
    BindingLevel,
    LifecycleStatus,
    Operator,
    PredicateApplicability,
)


def evaluate_pre_eligibility_case(
    snapshot: PreEligibilityCaseSnapshot,
    executable_rule_pack: ExecutableRulePack,
) -> PreEligibilityEvaluationOutcome:
    """Bind a case snapshot to a caller-selected executable pack and evaluate it."""
    try:
        if type(snapshot) is not PreEligibilityCaseSnapshot:
            raise TypeError("unsupported snapshot")
        case = PreEligibilityCaseSnapshot.model_validate_json(snapshot.model_dump_json())
    except Exception:
        return _blocked(PreEligibilityEvaluationReasonCode.INPUT_REVALIDATION_FAILED)
    try:
        if type(executable_rule_pack) is not ExecutableRulePack:
            raise TypeError("unsupported executable pack")
        pack = ExecutableRulePack.model_validate_json(executable_rule_pack.model_dump_json())
    except Exception:
        return _blocked(PreEligibilityEvaluationReasonCode.INPUT_REVALIDATION_FAILED)

    try:
        catalog = _reconstruct_fact_catalog(pack)
    except Exception:
        return _blocked(PreEligibilityEvaluationReasonCode.RULE_CATALOG_BINDING_MISMATCH)

    findings = _cross_binding_findings(case, pack, catalog)
    if findings:
        return _blocked(*findings)

    try:
        raw_runtime = evaluate_executable_rule_pack(pack, case.facts, case.evaluation_context)
    except Exception:
        return _blocked(PreEligibilityEvaluationReasonCode.RUNTIME_EVALUATION_BLOCKED)
    try:
        if type(raw_runtime) is not RuntimeEvaluationOutcome:
            raise TypeError("unsupported runtime outcome")
        runtime = RuntimeEvaluationOutcome.model_validate_json(raw_runtime.model_dump_json())
    except Exception:
        return _blocked(PreEligibilityEvaluationReasonCode.RUNTIME_EVALUATION_MISMATCH)
    try:
        if runtime.status is RuntimeEvaluationStatus.BLOCKED:
            return _blocked(PreEligibilityEvaluationReasonCode.RUNTIME_EVALUATION_BLOCKED)
        report = runtime.report
        if report is None or not _runtime_matches(case, pack, report):
            return _blocked(PreEligibilityEvaluationReasonCode.RUNTIME_EVALUATION_MISMATCH)
    except Exception:
        return _blocked(PreEligibilityEvaluationReasonCode.RUNTIME_EVALUATION_MISMATCH)

    try:
        aggregate = report.aggregate_result
        values = {
            "schema_version": PRE_ELIGIBILITY_EVALUATION_CONTRACT_VERSION,
            "contract_version": PRE_ELIGIBILITY_EVALUATION_CONTRACT_VERSION,
            "case_id": case.case_id,
            "applicant_id": case.applicant_id,
            "project_id": case.project_id,
            "measure_id": case.measure_id,
            "measure_version": case.measure_version,
            "pack_id": pack.pack_id,
            "pack_version": pack.pack_version,
            "draft_pack_semantic_sha256": pack.draft_pack_semantic_sha256,
            "release_id": pack.release_id,
            "release_sha256": pack.release_sha256,
            "executable_rule_pack_sha256": pack.executable_rule_pack_sha256,
            "case_snapshot_sha256": case.case_snapshot_sha256,
            "as_of": case.as_of,
            "prepared_at": case.prepared_at,
            "runtime_evaluation_report": report,
            "runtime_evaluation_report_sha256": report.runtime_evaluation_report_sha256,
            "aggregate_state": aggregate.aggregate_state,
            "total_rules": aggregate.total_rules,
            "evaluated_rule_ids": aggregate.evaluated_rule_ids,
            "missing_fact_paths": case.missing_fact_paths,
        }
        digest = pre_eligibility_evaluation_record_sha256(**values)
        evaluation = PreEligibilityEvaluation(**values, pre_eligibility_evaluation_sha256=digest)
        evaluation = PreEligibilityEvaluation.model_validate_json(evaluation.model_dump_json())
        if not hmac.compare_digest(evaluation.pre_eligibility_evaluation_sha256, digest):
            raise ValueError("result digest mismatch")
        return PreEligibilityEvaluationOutcome(
            status=PreEligibilityEvaluationStatus.COMPLETED,
            evaluation=evaluation,
            blocking_findings=(),
        )
    except Exception:
        return _blocked(PreEligibilityEvaluationReasonCode.RESULT_CONSTRUCTION_FAILED)


def _reconstruct_fact_catalog(
    pack: ExecutableRulePack,
) -> tuple[ExpectedCaseFact, ...]:
    entries: list[ExpectedCaseFact] = []
    seen_rule_ids: set[str] = set()
    for item in pack.entries:
        rule = item.rule
        if item.rule_id in seen_rule_ids:
            raise ValueError("duplicate rule")
        seen_rule_ids.add(item.rule_id)
        bindings: dict[str, tuple[CaseFactValueType, set[CaseFactRole]]] = {
            rule.fact_path: (
                _required_value_type(rule.operator, rule.expected),
                {CaseFactRole.REQUIREMENT},
            )
        }
        if isinstance(rule.applicability, PredicateApplicability):
            value_type = _required_value_type(
                rule.applicability.operator, rule.applicability.expected
            )
            existing = bindings.get(rule.applicability.fact_path)
            if existing is None:
                bindings[rule.applicability.fact_path] = (
                    value_type,
                    {CaseFactRole.APPLICABILITY},
                )
            elif existing[0] is not value_type:
                raise ValueError("conflicting fact types")
            else:
                existing[1].add(CaseFactRole.APPLICABILITY)
        entries.extend(
            ExpectedCaseFact(
                rule_id=item.rule_id,
                rule_version=item.rule_version,
                fact_path=path,
                value_type=value_type,
                fact_roles=tuple(sorted(roles, key=lambda role: role.value)),
            )
            for path, (value_type, roles) in bindings.items()
        )
    ordered = tuple(
        sorted(entries, key=lambda item: (item.rule_id, item.rule_version, item.fact_path))
    )
    types_by_path: dict[str, set[CaseFactValueType]] = {}
    for entry in ordered:
        types_by_path.setdefault(entry.fact_path, set()).add(entry.value_type)
    if any(len(value_types) != 1 for value_types in types_by_path.values()):
        raise ValueError("conflicting fact types across rules")
    return ordered


def _required_value_type(operator: Operator, expected: object) -> CaseFactValueType:
    if operator is Operator.EXISTS:
        raise ValueError("fact type is not reconstructible")
    values = expected if isinstance(expected, tuple) else (expected,)
    types = {getattr(value, "type", None) for value in values}
    if len(types) != 1 or None in types:
        raise ValueError("fact type is not reconstructible")
    return CaseFactValueType(types.pop())


def _cross_binding_findings(
    case: PreEligibilityCaseSnapshot,
    pack: ExecutableRulePack,
    catalog: tuple[ExpectedCaseFact, ...],
) -> set[PreEligibilityEvaluationReasonCode]:
    findings: set[PreEligibilityEvaluationReasonCode] = set()
    if (case.pack_id, case.pack_version) != (pack.pack_id, pack.pack_version):
        findings.add(PreEligibilityEvaluationReasonCode.CASE_PACK_IDENTITY_MISMATCH)
    if (case.measure_id, case.measure_version) != (pack.measure_id, pack.measure_version):
        findings.add(PreEligibilityEvaluationReasonCode.CASE_MEASURE_BINDING_MISMATCH)
    if not hmac.compare_digest(case.pack_semantic_sha256, pack.draft_pack_semantic_sha256):
        findings.add(PreEligibilityEvaluationReasonCode.DRAFT_PROVENANCE_MISMATCH)
    if (
        case.contract_version != CASE_INTAKE_CONTRACT_VERSION
        or pack.release_contract_version != RELEASE_CONTRACT_VERSION
        or not pack.release_id
        or not pack.release_sha256
        or not pack.executable_catalog_sha256
        or not pack.executable_rule_pack_sha256
    ):
        findings.add(PreEligibilityEvaluationReasonCode.EXECUTABLE_PACK_BINDING_MISMATCH)
    periods = {(item.rule.effective_from, item.rule.effective_to) for item in pack.entries}
    expected_period = (case.pack_effective_from, case.pack_effective_to)
    if (
        periods != {expected_period}
        or case.as_of < case.pack_effective_from
        or (case.pack_effective_to is not None and case.as_of > case.pack_effective_to)
    ):
        findings.add(PreEligibilityEvaluationReasonCode.TEMPORAL_BINDING_MISMATCH)
    if any(
        item.rule.lifecycle_status is not LifecycleStatus.APPROVED
        or item.rule.binding_level is not BindingLevel.VALIDATED
        or not item.rule.is_executable
        for item in pack.entries
    ):
        findings.add(PreEligibilityEvaluationReasonCode.EXECUTABLE_PACK_BINDING_MISMATCH)
    if case.expected_fact_catalog != catalog:
        findings.add(PreEligibilityEvaluationReasonCode.FACT_CATALOG_BINDING_MISMATCH)
    expected_paths = tuple(sorted({item.fact_path for item in catalog}))
    present = tuple(sorted(fact.path for fact in case.facts.facts))
    missing = tuple(path for path in expected_paths if path not in set(present))
    if (
        set(present) - set(expected_paths)
        or case.present_fact_paths != present
        or case.missing_fact_paths != missing
        or case.evaluation_context.evaluation_id != case.case_id
        or case.evaluation_context.as_of != case.as_of
    ):
        findings.add(PreEligibilityEvaluationReasonCode.FACT_CATALOG_BINDING_MISMATCH)
    return findings


def _runtime_matches(case, pack, report) -> bool:
    aggregate = report.aggregate_result
    expected_rules = tuple(
        (item.rule_id, item.rule_version, item.executable_rule_sha256) for item in pack.entries
    )
    actual_rules = tuple(
        (item.rule_id, item.rule_version, item.executable_rule_sha256)
        for item in report.evaluated_rules
    )
    expected_evidence_ids = tuple(
        sorted(
            {
                observation.evidence.evidence_id
                for fact in case.facts.facts
                for observation in fact.observations
            }
        )
    )
    return (
        report.runtime_contract_version == RUNTIME_CONTRACT_VERSION
        and (report.pack_id, report.pack_version) == (pack.pack_id, pack.pack_version)
        and (report.measure_id, report.measure_version)
        == (pack.measure_id, pack.measure_version)
        == (case.measure_id, case.measure_version)
        and (report.release_id, report.release_sha256) == (pack.release_id, pack.release_sha256)
        and report.executable_catalog_sha256 == pack.executable_catalog_sha256
        and report.executable_rule_pack_sha256 == pack.executable_rule_pack_sha256
        and hmac.compare_digest(report.fact_set_sha256, fact_set_sha256(case.facts))
        and report.evaluation_id == case.evaluation_context.evaluation_id == case.case_id
        and report.as_of == case.evaluation_context.as_of == case.as_of
        and report.available_evidence_ids == expected_evidence_ids
        and actual_rules == expected_rules
        and aggregate.evaluated_rule_ids == tuple(item.rule_id for item in pack.entries)
        and aggregate.total_rules == len(pack.entries)
    )


def _blocked(
    *codes: PreEligibilityEvaluationReasonCode,
) -> PreEligibilityEvaluationOutcome:
    findings = tuple(
        PreEligibilityEvaluationFinding(reason_code=code, message=FINDING_MESSAGES[code])
        for code in sorted(set(codes), key=lambda item: item.value)
    )
    return PreEligibilityEvaluationOutcome(
        status=PreEligibilityEvaluationStatus.BLOCKED,
        evaluation=None,
        blocking_findings=findings,
    )
