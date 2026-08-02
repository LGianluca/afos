from __future__ import annotations

import hmac
from datetime import date
from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from afos_api.rule_packs.case_intake_models import FactPath, Identifier, Sha256
from afos_api.rule_packs.models import SEMVER_PATTERN
from afos_api.rule_packs.runtime_evaluation_models import RuntimeEvaluationReport
from afos_api.rule_packs.test_models import validate_utc_timestamp
from afos_api.rules.models import AggregateState

PRE_ELIGIBILITY_EVALUATION_CONTRACT_VERSION = "afos.pre-eligibility-evaluation/v0"
MAX_EVALUATION_FINDINGS = 20


class PreEligibilityEvaluationModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )
    __test__: ClassVar[bool] = False


class PreEligibilityEvaluationStatus(StrEnum):
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"


class PreEligibilityEvaluationReasonCode(StrEnum):
    INPUT_REVALIDATION_FAILED = "INPUT_REVALIDATION_FAILED"
    CASE_PACK_IDENTITY_MISMATCH = "CASE_PACK_IDENTITY_MISMATCH"
    CASE_MEASURE_BINDING_MISMATCH = "CASE_MEASURE_BINDING_MISMATCH"
    DRAFT_PROVENANCE_MISMATCH = "DRAFT_PROVENANCE_MISMATCH"
    EXECUTABLE_PACK_BINDING_MISMATCH = "EXECUTABLE_PACK_BINDING_MISMATCH"
    RULE_CATALOG_BINDING_MISMATCH = "RULE_CATALOG_BINDING_MISMATCH"
    FACT_CATALOG_BINDING_MISMATCH = "FACT_CATALOG_BINDING_MISMATCH"
    TEMPORAL_BINDING_MISMATCH = "TEMPORAL_BINDING_MISMATCH"
    RUNTIME_EVALUATION_BLOCKED = "RUNTIME_EVALUATION_BLOCKED"
    RUNTIME_EVALUATION_MISMATCH = "RUNTIME_EVALUATION_MISMATCH"
    RESULT_CONSTRUCTION_FAILED = "RESULT_CONSTRUCTION_FAILED"


FINDING_MESSAGES = {
    PreEligibilityEvaluationReasonCode.INPUT_REVALIDATION_FAILED: (
        "evaluation input revalidation failed"
    ),
    PreEligibilityEvaluationReasonCode.CASE_PACK_IDENTITY_MISMATCH: (
        "case and executable pack identity do not match"
    ),
    PreEligibilityEvaluationReasonCode.CASE_MEASURE_BINDING_MISMATCH: (
        "case and executable pack measure binding does not match"
    ),
    PreEligibilityEvaluationReasonCode.DRAFT_PROVENANCE_MISMATCH: (
        "case and executable pack provenance do not match"
    ),
    PreEligibilityEvaluationReasonCode.EXECUTABLE_PACK_BINDING_MISMATCH: (
        "executable pack binding is not coherent"
    ),
    PreEligibilityEvaluationReasonCode.RULE_CATALOG_BINDING_MISMATCH: (
        "executable rule catalog is not coherent"
    ),
    PreEligibilityEvaluationReasonCode.FACT_CATALOG_BINDING_MISMATCH: (
        "case fact catalog does not match executable rules"
    ),
    PreEligibilityEvaluationReasonCode.TEMPORAL_BINDING_MISMATCH: (
        "case and executable rules are not temporally coherent"
    ),
    PreEligibilityEvaluationReasonCode.RUNTIME_EVALUATION_BLOCKED: (
        "runtime evaluation did not complete"
    ),
    PreEligibilityEvaluationReasonCode.RUNTIME_EVALUATION_MISMATCH: (
        "runtime evaluation does not match its inputs"
    ),
    PreEligibilityEvaluationReasonCode.RESULT_CONSTRUCTION_FAILED: (
        "pre-eligibility evaluation construction did not complete"
    ),
}


class PreEligibilityEvaluationFinding(PreEligibilityEvaluationModel):
    reason_code: PreEligibilityEvaluationReasonCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_static_message(self) -> PreEligibilityEvaluationFinding:
        if self.message != FINDING_MESSAGES[self.reason_code]:
            raise ValueError("finding message must be static")
        return self


class PreEligibilityEvaluation(PreEligibilityEvaluationModel):
    schema_version: Literal["afos.pre-eligibility-evaluation/v0"] = (
        PRE_ELIGIBILITY_EVALUATION_CONTRACT_VERSION
    )
    contract_version: Literal[PRE_ELIGIBILITY_EVALUATION_CONTRACT_VERSION] = (
        PRE_ELIGIBILITY_EVALUATION_CONTRACT_VERSION
    )
    case_id: Identifier
    applicant_id: Identifier
    project_id: Identifier
    measure_id: Identifier
    measure_version: str = Field(min_length=1, max_length=100)
    pack_id: Identifier
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    draft_pack_semantic_sha256: Sha256
    release_id: Identifier
    release_sha256: Sha256
    executable_rule_pack_sha256: Sha256
    case_snapshot_sha256: Sha256
    as_of: date
    prepared_at: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
    runtime_evaluation_report: RuntimeEvaluationReport
    runtime_evaluation_report_sha256: Sha256
    aggregate_state: AggregateState
    total_rules: int = Field(ge=1, le=100)
    evaluated_rule_ids: tuple[str, ...] = Field(min_length=1, max_length=100)
    missing_fact_paths: tuple[FactPath, ...] = Field(max_length=100)
    pre_eligibility_evaluation_sha256: Sha256

    @field_validator("prepared_at")
    @classmethod
    def validate_prepared_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @field_validator("measure_version")
    @classmethod
    def require_non_blank_measure_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("measure_version cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_evaluation(self) -> PreEligibilityEvaluation:
        from afos_api.rule_packs.pre_eligibility_evaluation_hashes import (
            pre_eligibility_evaluation_sha256,
        )

        report = self.runtime_evaluation_report
        aggregate = report.aggregate_result
        if (
            self.runtime_evaluation_report_sha256 != report.runtime_evaluation_report_sha256
            or self.release_id != report.release_id
            or self.release_sha256 != report.release_sha256
            or self.executable_rule_pack_sha256 != report.executable_rule_pack_sha256
            or self.measure_id != report.measure_id
            or self.measure_version != report.measure_version
            or self.pack_id != report.pack_id
            or self.pack_version != report.pack_version
            or self.as_of != report.as_of
            or self.case_id != report.evaluation_id
            or self.aggregate_state is not aggregate.aggregate_state
            or self.total_rules != aggregate.total_rules
            or self.evaluated_rule_ids != aggregate.evaluated_rule_ids
            or self.evaluated_rule_ids != tuple(sorted(set(self.evaluated_rule_ids)))
            or self.missing_fact_paths != tuple(sorted(set(self.missing_fact_paths)))
        ):
            raise ValueError("evaluation and runtime report binding mismatch")
        if type(self) is PreEligibilityEvaluation and not hmac.compare_digest(
            pre_eligibility_evaluation_sha256(self),
            self.pre_eligibility_evaluation_sha256,
        ):
            raise ValueError("pre-eligibility evaluation hash mismatch")
        return self


class PreEligibilityEvaluationOutcome(PreEligibilityEvaluationModel):
    schema_version: Literal["afos.pre-eligibility-evaluation-outcome/v0"] = (
        "afos.pre-eligibility-evaluation-outcome/v0"
    )
    status: PreEligibilityEvaluationStatus
    evaluation: PreEligibilityEvaluation | None
    blocking_findings: tuple[PreEligibilityEvaluationFinding, ...] = Field(
        max_length=MAX_EVALUATION_FINDINGS
    )

    @model_validator(mode="after")
    def validate_outcome(self) -> PreEligibilityEvaluationOutcome:
        ordered = tuple(
            sorted(set(self.blocking_findings), key=lambda item: item.reason_code.value)
        )
        if self.blocking_findings != ordered:
            raise ValueError("blocking findings must be unique and ordered")
        if self.status is PreEligibilityEvaluationStatus.COMPLETED:
            if self.evaluation is None or self.blocking_findings:
                raise ValueError("completed outcome requires only an evaluation")
        elif self.evaluation is not None or not self.blocking_findings:
            raise ValueError("blocked outcome requires only blocking findings")
        return self
