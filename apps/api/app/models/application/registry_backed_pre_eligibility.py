from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from afos_api.application.pre_eligibility_models import ApplicationModel
from afos_api.rule_packs.pre_eligibility_dossier_markdown import (
    render_pre_eligibility_dossier_markdown,
)
from afos_api.rule_packs.pre_eligibility_dossier_models import (
    MAX_MARKDOWN_BYTES,
    PreEligibilityDossier,
)
from afos_api.rule_packs.pre_eligibility_evaluation_models import PreEligibilityEvaluation
from afos_api.rule_packs.release_registry_models import (
    RulePackReleaseNotFoundRecordV0,
    RulePackReleaseResolutionRecordV0,
)

REGISTRY_BACKED_PRE_ELIGIBILITY_OUTCOME_VERSION = (
    "afos.registry-backed-pre-eligibility-outcome/v0"
)
MAX_REGISTRY_BACKED_FINDINGS = 5


class RegistryBackedPreEligibilityStatus(StrEnum):
    COMPLETED = "COMPLETED"
    NOT_FOUND = "NOT_FOUND"
    BLOCKED = "BLOCKED"


class RegistryBackedPreEligibilityReasonCode(StrEnum):
    INPUT_REVALIDATION_FAILED = "INPUT_REVALIDATION_FAILED"
    RESOLUTION_BLOCKED = "RESOLUTION_BLOCKED"
    RESOLUTION_OUTCOME_INCOHERENT = "RESOLUTION_OUTCOME_INCOHERENT"
    CROSS_BINDING_MISMATCH = "CROSS_BINDING_MISMATCH"
    WORKFLOW_BLOCKED = "WORKFLOW_BLOCKED"
    RESULT_CONSTRUCTION_FAILED = "RESULT_CONSTRUCTION_FAILED"


REGISTRY_BACKED_FINDING_MESSAGES = {
    RegistryBackedPreEligibilityReasonCode.INPUT_REVALIDATION_FAILED: (
        "registry-backed workflow input revalidation failed"
    ),
    RegistryBackedPreEligibilityReasonCode.RESOLUTION_BLOCKED: (
        "rule pack release resolution did not complete"
    ),
    RegistryBackedPreEligibilityReasonCode.RESOLUTION_OUTCOME_INCOHERENT: (
        "rule pack release resolution outcome is not coherent"
    ),
    RegistryBackedPreEligibilityReasonCode.CROSS_BINDING_MISMATCH: (
        "registry-backed workflow bindings are not coherent"
    ),
    RegistryBackedPreEligibilityReasonCode.WORKFLOW_BLOCKED: (
        "pre-eligibility workflow did not complete"
    ),
    RegistryBackedPreEligibilityReasonCode.RESULT_CONSTRUCTION_FAILED: (
        "registry-backed workflow result construction did not complete"
    ),
}


class RegistryBackedPreEligibilityFinding(ApplicationModel):
    reason_code: RegistryBackedPreEligibilityReasonCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_static_message(self) -> RegistryBackedPreEligibilityFinding:
        if self.message != REGISTRY_BACKED_FINDING_MESSAGES[self.reason_code]:
            raise ValueError("registry-backed finding message must be static")
        return self


class RegistryBackedPreEligibilityOutcome(ApplicationModel):
    schema_version: Literal[
        "afos.registry-backed-pre-eligibility-outcome/v0"
    ] = REGISTRY_BACKED_PRE_ELIGIBILITY_OUTCOME_VERSION
    status: RegistryBackedPreEligibilityStatus
    resolution_record: RulePackReleaseResolutionRecordV0 | None
    not_found_record: RulePackReleaseNotFoundRecordV0 | None
    evaluation: PreEligibilityEvaluation | None
    dossier: PreEligibilityDossier | None
    markdown: str | None = Field(default=None, max_length=MAX_MARKDOWN_BYTES)
    blocking_findings: tuple[RegistryBackedPreEligibilityFinding, ...] = Field(
        max_length=MAX_REGISTRY_BACKED_FINDINGS
    )

    @model_validator(mode="after")
    def validate_state_machine(self) -> RegistryBackedPreEligibilityOutcome:
        ordered = tuple(
            sorted(set(self.blocking_findings), key=lambda item: item.reason_code.value)
        )
        if type(self.blocking_findings) is not tuple or self.blocking_findings != ordered:
            raise ValueError("blocking findings must be a built-in unique ordered tuple")
        artifacts = (
            self.resolution_record,
            self.not_found_record,
            self.evaluation,
            self.dossier,
            self.markdown,
        )
        if self.status is RegistryBackedPreEligibilityStatus.COMPLETED:
            if (
                self.resolution_record is None
                or self.not_found_record is not None
                or self.evaluation is None
                or self.dossier is None
                or self.markdown is None
                or self.blocking_findings
            ):
                raise ValueError("completed outcome requires complete artifacts only")
            record = self.resolution_record
            evaluation = self.evaluation
            dossier = self.dossier
            if (
                type(record) is not RulePackReleaseResolutionRecordV0
                or type(evaluation) is not PreEligibilityEvaluation
                or type(dossier) is not PreEligibilityDossier
                or type(self.markdown) is not str
            ):
                raise ValueError("completed artifacts require exact contract types")
            if (
                record.measure_id,
                record.measure_version,
                record.evaluation_id,
                record.as_of,
                record.pack_id,
                record.pack_version,
                record.draft_pack_semantic_sha256,
                record.release_id,
                record.release_sha256,
                record.executable_rule_pack_sha256,
            ) != (
                evaluation.measure_id,
                evaluation.measure_version,
                evaluation.case_id,
                evaluation.as_of,
                evaluation.pack_id,
                evaluation.pack_version,
                evaluation.draft_pack_semantic_sha256,
                evaluation.release_id,
                evaluation.release_sha256,
                evaluation.executable_rule_pack_sha256,
            ):
                raise ValueError("resolution and evaluation bindings do not match")
            if (
                dossier.measure_id,
                dossier.measure_version,
                dossier.evaluation_id,
                dossier.as_of,
                dossier.pack_id,
                dossier.pack_version,
                dossier.draft_pack_semantic_sha256,
                dossier.release_id,
                dossier.release_sha256,
                dossier.executable_rule_pack_sha256,
                dossier.pre_eligibility_evaluation_sha256,
            ) != (
                record.measure_id,
                record.measure_version,
                record.evaluation_id,
                record.as_of,
                record.pack_id,
                record.pack_version,
                record.draft_pack_semantic_sha256,
                record.release_id,
                record.release_sha256,
                record.executable_rule_pack_sha256,
                evaluation.pre_eligibility_evaluation_sha256,
            ):
                raise ValueError("resolution, evaluation and dossier bindings do not match")
            try:
                expected_markdown = render_pre_eligibility_dossier_markdown(dossier)
            except Exception:
                raise ValueError("completed outcome rendering validation failed") from None
            if self.markdown != expected_markdown:
                raise ValueError("markdown does not match the dossier")
        elif self.status is RegistryBackedPreEligibilityStatus.NOT_FOUND:
            if (
                self.not_found_record is None
                or type(self.not_found_record) is not RulePackReleaseNotFoundRecordV0
                or any(value is not None for index, value in enumerate(artifacts) if index != 1)
                or self.blocking_findings
            ):
                raise ValueError("not-found outcome requires only its audit record")
        elif any(value is not None for value in artifacts) or not self.blocking_findings:
            raise ValueError("blocked outcome requires findings and no artifacts")
        return self
