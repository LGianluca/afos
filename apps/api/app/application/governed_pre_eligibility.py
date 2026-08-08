from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from afos_api.application.pre_eligibility_models import ApplicationModel
from afos_api.application.registry_backed_pre_eligibility_models import (
    RegistryBackedPreEligibilityStatus,
)
from afos_api.rule_packs.approval_governance_models import AssuranceLevel
from afos_api.rule_packs.case_intake_models import PreEligibilityCaseSnapshot
from afos_api.rule_packs.pre_eligibility_governance import (
    PreEligibilityDossierV1,
    PreEligibilityEvaluationV1,
    build_pre_eligibility_dossier_v1,
    evaluate_pre_eligibility_case_v1,
    render_pre_eligibility_dossier_markdown_v1,
)
from afos_api.rule_packs.release_registry_governance import (
    ResolutionStatusV1,
    RulePackReleaseNotFoundRecordV1,
    RulePackReleaseRegistryV1,
    RulePackReleaseResolutionRecordV1,
    RulePackReleaseResolutionRequestV1,
    load_server_controlled_governed_registry,
    resolve_executable_rule_pack_v1,
)


class GovernedPreEligibilityApiRequest(ApplicationModel):
    schema_version: Literal["afos.pre-eligibility-api-request/v1"] = (
        "afos.pre-eligibility-api-request/v1"
    )
    snapshot: PreEligibilityCaseSnapshot


class GovernedPreEligibilityOutcome(ApplicationModel):
    schema_version: Literal["afos.registry-backed-pre-eligibility-outcome/v1"] = (
        "afos.registry-backed-pre-eligibility-outcome/v1"
    )
    status: RegistryBackedPreEligibilityStatus
    minimum_assurance_level: Literal[AssuranceLevel.HUMAN_CONFIRMED] = (
        AssuranceLevel.HUMAN_CONFIRMED
    )
    resolution_record: RulePackReleaseResolutionRecordV1 | None
    not_found_record: RulePackReleaseNotFoundRecordV1 | None
    evaluation: PreEligibilityEvaluationV1 | None
    dossier: PreEligibilityDossierV1 | None
    markdown: str | None = Field(default=None, max_length=200_000)
    blocking_reason: Literal["GOVERNED_WORKFLOW_BLOCKED"] | None

    @model_validator(mode="after")
    def validate_state(self):
        present = tuple(
            x is not None
            for x in (
                self.resolution_record,
                self.not_found_record,
                self.evaluation,
                self.dossier,
                self.markdown,
                self.blocking_reason,
            )
        )
        expected = {
            RegistryBackedPreEligibilityStatus.COMPLETED: (True, False, True, True, True, False),
            RegistryBackedPreEligibilityStatus.NOT_FOUND: (False, True, False, False, False, False),
            RegistryBackedPreEligibilityStatus.BLOCKED: (False, False, False, False, False, True),
        }[self.status]
        if present != expected:
            raise ValueError("governed workflow contains partial artifacts")
        if self.dossier is not None and self.dossier.assurance_level is AssuranceLevel.PROVISIONAL:
            raise ValueError("operational dossier cannot use provisional assurance")
        return self


def execute_governed_pre_eligibility_workflow(snapshot, registry) -> GovernedPreEligibilityOutcome:
    try:
        if (
            type(snapshot) is not PreEligibilityCaseSnapshot
            or type(registry) is not RulePackReleaseRegistryV1
        ):
            raise TypeError
        case = PreEligibilityCaseSnapshot.model_validate_json(snapshot.model_dump_json())
        registry = load_server_controlled_governed_registry(registry)
        request = RulePackReleaseResolutionRequestV1(
            measure_id=case.measure_id,
            measure_version=case.measure_version,
            minimum_assurance_level=AssuranceLevel.HUMAN_CONFIRMED,
            evaluation_context=case.evaluation_context,
        )
        resolution = resolve_executable_rule_pack_v1(registry, request)
        if resolution.status is ResolutionStatusV1.NOT_FOUND:
            return GovernedPreEligibilityOutcome(
                status=RegistryBackedPreEligibilityStatus.NOT_FOUND,
                resolution_record=None,
                not_found_record=resolution.not_found_record,
                evaluation=None,
                dossier=None,
                markdown=None,
                blocking_reason=None,
            )
        if (
            resolution.status is not ResolutionStatusV1.RESOLVED
            or resolution.executable_rule_pack is None
            or resolution.resolution_record is None
        ):
            raise ValueError("governed resolution blocked")
        evaluation_outcome = evaluate_pre_eligibility_case_v1(case, resolution.executable_rule_pack)
        if evaluation_outcome.evaluation is None:
            raise ValueError("governed evaluation blocked")
        dossier_outcome = build_pre_eligibility_dossier_v1(
            case, resolution.executable_rule_pack, evaluation_outcome
        )
        if dossier_outcome.dossier is None:
            raise ValueError("governed dossier blocked")
        markdown = render_pre_eligibility_dossier_markdown_v1(dossier_outcome.dossier)
        return GovernedPreEligibilityOutcome(
            status=RegistryBackedPreEligibilityStatus.COMPLETED,
            resolution_record=resolution.resolution_record,
            not_found_record=None,
            evaluation=evaluation_outcome.evaluation,
            dossier=dossier_outcome.dossier,
            markdown=markdown,
            blocking_reason=None,
        )
    except Exception:
        return GovernedPreEligibilityOutcome(
            status=RegistryBackedPreEligibilityStatus.BLOCKED,
            resolution_record=None,
            not_found_record=None,
            evaluation=None,
            dossier=None,
            markdown=None,
            blocking_reason="GOVERNED_WORKFLOW_BLOCKED",
        )
