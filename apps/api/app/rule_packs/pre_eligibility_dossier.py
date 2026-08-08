from __future__ import annotations

import hmac

from afos_api.rule_packs.case_intake_hashes import (
    case_snapshot_sha256,
    document_catalog_sha256,
)
from afos_api.rule_packs.case_intake_models import PreEligibilityCaseSnapshot
from afos_api.rule_packs.pre_eligibility_dossier_hashes import (
    deterministic_dossier_id,
    pre_eligibility_dossier_record_sha256,
)
from afos_api.rule_packs.pre_eligibility_dossier_models import (
    DOSSIER_FINDING_MESSAGES,
    MAX_DOSSIER_ACTIONS,
    MAX_DOSSIER_EVIDENCE,
    MAX_DOSSIER_RULES,
    PRE_ELIGIBILITY_DOSSIER_CONTRACT_VERSION,
    DossierAction,
    DossierActionType,
    DossierScopeAndLimitations,
    EvidenceInventoryItem,
    PreEligibilityDossier,
    PreEligibilityDossierFinding,
    PreEligibilityDossierOutcome,
    PreEligibilityDossierReasonCode,
    PreEligibilityDossierStatus,
    RequirementClassification,
    RequirementFinding,
)
from afos_api.rule_packs.pre_eligibility_evaluation import evaluate_pre_eligibility_case
from afos_api.rule_packs.pre_eligibility_evaluation_hashes import (
    pre_eligibility_evaluation_sha256,
)
from afos_api.rule_packs.pre_eligibility_evaluation_models import (
    PreEligibilityEvaluationOutcome,
    PreEligibilityEvaluationStatus,
)
from afos_api.rule_packs.release_hashes import (
    executable_rule_catalog_sha256,
    executable_rule_pack_sha256,
    executable_rule_sha256,
)
from afos_api.rule_packs.release_models import ExecutableRulePack
from afos_api.rule_packs.runtime_evaluation_hashes import (
    fact_set_sha256,
    runtime_evaluation_report_sha256,
)
from afos_api.rules.models import PredicateApplicability, RuleEvaluationStage, RuleState


def build_pre_eligibility_dossier(
    snapshot: PreEligibilityCaseSnapshot,
    executable_rule_pack: ExecutableRulePack,
    evaluation_outcome: PreEligibilityEvaluationOutcome,
) -> PreEligibilityDossierOutcome:
    """Build a faithful, deterministic projection of a completed evaluation."""
    try:
        if type(snapshot) is not PreEligibilityCaseSnapshot:
            raise TypeError("unsupported snapshot")
        case = PreEligibilityCaseSnapshot.model_validate_json(snapshot.model_dump_json())
    except Exception:
        return _blocked(PreEligibilityDossierReasonCode.INPUT_REVALIDATION_FAILED)
    observation_count = sum(len(fact.observations) for fact in case.facts.facts)
    if observation_count > MAX_DOSSIER_EVIDENCE:
        return _blocked(PreEligibilityDossierReasonCode.LIMIT_EXCEEDED)
    try:
        if type(executable_rule_pack) is not ExecutableRulePack:
            raise TypeError("unsupported executable pack")
        pack = ExecutableRulePack.model_validate_json(executable_rule_pack.model_dump_json())
    except Exception:
        return _blocked(PreEligibilityDossierReasonCode.INPUT_REVALIDATION_FAILED)
    try:
        if type(evaluation_outcome) is not PreEligibilityEvaluationOutcome:
            raise TypeError("unsupported evaluation outcome")
        if type(evaluation_outcome.blocking_findings) is not tuple:
            raise TypeError("unsupported evaluation findings")
        supplied = PreEligibilityEvaluationOutcome.model_validate_json(
            evaluation_outcome.model_dump_json()
        )
    except Exception:
        return _blocked(PreEligibilityDossierReasonCode.INPUT_REVALIDATION_FAILED)

    if supplied.status is not PreEligibilityEvaluationStatus.COMPLETED:
        return _blocked(PreEligibilityDossierReasonCode.EVALUATION_NOT_COMPLETED)

    try:
        replay = evaluate_pre_eligibility_case(case, pack)
    except Exception:
        return _blocked(PreEligibilityDossierReasonCode.REPLAY_FAILED)
    try:
        if type(replay) is not PreEligibilityEvaluationOutcome:
            raise TypeError("unsupported replay outcome")
        replayed = PreEligibilityEvaluationOutcome.model_validate_json(replay.model_dump_json())
    except Exception:
        return _blocked(PreEligibilityDossierReasonCode.REPLAY_FAILED)
    if replayed != supplied:
        return _blocked(PreEligibilityDossierReasonCode.EVALUATION_REPLAY_MISMATCH)

    evaluation = supplied.evaluation
    if evaluation is None:
        return _blocked(PreEligibilityDossierReasonCode.CROSS_BINDING_MISMATCH)
    try:
        if not _bindings_are_coherent(case, pack, evaluation):
            return _blocked(PreEligibilityDossierReasonCode.CROSS_BINDING_MISMATCH)
        if len(pack.entries) > MAX_DOSSIER_RULES:
            return _blocked(PreEligibilityDossierReasonCode.LIMIT_EXCEEDED)
        requirements = _requirements(pack, evaluation.runtime_evaluation_report.rule_results)
        evidence = _evidence_inventory(case)
        actions = _actions(requirements)
        if len(actions) > MAX_DOSSIER_ACTIONS:
            return _blocked(PreEligibilityDossierReasonCode.LIMIT_EXCEEDED)
    except Exception:
        return _blocked(PreEligibilityDossierReasonCode.CROSS_BINDING_MISMATCH)

    try:
        aggregate = evaluation.runtime_evaluation_report.aggregate_result
        values = {
            "schema_version": PRE_ELIGIBILITY_DOSSIER_CONTRACT_VERSION,
            "contract_version": PRE_ELIGIBILITY_DOSSIER_CONTRACT_VERSION,
            "dossier_id": deterministic_dossier_id(
                case_id=case.case_id,
                evaluation_sha256=evaluation.pre_eligibility_evaluation_sha256,
            ),
            "case_id": case.case_id,
            "applicant_id": case.applicant_id,
            "project_id": case.project_id,
            "evaluation_id": evaluation.runtime_evaluation_report.evaluation_id,
            "measure_id": case.measure_id,
            "measure_version": case.measure_version,
            "pack_id": pack.pack_id,
            "pack_version": pack.pack_version,
            "release_id": pack.release_id,
            "prepared_at": evaluation.prepared_at,
            "as_of": evaluation.as_of,
            "effective_from": case.pack_effective_from,
            "effective_to": case.pack_effective_to,
            "pack_semantic_sha256": case.pack_semantic_sha256,
            "draft_pack_semantic_sha256": pack.draft_pack_semantic_sha256,
            "release_sha256": pack.release_sha256,
            "executable_rule_pack_sha256": pack.executable_rule_pack_sha256,
            "fact_set_sha256": case.fact_set_sha256,
            "case_snapshot_sha256": case.case_snapshot_sha256,
            "document_catalog_sha256": case.document_catalog_sha256,
            "runtime_evaluation_sha256": evaluation.runtime_evaluation_report_sha256,
            "pre_eligibility_evaluation_sha256": evaluation.pre_eligibility_evaluation_sha256,
            "eligibility_state": evaluation.aggregate_state,
            "total_rules": len(requirements),
            "counts": aggregate.counts,
            "blocking_rule_ids": tuple(
                item.rule_id for item in requirements if item.state is RuleState.FAIL
            ),
            "requirements": requirements,
            "available_evidence_ids": (evaluation.runtime_evaluation_report.available_evidence_ids),
            "evidence_inventory": evidence,
            "actions": actions,
            "scope_and_limitations": DossierScopeAndLimitations(
                measure_id=case.measure_id,
                measure_version=case.measure_version,
                as_of=case.as_of,
                pack_version=pack.pack_version,
                missing_fact_paths=case.missing_fact_paths,
            ),
        }
        digest = pre_eligibility_dossier_record_sha256(**values)
        dossier = PreEligibilityDossier(**values, pre_eligibility_dossier_sha256=digest)
        dossier = PreEligibilityDossier.model_validate_json(dossier.model_dump_json())
        if not hmac.compare_digest(dossier.pre_eligibility_dossier_sha256, digest):
            raise ValueError("dossier digest mismatch")
        return PreEligibilityDossierOutcome(
            status=PreEligibilityDossierStatus.COMPLETED,
            dossier=dossier,
            blocking_findings=(),
        )
    except Exception:
        return _blocked(PreEligibilityDossierReasonCode.DOSSIER_CONSTRUCTION_FAILED)


def _bindings_are_coherent(case, pack, evaluation) -> bool:
    report = evaluation.runtime_evaluation_report
    expected_rules = tuple(
        (item.rule_id, item.rule_version, item.executable_rule_sha256) for item in pack.entries
    )
    actual_rules = tuple(
        (item.rule_id, item.rule_version, item.executable_rule_sha256)
        for item in report.evaluated_rules
    )
    available = tuple(
        sorted(
            observation.evidence.evidence_id
            for fact in case.facts.facts
            for observation in fact.observations
        )
    )
    result_evidence = {
        evidence_id
        for result in report.rule_results
        for evidence_id in (
            *result.used_evidence_ids,
            *result.applicability_evidence_ids,
            *result.conflicting_evidence_ids,
        )
    }
    return (
        (case.pack_id, case.pack_version) == (pack.pack_id, pack.pack_version)
        and evaluation.applicant_id == case.applicant_id
        and evaluation.project_id == case.project_id
        and hmac.compare_digest(evaluation.case_snapshot_sha256, case.case_snapshot_sha256)
        and evaluation.release_id == pack.release_id
        and (evaluation.case_id, report.evaluation_id, case.evaluation_context.evaluation_id)
        == (case.case_id, case.case_id, case.case_id)
        and evaluation.as_of == report.as_of == case.evaluation_context.as_of == case.as_of
        and evaluation.prepared_at == case.prepared_at
        and evaluation.missing_fact_paths == case.missing_fact_paths
        and (evaluation.pack_id, evaluation.pack_version) == (pack.pack_id, pack.pack_version)
        and (report.pack_id, report.pack_version) == (pack.pack_id, pack.pack_version)
        and (case.measure_id, case.measure_version)
        == (pack.measure_id, pack.measure_version)
        == (evaluation.measure_id, evaluation.measure_version)
        == (report.measure_id, report.measure_version)
        and hmac.compare_digest(case.pack_semantic_sha256, pack.draft_pack_semantic_sha256)
        and hmac.compare_digest(
            evaluation.draft_pack_semantic_sha256, pack.draft_pack_semantic_sha256
        )
        and hmac.compare_digest(evaluation.release_sha256, pack.release_sha256)
        and hmac.compare_digest(report.release_sha256, pack.release_sha256)
        and hmac.compare_digest(
            evaluation.executable_rule_pack_sha256, pack.executable_rule_pack_sha256
        )
        and hmac.compare_digest(
            report.executable_rule_pack_sha256, pack.executable_rule_pack_sha256
        )
        and hmac.compare_digest(case_snapshot_sha256(case), case.case_snapshot_sha256)
        and hmac.compare_digest(
            document_catalog_sha256(case.document_catalog),
            case.document_catalog_sha256,
        )
        and hmac.compare_digest(fact_set_sha256(case.facts), case.fact_set_sha256)
        and hmac.compare_digest(report.fact_set_sha256, case.fact_set_sha256)
        and hmac.compare_digest(
            runtime_evaluation_report_sha256(report), report.runtime_evaluation_report_sha256
        )
        and hmac.compare_digest(
            pre_eligibility_evaluation_sha256(evaluation),
            evaluation.pre_eligibility_evaluation_sha256,
        )
        and hmac.compare_digest(
            executable_rule_catalog_sha256(pack.entries), pack.executable_catalog_sha256
        )
        and hmac.compare_digest(executable_rule_pack_sha256(pack), pack.executable_rule_pack_sha256)
        and all(
            hmac.compare_digest(executable_rule_sha256(item), item.executable_rule_sha256)
            for item in pack.entries
        )
        and actual_rules == expected_rules
        and report.rule_results
        == tuple(sorted(report.rule_results, key=lambda item: (item.rule_id, item.rule_version)))
        and report.available_evidence_ids == available
        and result_evidence.issubset(set(available))
        and evaluation.aggregate_state is report.aggregate_result.aggregate_state
        and evaluation.total_rules == report.aggregate_result.total_rules == len(pack.entries)
        and evaluation.evaluated_rule_ids == tuple(item.rule_id for item in pack.entries)
        and all(
            (item.rule.effective_from, item.rule.effective_to)
            == (case.pack_effective_from, case.pack_effective_to)
            for item in pack.entries
        )
    )


def _requirements(pack, results) -> tuple[RequirementFinding, ...]:
    by_key = {(item.rule_id, item.rule_version): item for item in results}
    findings = []
    classifications = {
        RuleState.PASS: RequirementClassification.SATISFIED,
        RuleState.FAIL: RequirementClassification.NOT_SATISFIED,
        RuleState.UNKNOWN: RequirementClassification.INFORMATION_REQUIRED,
        RuleState.CONFLICT: RequirementClassification.CONFLICT_REQUIRES_REVIEW,
        RuleState.NOT_APPLICABLE: RequirementClassification.NOT_APPLICABLE,
    }
    for entry in pack.entries:
        result = by_key[(entry.rule_id, entry.rule_version)]
        fact_path = entry.rule.fact_path
        if result.evaluation_stage is RuleEvaluationStage.APPLICABILITY and isinstance(
            entry.rule.applicability, PredicateApplicability
        ):
            fact_path = entry.rule.applicability.fact_path
        if result.normative_references != entry.rule.normative_references:
            raise ValueError("normative reference binding mismatch")
        findings.append(
            RequirementFinding(
                rule_id=entry.rule_id,
                rule_version=entry.rule_version,
                executable_rule_sha256=entry.executable_rule_sha256,
                title=entry.rule.title,
                fact_path=fact_path,
                state=result.state,
                evaluation_stage=result.evaluation_stage,
                reason_code=result.reason_code,
                message=result.message,
                normative_references=result.normative_references,
                used_evidence_ids=result.used_evidence_ids,
                applicability_evidence_ids=result.applicability_evidence_ids,
                conflicting_evidence_ids=result.conflicting_evidence_ids,
                operational_classification=classifications[result.state],
            )
        )
    return tuple(findings)


def _evidence_inventory(case) -> tuple[EvidenceInventoryItem, ...]:
    items = tuple(
        EvidenceInventoryItem(
            evidence_id=observation.evidence.evidence_id,
            fact_path=fact.path,
            source_type=observation.evidence.source_type,
            document_id=observation.evidence.document_id,
            document_version=observation.evidence.document_version,
            extraction_method=observation.evidence.extraction_method,
        )
        for fact in case.facts.facts
        for observation in fact.observations
    )
    return tuple(sorted(items, key=lambda item: (item.evidence_id, item.fact_path)))


def _actions(requirements) -> tuple[DossierAction, ...]:
    action_types = {
        RequirementClassification.NOT_SATISFIED: DossierActionType.VERIFY_UNSATISFIED_REQUIREMENT,
        RequirementClassification.INFORMATION_REQUIRED: (
            DossierActionType.ACQUIRE_MISSING_INFORMATION
        ),
        RequirementClassification.CONFLICT_REQUIRES_REVIEW: (
            DossierActionType.RESOLVE_CONFLICTING_EVIDENCE
        ),
    }
    return tuple(
        DossierAction(
            action_type=action_types[item.operational_classification],
            rule_id=item.rule_id,
            fact_path=item.fact_path,
        )
        for item in requirements
        if item.operational_classification in action_types
    )


def _blocked(*codes: PreEligibilityDossierReasonCode) -> PreEligibilityDossierOutcome:
    findings = tuple(
        PreEligibilityDossierFinding(reason_code=code, message=DOSSIER_FINDING_MESSAGES[code])
        for code in sorted(set(codes), key=lambda item: item.value)
    )
    return PreEligibilityDossierOutcome(
        status=PreEligibilityDossierStatus.BLOCKED,
        dossier=None,
        blocking_findings=findings,
    )
