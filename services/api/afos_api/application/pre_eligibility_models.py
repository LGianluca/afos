from __future__ import annotations

from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from afos_api.rule_packs.case_intake_models import PreEligibilityCaseSnapshot
from afos_api.rule_packs.pre_eligibility_dossier_markdown import (
    render_pre_eligibility_dossier_markdown,
)
from afos_api.rule_packs.pre_eligibility_dossier_models import (
    MAX_MARKDOWN_BYTES,
    PreEligibilityDossier,
)
from afos_api.rule_packs.pre_eligibility_evaluation_models import PreEligibilityEvaluation
from afos_api.rule_packs.release_models import ExecutableRulePack

PRE_ELIGIBILITY_API_REQUEST_VERSION = "afos.pre-eligibility-api-request/v0"
PRE_ELIGIBILITY_WORKFLOW_OUTCOME_VERSION = "afos.pre-eligibility-workflow-outcome/v0"
API_ERROR_VERSION = "afos.api-error/v0"
MAX_WORKFLOW_FINDINGS = 5


class ApplicationModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )
    __test__: ClassVar[bool] = False


class PreEligibilityApiRequest(ApplicationModel):
    schema_version: Literal["afos.pre-eligibility-api-request/v0"] = (
        PRE_ELIGIBILITY_API_REQUEST_VERSION
    )
    snapshot: PreEligibilityCaseSnapshot
    executable_rule_pack: ExecutableRulePack


class PreEligibilityWorkflowStatus(StrEnum):
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"


class PreEligibilityWorkflowReasonCode(StrEnum):
    INPUT_REVALIDATION_FAILED = "INPUT_REVALIDATION_FAILED"
    EVALUATION_BLOCKED = "EVALUATION_BLOCKED"
    DOSSIER_BLOCKED = "DOSSIER_BLOCKED"
    MARKDOWN_RENDERING_FAILED = "MARKDOWN_RENDERING_FAILED"
    RESULT_CONSTRUCTION_FAILED = "RESULT_CONSTRUCTION_FAILED"


WORKFLOW_FINDING_MESSAGES = {
    PreEligibilityWorkflowReasonCode.INPUT_REVALIDATION_FAILED: (
        "workflow input revalidation failed"
    ),
    PreEligibilityWorkflowReasonCode.EVALUATION_BLOCKED: (
        "pre-eligibility evaluation did not complete"
    ),
    PreEligibilityWorkflowReasonCode.DOSSIER_BLOCKED: (
        "pre-eligibility dossier construction did not complete"
    ),
    PreEligibilityWorkflowReasonCode.MARKDOWN_RENDERING_FAILED: (
        "pre-eligibility dossier rendering did not complete"
    ),
    PreEligibilityWorkflowReasonCode.RESULT_CONSTRUCTION_FAILED: (
        "pre-eligibility workflow result construction did not complete"
    ),
}


class PreEligibilityWorkflowFinding(ApplicationModel):
    reason_code: PreEligibilityWorkflowReasonCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_static_message(self) -> PreEligibilityWorkflowFinding:
        if self.message != WORKFLOW_FINDING_MESSAGES[self.reason_code]:
            raise ValueError("workflow finding message must be static")
        return self


class PreEligibilityWorkflowOutcome(ApplicationModel):
    schema_version: Literal["afos.pre-eligibility-workflow-outcome/v0"] = (
        PRE_ELIGIBILITY_WORKFLOW_OUTCOME_VERSION
    )
    status: PreEligibilityWorkflowStatus
    evaluation: PreEligibilityEvaluation | None
    dossier: PreEligibilityDossier | None
    markdown: str | None = Field(default=None, max_length=MAX_MARKDOWN_BYTES)
    blocking_findings: tuple[PreEligibilityWorkflowFinding, ...] = Field(
        max_length=MAX_WORKFLOW_FINDINGS
    )

    @field_validator("markdown")
    @classmethod
    def validate_markdown(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value or len(value.encode("utf-8")) > MAX_MARKDOWN_BYTES:
            raise ValueError("markdown exceeds its byte limit")
        if not value.endswith("\n") or value.endswith("\n\n"):
            raise ValueError("markdown must end with exactly one newline")
        return value

    @model_validator(mode="after")
    def validate_state_machine(self) -> PreEligibilityWorkflowOutcome:
        ordered = tuple(
            sorted(set(self.blocking_findings), key=lambda item: item.reason_code.value)
        )
        if type(self.blocking_findings) is not tuple or self.blocking_findings != ordered:
            raise ValueError("blocking findings must be a built-in unique ordered tuple")
        if self.status is PreEligibilityWorkflowStatus.COMPLETED:
            if (
                self.evaluation is None
                or self.dossier is None
                or self.markdown is None
                or self.blocking_findings
                or self.dossier.pre_eligibility_evaluation_sha256
                != self.evaluation.pre_eligibility_evaluation_sha256
                or (self.dossier.measure_id, self.dossier.measure_version)
                != (self.evaluation.measure_id, self.evaluation.measure_version)
                or self.dossier.eligibility_state is not self.evaluation.aggregate_state
            ):
                raise ValueError("completed workflow requires coherent complete artifacts")
            try:
                expected_markdown = render_pre_eligibility_dossier_markdown(self.dossier)
            except Exception:
                raise ValueError("completed workflow markdown binding validation failed") from None
            if self.markdown != expected_markdown:
                raise ValueError("completed workflow markdown does not match dossier")
        elif (
            self.evaluation is not None
            or self.dossier is not None
            or self.markdown is not None
            or not self.blocking_findings
        ):
            raise ValueError("blocked workflow requires findings and no artifacts")
        return self


class ApiErrorCode(StrEnum):
    INVALID_JSON = "INVALID_JSON"
    INVALID_REQUEST = "INVALID_REQUEST"
    REQUEST_TOO_LARGE = "REQUEST_TOO_LARGE"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


API_ERROR_MESSAGES = {
    ApiErrorCode.INVALID_JSON: "request body is not valid JSON",
    ApiErrorCode.INVALID_REQUEST: "request does not match the API contract",
    ApiErrorCode.REQUEST_TOO_LARGE: "request body exceeds the size limit",
    ApiErrorCode.UNSUPPORTED_MEDIA_TYPE: "content type must be application/json",
    ApiErrorCode.INTERNAL_ERROR: "pre-eligibility request processing did not complete",
}


class ApiError(ApplicationModel):
    schema_version: Literal["afos.api-error/v0"] = API_ERROR_VERSION
    code: ApiErrorCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_static_message(self) -> ApiError:
        if self.message != API_ERROR_MESSAGES[self.code]:
            raise ValueError("API error message must be static")
        return self
