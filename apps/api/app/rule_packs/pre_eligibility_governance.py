from __future__ import annotations

import hashlib
import hmac
from typing import Literal

from pydantic import model_validator

from afos_api.rule_packs.approval_governance_models import (
    ApprovalRecordV1Status,
    AssuranceLevel,
    GovernanceProfile,
    assurance_satisfies,
)
from afos_api.rule_packs.canonical import canonicalize_semantic_projection
from afos_api.rule_packs.case_intake_models import PreEligibilityCaseSnapshot
from afos_api.rule_packs.pre_eligibility_dossier import _actions, _evidence_inventory, _requirements
from afos_api.rule_packs.pre_eligibility_dossier_hashes import (
    deterministic_dossier_id,
    pre_eligibility_dossier_projection,
    pre_eligibility_dossier_record_sha256,
)
from afos_api.rule_packs.pre_eligibility_dossier_markdown import (
    render_pre_eligibility_dossier_markdown,
)
from afos_api.rule_packs.pre_eligibility_dossier_models import (
    DossierScopeAndLimitations,
    PreEligibilityDossier,
    PreEligibilityDossierModel,
    PreEligibilityDossierStatus,
)
from afos_api.rule_packs.pre_eligibility_evaluation_hashes import (
    pre_eligibility_evaluation_record_projection,
)
from afos_api.rule_packs.pre_eligibility_evaluation_models import (
    PreEligibilityEvaluation,
    PreEligibilityEvaluationModel,
    PreEligibilityEvaluationStatus,
)
from afos_api.rule_packs.release_governance_models import ExecutableRulePackV1
from afos_api.rule_packs.runtime_evaluation_governance import (
    RuntimeEvaluationReportV1,
    evaluate_executable_rule_pack_v1,
)
from afos_api.rule_packs.runtime_evaluation_models import RuntimeEvaluationStatus
from afos_api.rules.models import RuleState

EVALUATION_GOVERNANCE_VERSION = "afos.pre-eligibility-evaluation/v1"
DOSSIER_GOVERNANCE_VERSION = "afos.pre-eligibility-dossier/v1"


class PreEligibilityEvaluationV1(PreEligibilityEvaluation):
    schema_version: Literal[EVALUATION_GOVERNANCE_VERSION] = EVALUATION_GOVERNANCE_VERSION
    contract_version: Literal[EVALUATION_GOVERNANCE_VERSION] = EVALUATION_GOVERNANCE_VERSION
    runtime_evaluation_report: RuntimeEvaluationReportV1
    governance_profile: GovernanceProfile
    assurance_level: AssuranceLevel
    approval_status: ApprovalRecordV1Status

    @model_validator(mode="after")
    def validate_governance(self):
        report = self.runtime_evaluation_report
        if (self.governance_profile, self.assurance_level, self.approval_status) != (
            report.governance_profile,
            report.assurance_level,
            report.approval_status,
        ) or not hmac.compare_digest(
            pre_eligibility_evaluation_v1_sha256(self), self.pre_eligibility_evaluation_sha256
        ):
            raise ValueError("governed evaluation binding mismatch")
        return self


class PreEligibilityEvaluationOutcomeV1(PreEligibilityEvaluationModel):
    schema_version: Literal["afos.pre-eligibility-evaluation-outcome/v1"] = (
        "afos.pre-eligibility-evaluation-outcome/v1"
    )
    status: PreEligibilityEvaluationStatus
    evaluation: PreEligibilityEvaluationV1 | None
    blocking_reason: Literal["GOVERNED_EVALUATION_BLOCKED"] | None

    @model_validator(mode="after")
    def validate_state(self):
        expected = {
            PreEligibilityEvaluationStatus.COMPLETED: (True, False),
            PreEligibilityEvaluationStatus.BLOCKED: (False, True),
        }[self.status]
        if (self.evaluation is not None, self.blocking_reason is not None) != expected:
            raise ValueError("governed evaluation outcome contains partial artifacts")
        return self


def pre_eligibility_evaluation_v1_sha256(value: PreEligibilityEvaluationV1) -> str:
    fields = {
        name: getattr(value, name)
        for name in PreEligibilityEvaluation.model_fields
        if name not in {"runtime_evaluation_report", "pre_eligibility_evaluation_sha256"}
    }
    payload = pre_eligibility_evaluation_record_projection(**fields)
    payload.update(
        {
            "governance_profile": value.governance_profile,
            "assurance_level": value.assurance_level,
            "approval_status": value.approval_status,
        }
    )
    return _digest("pre-eligibility-evaluation", value.schema_version, payload)


def evaluate_pre_eligibility_case_v1(snapshot, pack) -> PreEligibilityEvaluationOutcomeV1:
    try:
        if (
            type(snapshot) is not PreEligibilityCaseSnapshot
            or type(pack) is not ExecutableRulePackV1
        ):
            raise TypeError
        if type(snapshot.facts.facts) is not tuple or type(pack.entries) is not tuple:
            raise TypeError
        case = PreEligibilityCaseSnapshot.model_validate_json(snapshot.model_dump_json())
        pack = ExecutableRulePackV1.model_validate_json(pack.model_dump_json())
        if (
            case.measure_id,
            case.measure_version,
            case.pack_id,
            case.pack_version,
            case.pack_semantic_sha256,
        ) != (
            pack.measure_id,
            pack.measure_version,
            pack.pack_id,
            pack.pack_version,
            pack.draft_pack_semantic_sha256,
        ):
            raise ValueError("case and governed pack mismatch")
        if case.expected_fact_catalog != _expected_fact_catalog(pack):
            raise ValueError("case fact catalog mismatch")
        periods = {(item.rule.effective_from, item.rule.effective_to) for item in pack.entries}
        if periods != {(case.pack_effective_from, case.pack_effective_to)}:
            raise ValueError("case temporal binding mismatch")
        runtime = evaluate_executable_rule_pack_v1(pack, case.facts, case.evaluation_context)
        if runtime.status is not RuntimeEvaluationStatus.COMPLETED or runtime.report is None:
            raise ValueError("governed runtime blocked")
        report = runtime.report
        aggregate = report.aggregate_result
        values = {
            "schema_version": EVALUATION_GOVERNANCE_VERSION,
            "contract_version": EVALUATION_GOVERNANCE_VERSION,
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
            "governance_profile": pack.governance_profile,
            "assurance_level": pack.assurance_level,
            "approval_status": pack.approval_status,
        }
        provisional = PreEligibilityEvaluationV1.model_construct(
            **values, pre_eligibility_evaluation_sha256="0" * 64
        )
        evaluation = PreEligibilityEvaluationV1(
            **values,
            pre_eligibility_evaluation_sha256=pre_eligibility_evaluation_v1_sha256(provisional),
        )
        return PreEligibilityEvaluationOutcomeV1(
            status=PreEligibilityEvaluationStatus.COMPLETED,
            evaluation=evaluation,
            blocking_reason=None,
        )
    except Exception:
        return PreEligibilityEvaluationOutcomeV1(
            status=PreEligibilityEvaluationStatus.BLOCKED,
            evaluation=None,
            blocking_reason="GOVERNED_EVALUATION_BLOCKED",
        )


class PreEligibilityDossierV1(PreEligibilityDossier):
    schema_version: Literal[DOSSIER_GOVERNANCE_VERSION] = DOSSIER_GOVERNANCE_VERSION
    contract_version: Literal[DOSSIER_GOVERNANCE_VERSION] = DOSSIER_GOVERNANCE_VERSION
    governance_profile: GovernanceProfile
    assurance_level: AssuranceLevel
    approval_status: ApprovalRecordV1Status

    @model_validator(mode="after")
    def validate_governance(self):
        expected_status = (
            ApprovalRecordV1Status.PROVISIONAL
            if self.governance_profile is GovernanceProfile.AUTOMATED_PROVISIONAL
            else ApprovalRecordV1Status.APPROVED
        )
        if (
            not assurance_satisfies(self.assurance_level, AssuranceLevel.HUMAN_CONFIRMED)
            or self.approval_status is not expected_status
            or not hmac.compare_digest(
                pre_eligibility_dossier_v1_sha256(self),
                self.pre_eligibility_dossier_sha256,
            )
        ):
            raise ValueError("governed dossier hash mismatch")
        return self


class PreEligibilityDossierOutcomeV1(PreEligibilityDossierModel):
    schema_version: Literal["afos.pre-eligibility-dossier-outcome/v1"] = (
        "afos.pre-eligibility-dossier-outcome/v1"
    )
    status: PreEligibilityDossierStatus
    dossier: PreEligibilityDossierV1 | None
    blocking_reason: Literal["GOVERNED_DOSSIER_BLOCKED"] | None

    @model_validator(mode="after")
    def validate_state(self):
        expected = {
            PreEligibilityDossierStatus.COMPLETED: (True, False),
            PreEligibilityDossierStatus.BLOCKED: (False, True),
        }[self.status]
        if (self.dossier is not None, self.blocking_reason is not None) != expected:
            raise ValueError("governed dossier outcome contains partial artifacts")
        return self


def pre_eligibility_dossier_v1_sha256(value: PreEligibilityDossierV1) -> str:
    common = {
        name: getattr(value, name)
        for name in PreEligibilityDossier.model_fields
        if name != "pre_eligibility_dossier_sha256"
    }
    payload = pre_eligibility_dossier_projection(**common)
    payload.update(
        {
            "governance_profile": value.governance_profile,
            "assurance_level": value.assurance_level,
            "approval_status": value.approval_status,
        }
    )
    return _digest("pre-eligibility-dossier", value.schema_version, payload)


def build_pre_eligibility_dossier_v1(case, pack, outcome) -> PreEligibilityDossierOutcomeV1:
    try:
        if (
            type(case) is not PreEligibilityCaseSnapshot
            or type(pack) is not ExecutableRulePackV1
            or type(outcome) is not PreEligibilityEvaluationOutcomeV1
            or outcome.status is not PreEligibilityEvaluationStatus.COMPLETED
            or outcome.evaluation is None
        ):
            raise TypeError
        if not assurance_satisfies(pack.assurance_level, AssuranceLevel.HUMAN_CONFIRMED):
            raise ValueError("operational dossier requires human assurance")
        case = PreEligibilityCaseSnapshot.model_validate_json(case.model_dump_json())
        pack = ExecutableRulePackV1.model_validate_json(pack.model_dump_json())
        outcome = PreEligibilityEvaluationOutcomeV1.model_validate_json(outcome.model_dump_json())
        evaluation = outcome.evaluation
        if evaluation is None:
            raise ValueError
        replay = evaluate_pre_eligibility_case_v1(case, pack)
        if (
            replay.status is not PreEligibilityEvaluationStatus.COMPLETED
            or replay.evaluation != evaluation
        ):
            raise ValueError("governed evaluation replay mismatch")
        report = evaluation.runtime_evaluation_report
        if (
            evaluation.governance_profile,
            evaluation.assurance_level,
            evaluation.approval_status,
        ) != (pack.governance_profile, pack.assurance_level, pack.approval_status):
            raise ValueError
        if (
            evaluation.case_id,
            evaluation.case_snapshot_sha256,
            evaluation.pack_id,
            evaluation.pack_version,
            evaluation.draft_pack_semantic_sha256,
            evaluation.release_id,
            evaluation.release_sha256,
            evaluation.executable_rule_pack_sha256,
        ) != (
            case.case_id,
            case.case_snapshot_sha256,
            pack.pack_id,
            pack.pack_version,
            pack.draft_pack_semantic_sha256,
            pack.release_id,
            pack.release_sha256,
            pack.executable_rule_pack_sha256,
        ):
            raise ValueError("governed dossier provenance mismatch")
        requirements = _requirements(pack, report.rule_results)
        aggregate = report.aggregate_result
        values = {
            "schema_version": DOSSIER_GOVERNANCE_VERSION,
            "contract_version": DOSSIER_GOVERNANCE_VERSION,
            "dossier_id": deterministic_dossier_id(
                case_id=case.case_id, evaluation_sha256=evaluation.pre_eligibility_evaluation_sha256
            ),
            "case_id": case.case_id,
            "applicant_id": case.applicant_id,
            "project_id": case.project_id,
            "evaluation_id": report.evaluation_id,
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
            "runtime_evaluation_sha256": report.runtime_evaluation_report_sha256,
            "pre_eligibility_evaluation_sha256": evaluation.pre_eligibility_evaluation_sha256,
            "eligibility_state": aggregate.aggregate_state,
            "total_rules": len(requirements),
            "counts": aggregate.counts,
            "blocking_rule_ids": tuple(
                x.rule_id for x in requirements if x.state is RuleState.FAIL
            ),
            "requirements": requirements,
            "available_evidence_ids": report.available_evidence_ids,
            "evidence_inventory": _evidence_inventory(case),
            "actions": _actions(requirements),
            "scope_and_limitations": DossierScopeAndLimitations(
                measure_id=case.measure_id,
                measure_version=case.measure_version,
                as_of=case.as_of,
                pack_version=pack.pack_version,
                missing_fact_paths=case.missing_fact_paths,
            ),
            "governance_profile": pack.governance_profile,
            "assurance_level": pack.assurance_level,
            "approval_status": pack.approval_status,
        }
        provisional = PreEligibilityDossierV1.model_construct(
            **values, pre_eligibility_dossier_sha256="0" * 64
        )
        dossier = PreEligibilityDossierV1(
            **values, pre_eligibility_dossier_sha256=pre_eligibility_dossier_v1_sha256(provisional)
        )
        return PreEligibilityDossierOutcomeV1(
            status=PreEligibilityDossierStatus.COMPLETED, dossier=dossier, blocking_reason=None
        )
    except Exception:
        return PreEligibilityDossierOutcomeV1(
            status=PreEligibilityDossierStatus.BLOCKED,
            dossier=None,
            blocking_reason="GOVERNED_DOSSIER_BLOCKED",
        )


def render_pre_eligibility_dossier_markdown_v1(dossier: PreEligibilityDossierV1) -> str:
    if type(dossier) is not PreEligibilityDossierV1:
        raise ValueError("invalid governed dossier")
    value = PreEligibilityDossierV1.model_validate_json(dossier.model_dump_json())
    legacy_values = {
        name: getattr(value, name) for name in PreEligibilityDossier.model_fields
    }
    legacy_values.update(
        {
            "schema_version": "afos.pre-eligibility-dossier/v0",
            "contract_version": "afos.pre-eligibility-dossier/v0",
        }
    )
    legacy_values["pre_eligibility_dossier_sha256"] = pre_eligibility_dossier_record_sha256(
        **legacy_values
    )
    legacy = PreEligibilityDossier(**legacy_values)
    rendered = render_pre_eligibility_dossier_markdown(legacy)
    governance = "\n".join(
        (
            "## Governance della release",
            "",
            f"- Profilo: `{value.governance_profile.value}`",
            f"- Assurance: `{value.assurance_level.value}`",
            f"- Approval status: `{value.approval_status.value}`",
            "",
        )
    )
    first_break = rendered.find("\n\n")
    if first_break < 0:
        raise ValueError("invalid governed dossier rendering")
    return rendered[: first_break + 2] + governance + rendered[first_break + 2 :]


def _expected_fact_catalog(pack: ExecutableRulePackV1):
    from afos_api.rule_packs.pre_eligibility_evaluation import _reconstruct_fact_catalog
    from afos_api.rule_packs.release_models import ExecutableRulePack

    legacy = ExecutableRulePack.model_construct(
        **{name: getattr(pack, name) for name in ExecutableRulePack.model_fields}
    )
    return _reconstruct_fact_catalog(legacy)


def _digest(kind: str, schema: str, payload: object) -> str:
    return hashlib.sha256(
        canonicalize_semantic_projection(
            {
                "hash_contract": "afos.sha256/v0",
                "artifact_type": kind,
                "schema_version": schema,
                "payload": payload,
            }
        )
    ).hexdigest()
