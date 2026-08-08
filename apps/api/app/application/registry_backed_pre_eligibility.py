from __future__ import annotations

from afos_api.application.pre_eligibility import execute_pre_eligibility_workflow
from afos_api.application.pre_eligibility_models import (
    MAX_WORKFLOW_FINDINGS,
    PreEligibilityWorkflowFinding,
    PreEligibilityWorkflowOutcome,
    PreEligibilityWorkflowStatus,
)
from afos_api.application.registry_backed_pre_eligibility_models import (
    REGISTRY_BACKED_FINDING_MESSAGES,
    RegistryBackedPreEligibilityFinding,
    RegistryBackedPreEligibilityOutcome,
    RegistryBackedPreEligibilityReasonCode,
    RegistryBackedPreEligibilityStatus,
)
from afos_api.rule_packs.case_intake_models import (
    MAX_CASE_DOCUMENTS,
    MAX_CASE_EVIDENCE_IDS,
    MAX_CASE_FACT_BINDINGS,
    MAX_CASE_FACT_PATHS,
    MAX_CASE_OBSERVATIONS,
    CaseDocument,
    ExpectedCaseFact,
    PreEligibilityCaseSnapshot,
)
from afos_api.rule_packs.pre_eligibility_dossier_models import PreEligibilityDossier
from afos_api.rule_packs.pre_eligibility_evaluation_models import PreEligibilityEvaluation
from afos_api.rule_packs.release_models import (
    MAX_RULES,
    ExecutableRuleEntry,
    ExecutableRulePack,
    RuleLifecycleTransition,
    RulePackRelease,
)
from afos_api.rule_packs.release_registry import resolve_executable_rule_pack
from afos_api.rule_packs.release_registry_models import (
    MAX_REGISTRY_ENTRIES,
    MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES,
    MAX_RESOLUTION_FINDINGS,
    RulePackReleaseActivationStatus,
    RulePackReleaseNotFoundRecordV0,
    RulePackReleaseRegistryEntryV0,
    RulePackReleaseRegistryV0,
    RulePackReleaseResolutionBlockingFinding,
    RulePackReleaseResolutionOutcome,
    RulePackReleaseResolutionRecordV0,
    RulePackReleaseResolutionRequestV0,
    RulePackReleaseResolutionStatus,
)
from afos_api.rules.models import EvaluationContext, Fact, FactSet, Observation


def execute_registry_backed_pre_eligibility_workflow(
    snapshot: PreEligibilityCaseSnapshot,
    registry: RulePackReleaseRegistryV0,
) -> RegistryBackedPreEligibilityOutcome:
    """Resolve a server-controlled pack, then execute the existing workflow once."""
    try:
        _preflight_snapshot(snapshot)
        _preflight_registry(registry)
        case = PreEligibilityCaseSnapshot.model_validate_json(
            PreEligibilityCaseSnapshot.model_dump_json(snapshot)
        )
        release_registry = RulePackReleaseRegistryV0.model_validate_json(
            RulePackReleaseRegistryV0.model_dump_json(registry)
        )
        request = RulePackReleaseResolutionRequestV0(
            measure_id=case.measure_id,
            measure_version=case.measure_version,
            evaluation_context=case.evaluation_context,
        )
        request = RulePackReleaseResolutionRequestV0.model_validate_json(
            RulePackReleaseResolutionRequestV0.model_dump_json(request)
        )
    except Exception:
        return _blocked(RegistryBackedPreEligibilityReasonCode.INPUT_REVALIDATION_FAILED)

    try:
        raw_resolution = resolve_executable_rule_pack(release_registry, request)
        _preflight_resolution_outcome(raw_resolution)
        resolution = RulePackReleaseResolutionOutcome.model_validate_json(
            RulePackReleaseResolutionOutcome.model_dump_json(raw_resolution)
        )
    except Exception:
        return _blocked(
            RegistryBackedPreEligibilityReasonCode.RESOLUTION_OUTCOME_INCOHERENT
        )

    try:
        has_global_overlap, applicable_entries = _registry_resolution_semantics(
            release_registry, request
        )
    except Exception:
        return _blocked(
            RegistryBackedPreEligibilityReasonCode.RESOLUTION_OUTCOME_INCOHERENT
        )

    if has_global_overlap:
        if resolution.status is RulePackReleaseResolutionStatus.BLOCKED:
            return _blocked(RegistryBackedPreEligibilityReasonCode.RESOLUTION_BLOCKED)
        return _blocked(
            RegistryBackedPreEligibilityReasonCode.RESOLUTION_OUTCOME_INCOHERENT
        )
    if resolution.status is RulePackReleaseResolutionStatus.BLOCKED:
        return _blocked(RegistryBackedPreEligibilityReasonCode.RESOLUTION_BLOCKED)
    if resolution.status is RulePackReleaseResolutionStatus.NOT_FOUND:
        if applicable_entries:
            return _blocked(
                RegistryBackedPreEligibilityReasonCode.RESOLUTION_OUTCOME_INCOHERENT
            )
        return _not_found(case, release_registry, request, resolution)
    if resolution.status is not RulePackReleaseResolutionStatus.RESOLVED:
        return _blocked(
            RegistryBackedPreEligibilityReasonCode.RESOLUTION_OUTCOME_INCOHERENT
        )
    if len(applicable_entries) != 1:
        return _blocked(
            RegistryBackedPreEligibilityReasonCode.RESOLUTION_OUTCOME_INCOHERENT
        )

    try:
        record = RulePackReleaseResolutionRecordV0.model_validate_json(
            RulePackReleaseResolutionRecordV0.model_dump_json(resolution.resolution_record)
        )
        pack = ExecutableRulePack.model_validate_json(
            ExecutableRulePack.model_dump_json(resolution.executable_rule_pack)
        )
        if not _resolved_bindings_match(
            case,
            release_registry,
            request,
            applicable_entries[0],
            record,
            pack,
        ):
            raise ValueError("resolved binding mismatch")
    except Exception:
        return _blocked(RegistryBackedPreEligibilityReasonCode.CROSS_BINDING_MISMATCH)

    try:
        raw_workflow = execute_pre_eligibility_workflow(case, pack)
        if type(raw_workflow) is not PreEligibilityWorkflowOutcome:
            raise TypeError("unsupported workflow outcome")
        if (
            type(raw_workflow.blocking_findings) is not tuple
            or len(raw_workflow.blocking_findings) > MAX_WORKFLOW_FINDINGS
            or any(
                type(item) is not PreEligibilityWorkflowFinding
                for item in raw_workflow.blocking_findings
            )
        ):
            raise TypeError("unsupported workflow findings")
        if raw_workflow.evaluation is not None and type(
            raw_workflow.evaluation
        ) is not PreEligibilityEvaluation:
            raise TypeError("unsupported workflow evaluation")
        if raw_workflow.dossier is not None and type(
            raw_workflow.dossier
        ) is not PreEligibilityDossier:
            raise TypeError("unsupported workflow dossier")
        if raw_workflow.markdown is not None and type(raw_workflow.markdown) is not str:
            raise TypeError("unsupported workflow markdown")
        workflow = PreEligibilityWorkflowOutcome.model_validate_json(
            PreEligibilityWorkflowOutcome.model_dump_json(raw_workflow)
        )
    except Exception:
        return _blocked(RegistryBackedPreEligibilityReasonCode.WORKFLOW_BLOCKED)
    if workflow.status is not PreEligibilityWorkflowStatus.COMPLETED:
        return _blocked(RegistryBackedPreEligibilityReasonCode.WORKFLOW_BLOCKED)

    try:
        outcome = RegistryBackedPreEligibilityOutcome(
            status=RegistryBackedPreEligibilityStatus.COMPLETED,
            resolution_record=record,
            not_found_record=None,
            evaluation=workflow.evaluation,
            dossier=workflow.dossier,
            markdown=workflow.markdown,
            blocking_findings=(),
        )
        return RegistryBackedPreEligibilityOutcome.model_validate_json(
            RegistryBackedPreEligibilityOutcome.model_dump_json(outcome)
        )
    except Exception:
        return _blocked(RegistryBackedPreEligibilityReasonCode.RESULT_CONSTRUCTION_FAILED)


def _preflight_snapshot(snapshot: PreEligibilityCaseSnapshot) -> None:
    if type(snapshot) is not PreEligibilityCaseSnapshot:
        raise TypeError("unsupported snapshot")
    if type(snapshot.evaluation_context) is not EvaluationContext:
        raise TypeError("unsupported evaluation context")
    collections = (
        (snapshot.document_catalog, MAX_CASE_DOCUMENTS, CaseDocument),
        (snapshot.expected_fact_catalog, MAX_CASE_FACT_BINDINGS, ExpectedCaseFact),
        (snapshot.present_fact_paths, MAX_CASE_FACT_PATHS, str),
        (snapshot.missing_fact_paths, MAX_CASE_FACT_PATHS, str),
    )
    for values, limit, item_type in collections:
        if type(values) is not tuple or len(values) > limit:
            raise TypeError("unsupported snapshot collection")
        if any(type(item) is not item_type for item in values):
            raise TypeError("unsupported snapshot item")
    facts = snapshot.facts
    if type(facts) is not FactSet or type(facts.facts) is not tuple:
        raise TypeError("unsupported fact set")
    if len(facts.facts) > MAX_CASE_FACT_PATHS or any(
        type(fact) is not Fact or type(fact.observations) is not tuple
        for fact in facts.facts
    ):
        raise TypeError("unsupported facts")
    if any(
        type(observation) is not Observation
        for fact in facts.facts
        for observation in fact.observations
    ):
        raise TypeError("unsupported observations")
    if sum(len(fact.observations) for fact in facts.facts) > min(
        MAX_CASE_OBSERVATIONS, MAX_CASE_EVIDENCE_IDS
    ):
        raise ValueError("snapshot observation limit exceeded")


def _preflight_registry(registry: RulePackReleaseRegistryV0) -> None:
    if type(registry) is not RulePackReleaseRegistryV0:
        raise TypeError("unsupported registry")
    entries = registry.entries
    if type(entries) is not tuple or len(entries) > MAX_REGISTRY_ENTRIES:
        raise TypeError("unsupported registry entries")
    total_rules = 0
    for entry in entries:
        if type(entry) is not RulePackReleaseRegistryEntryV0:
            raise TypeError("unsupported registry entry")
        release = entry.rule_pack_release
        pack = entry.executable_rule_pack
        if type(release) is not RulePackRelease or type(pack) is not ExecutableRulePack:
            raise TypeError("unsupported registry artifacts")
        if type(release.transitions) is not tuple or type(pack.entries) is not tuple:
            raise TypeError("unsupported registry artifact collections")
        if len(release.transitions) != len(pack.entries):
            raise ValueError("registry artifact rule counts do not match")
        if any(type(item) is not RuleLifecycleTransition for item in release.transitions):
            raise TypeError("unsupported release transition")
        if any(type(item) is not ExecutableRuleEntry for item in pack.entries):
            raise TypeError("unsupported executable entry")
        total_rules += len(pack.entries)
        if total_rules > MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES:
            raise ValueError("registry rule limit exceeded")


def _preflight_resolution_outcome(outcome: object) -> None:
    if type(outcome) is not RulePackReleaseResolutionOutcome:
        raise TypeError("unsupported resolution outcome")
    if (
        type(outcome.blocking_findings) is not tuple
        or len(outcome.blocking_findings) > MAX_RESOLUTION_FINDINGS
        or any(
            type(item) is not RulePackReleaseResolutionBlockingFinding
            for item in outcome.blocking_findings
        )
    ):
        raise TypeError("unsupported resolution findings")
    if outcome.executable_rule_pack is not None and type(
        outcome.executable_rule_pack
    ) is not ExecutableRulePack:
        raise TypeError("unsupported resolved pack")
    if outcome.executable_rule_pack is not None:
        entries = outcome.executable_rule_pack.entries
        if (
            type(entries) is not tuple
            or len(entries) > MAX_RULES
            or any(type(item) is not ExecutableRuleEntry for item in entries)
        ):
            raise TypeError("unsupported resolved pack entries")
    if outcome.resolution_record is not None and type(
        outcome.resolution_record
    ) is not RulePackReleaseResolutionRecordV0:
        raise TypeError("unsupported resolution record")
    if outcome.not_found_record is not None and type(
        outcome.not_found_record
    ) is not RulePackReleaseNotFoundRecordV0:
        raise TypeError("unsupported not-found record")


def _registry_resolution_semantics(
    registry: RulePackReleaseRegistryV0,
    request: RulePackReleaseResolutionRequestV0,
) -> tuple[bool, tuple[RulePackReleaseRegistryEntryV0, ...]]:
    """Reconstruct bounded applicability and global overlap independently."""
    entries = registry.entries
    if type(entries) is not tuple or len(entries) > MAX_REGISTRY_ENTRIES:
        raise TypeError("unsupported registry entries")
    if any(type(entry) is not RulePackReleaseRegistryEntryV0 for entry in entries):
        raise TypeError("unsupported registry entry")
    as_of = request.evaluation_context.as_of
    applicable = tuple(
        entry
        for entry in entries
        if entry.activation_status is RulePackReleaseActivationStatus.ACTIVE
        and entry.measure_id == request.measure_id
        and entry.measure_version == request.measure_version
        and entry.active_from <= as_of <= entry.active_to
    )
    active = tuple(
        entry
        for entry in entries
        if entry.activation_status is RulePackReleaseActivationStatus.ACTIVE
    )
    has_global_overlap = any(
        left.measure_id == right.measure_id
        and left.measure_version == right.measure_version
        and left.active_from <= right.active_to
        and right.active_from <= left.active_to
        for index, left in enumerate(active)
        for right in active[index + 1 :]
    )
    return has_global_overlap, applicable


def _resolved_bindings_match(
    snapshot: PreEligibilityCaseSnapshot,
    registry: RulePackReleaseRegistryV0,
    request: RulePackReleaseResolutionRequestV0,
    applicable_entry: RulePackReleaseRegistryEntryV0,
    record: RulePackReleaseResolutionRecordV0,
    pack: ExecutableRulePack,
) -> bool:
    if request != RulePackReleaseResolutionRequestV0(
        measure_id=snapshot.measure_id,
        measure_version=snapshot.measure_version,
        evaluation_context=snapshot.evaluation_context,
    ):
        return False
    snapshot_binding = (
        snapshot.measure_id,
        snapshot.measure_version,
        snapshot.evaluation_context.evaluation_id,
        snapshot.evaluation_context.as_of,
        snapshot.pack_id,
        snapshot.pack_version,
        snapshot.pack_semantic_sha256,
    )
    record_binding = (
        record.measure_id,
        record.measure_version,
        record.evaluation_id,
        record.as_of,
        record.pack_id,
        record.pack_version,
        record.draft_pack_semantic_sha256,
    )
    pack_binding = (
        pack.measure_id,
        pack.measure_version,
        record.evaluation_id,
        record.as_of,
        pack.pack_id,
        pack.pack_version,
        pack.draft_pack_semantic_sha256,
    )
    if snapshot_binding != record_binding or record_binding != pack_binding:
        return False
    if (record.registry_id, record.registry_sha256) != (
        registry.registry_id,
        registry.registry_sha256,
    ):
        return False
    if applicable_entry not in registry.entries:
        return False
    return (
        record.registry_entry_id,
        record.registry_entry_sha256,
        record.release_id,
        record.release_sha256,
        record.executable_rule_pack_sha256,
        record.pack_id,
        record.pack_version,
        record.draft_pack_semantic_sha256,
    ) == (
        applicable_entry.registry_entry_id,
        applicable_entry.registry_entry_sha256,
        applicable_entry.release_id,
        applicable_entry.release_sha256,
        applicable_entry.executable_rule_pack_sha256,
        applicable_entry.pack_id,
        applicable_entry.pack_version,
        applicable_entry.draft_pack_semantic_sha256,
    ) == (
        record.registry_entry_id,
        record.registry_entry_sha256,
        pack.release_id,
        pack.release_sha256,
        pack.executable_rule_pack_sha256,
        pack.pack_id,
        pack.pack_version,
        pack.draft_pack_semantic_sha256,
    )


def _not_found(
    snapshot: PreEligibilityCaseSnapshot,
    registry: RulePackReleaseRegistryV0,
    request: RulePackReleaseResolutionRequestV0,
    resolution: RulePackReleaseResolutionOutcome,
) -> RegistryBackedPreEligibilityOutcome:
    try:
        record = RulePackReleaseNotFoundRecordV0.model_validate_json(
            RulePackReleaseNotFoundRecordV0.model_dump_json(resolution.not_found_record)
        )
        if (
            record.registry_id,
            record.registry_sha256,
            record.measure_id,
            record.measure_version,
            record.evaluation_id,
            record.as_of,
        ) != (
            registry.registry_id,
            registry.registry_sha256,
            snapshot.measure_id,
            snapshot.measure_version,
            snapshot.evaluation_context.evaluation_id,
            snapshot.evaluation_context.as_of,
        ) or (
            request.measure_id,
            request.measure_version,
            request.evaluation_context,
        ) != (
            snapshot.measure_id,
            snapshot.measure_version,
            snapshot.evaluation_context,
        ):
            raise ValueError("not-found binding mismatch")
        outcome = RegistryBackedPreEligibilityOutcome(
            status=RegistryBackedPreEligibilityStatus.NOT_FOUND,
            resolution_record=None,
            not_found_record=record,
            evaluation=None,
            dossier=None,
            markdown=None,
            blocking_findings=(),
        )
        return RegistryBackedPreEligibilityOutcome.model_validate_json(
            RegistryBackedPreEligibilityOutcome.model_dump_json(outcome)
        )
    except Exception:
        return _blocked(
            RegistryBackedPreEligibilityReasonCode.RESOLUTION_OUTCOME_INCOHERENT
        )


def _blocked(
    reason_code: RegistryBackedPreEligibilityReasonCode,
) -> RegistryBackedPreEligibilityOutcome:
    finding = RegistryBackedPreEligibilityFinding(
        reason_code=reason_code,
        message=REGISTRY_BACKED_FINDING_MESSAGES[reason_code],
    )
    return RegistryBackedPreEligibilityOutcome(
        status=RegistryBackedPreEligibilityStatus.BLOCKED,
        resolution_record=None,
        not_found_record=None,
        evaluation=None,
        dossier=None,
        markdown=None,
        blocking_findings=(finding,),
    )
