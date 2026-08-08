from __future__ import annotations

from datetime import date

from rule_pack_builders import (
    completed_governed_approval_record,
    completed_governed_publication_release,
    completed_policy_evaluation,
    completed_test_report,
    prepared_candidate,
    runtime_fact_set,
    valid_publication_policy,
)

from afos_api.rule_packs.approval_governance_models import (
    ApprovalRecordV1Status,
    AssuranceLevel,
    GovernanceProfile,
)
from afos_api.rule_packs.case_intake_hashes import (
    case_snapshot_record_sha256,
    document_catalog_sha256,
)
from afos_api.rule_packs.case_intake_models import (
    CASE_INTAKE_CONTRACT_VERSION,
    CaseFactRole,
    CaseFactValueType,
    ExpectedCaseFact,
    PreEligibilityCaseSnapshot,
)
from afos_api.rule_packs.pre_eligibility_governance import (
    PreEligibilityDossierV1,
    PreEligibilityEvaluationV1,
    build_pre_eligibility_dossier_v1,
    evaluate_pre_eligibility_case_v1,
    render_pre_eligibility_dossier_markdown_v1,
)
from afos_api.rule_packs.release_governance_hashes import executable_rule_pack_v1_sha256
from afos_api.rule_packs.release_governance_models import ExecutableRulePackV1
from afos_api.rule_packs.runtime_evaluation_hashes import fact_set_sha256
from afos_api.rules.models import EvaluationContext, PredicateApplicability


def governed_inputs(tmp_path):
    candidate = prepared_candidate(tmp_path / "pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    policy_evaluation = completed_policy_evaluation(candidate, report, policy)
    approval = completed_governed_approval_record(candidate, report, policy, policy_evaluation)
    _, pack = completed_governed_publication_release(
        candidate, report, policy, policy_evaluation, approval
    )
    facts = runtime_fact_set()
    catalog = []
    for entry in pack.entries:
        roles = {entry.rule.fact_path: {CaseFactRole.REQUIREMENT}}
        if isinstance(entry.rule.applicability, PredicateApplicability):
            roles.setdefault(entry.rule.applicability.fact_path, set()).add(
                CaseFactRole.APPLICABILITY
            )
        for path, fact_roles in roles.items():
            catalog.append(
                ExpectedCaseFact(
                    rule_id=entry.rule_id,
                    rule_version=entry.rule_version,
                    fact_path=path,
                    value_type=CaseFactValueType.STRING,
                    fact_roles=tuple(sorted(fact_roles, key=lambda x: x.value)),
                )
            )
    expected = tuple(sorted(catalog, key=lambda x: (x.rule_id, x.rule_version, x.fact_path)))
    context = EvaluationContext(evaluation_id="case-governed-001", as_of=date(2026, 7, 31))
    values = {
        "schema_version": "afos.pre-eligibility-case-snapshot/v0",
        "contract_version": CASE_INTAKE_CONTRACT_VERSION,
        "case_id": "case-governed-001",
        "applicant_id": "applicant-001",
        "project_id": "project-001",
        "measure_id": pack.measure_id,
        "measure_version": pack.measure_version,
        "pack_id": pack.pack_id,
        "pack_version": pack.pack_version,
        "pack_semantic_sha256": pack.draft_pack_semantic_sha256,
        "pack_effective_from": pack.entries[0].rule.effective_from,
        "pack_effective_to": pack.entries[0].rule.effective_to,
        "as_of": context.as_of,
        "prepared_at": "2026-07-31T10:00:00Z",
        "prepared_by": "preparer-001",
        "document_catalog": (),
        "facts": facts,
        "evaluation_context": context,
        "expected_fact_catalog": expected,
        "present_fact_paths": tuple(x.path for x in facts.facts),
        "missing_fact_paths": (),
        "document_catalog_sha256": document_catalog_sha256(()),
        "fact_set_sha256": fact_set_sha256(facts),
    }
    case = PreEligibilityCaseSnapshot(
        **values, case_snapshot_sha256=case_snapshot_record_sha256(**values)
    )
    return case, pack


def test_evaluation_dossier_and_markdown_expose_assurance(tmp_path) -> None:
    case, pack = governed_inputs(tmp_path)
    evaluation_outcome = evaluate_pre_eligibility_case_v1(case, pack)
    assert evaluation_outcome.evaluation is not None
    evaluation = evaluation_outcome.evaluation
    assert evaluation.assurance_level is AssuranceLevel.HUMAN_CONFIRMED
    assert (
        PreEligibilityEvaluationV1.model_validate_json(evaluation.model_dump_json()) == evaluation
    )
    dossier_outcome = build_pre_eligibility_dossier_v1(case, pack, evaluation_outcome)
    assert dossier_outcome.dossier is not None
    dossier = dossier_outcome.dossier
    assert PreEligibilityDossierV1.model_validate_json(dossier.model_dump_json()) == dossier
    markdown = render_pre_eligibility_dossier_markdown_v1(dossier)
    assert "HUMAN_CONFIRMED" in markdown
    assert "SINGLE_ACCOUNTABLE_PUBLISHER" in markdown


def test_v1_evaluation_rejects_v0_pack(tmp_path) -> None:
    case, _ = governed_inputs(tmp_path)
    from rule_pack_builders import executable_rule_pack

    outcome = evaluate_pre_eligibility_case_v1(case, executable_rule_pack())
    assert outcome.evaluation is None


def test_dossier_rejects_provisional_and_preserves_dual_assurance(tmp_path) -> None:
    case, human_pack = governed_inputs(tmp_path)

    def reclassified(profile, assurance, status):
        values = {
            name: getattr(human_pack, name)
            for name in ExecutableRulePackV1.model_fields
            if name != "executable_rule_pack_sha256"
        }
        values.update(
            {
                "governance_profile": profile,
                "assurance_level": assurance,
                "approval_status": status,
            }
        )
        provisional = ExecutableRulePackV1.model_construct(
            **values, executable_rule_pack_sha256="0" * 64
        )
        return ExecutableRulePackV1(
            **values,
            executable_rule_pack_sha256=executable_rule_pack_v1_sha256(provisional),
        )

    provisional_pack = reclassified(
        GovernanceProfile.AUTOMATED_PROVISIONAL,
        AssuranceLevel.PROVISIONAL,
        ApprovalRecordV1Status.PROVISIONAL,
    )
    provisional_evaluation = evaluate_pre_eligibility_case_v1(case, provisional_pack)
    assert provisional_evaluation.evaluation is not None
    blocked = build_pre_eligibility_dossier_v1(
        case, provisional_pack, provisional_evaluation
    )
    assert blocked.dossier is None

    dual_pack = reclassified(
        GovernanceProfile.DUAL_HUMAN_REVIEW,
        AssuranceLevel.DUAL_REVIEWED,
        ApprovalRecordV1Status.APPROVED,
    )
    human_evaluation = evaluate_pre_eligibility_case_v1(case, human_pack)
    dual_evaluation = evaluate_pre_eligibility_case_v1(case, dual_pack)
    human_dossier = build_pre_eligibility_dossier_v1(
        case, human_pack, human_evaluation
    ).dossier
    dual_dossier = build_pre_eligibility_dossier_v1(
        case, dual_pack, dual_evaluation
    ).dossier
    assert human_dossier is not None and dual_dossier is not None
    assert dual_dossier.assurance_level is AssuranceLevel.DUAL_REVIEWED
    assert dual_dossier.dossier_id != human_dossier.dossier_id
    assert (
        dual_dossier.pre_eligibility_dossier_sha256
        != human_dossier.pre_eligibility_dossier_sha256
    )
    assert render_pre_eligibility_dossier_markdown_v1(
        dual_dossier
    ) != render_pre_eligibility_dossier_markdown_v1(human_dossier)
