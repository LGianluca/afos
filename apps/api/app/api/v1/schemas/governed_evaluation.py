"""Strict public schemas for tenant-scoped governed evaluation."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field, field_validator, model_validator

from app.api.lib.request import parse_canonical_uuid
from app.models.case_intake import CaseFactRole, CaseFactValueType
from app.models.pre_eligibility import ApplicationModel
from app.models.rules import (
    AggregateState,
    ExpectedValue,
    ExtractionMethod,
    Operator,
    ReasonCode,
    SourceType,
    TypedValue,
)
from app.services.governed_evaluation import EvidenceMode

FactId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$", max_length=200)]


class GovernedEvidenceInput(ApplicationModel):
    document_id: str | None = None
    page: Annotated[int, Field(ge=1, le=100_000)] | None = None

    @field_validator("document_id")
    @classmethod
    def require_canonical_document_uuid(cls, value: str | None) -> str | None:
        if value is not None:
            parse_canonical_uuid(value)
        return value

    @model_validator(mode="after")
    def require_complete_document_coordinate(self):
        if self.document_id is None or self.page is None:
            raise ValueError("document evidence requires canonical ID and page")
        return self


class GovernedFactInput(ApplicationModel):
    fact_id: FactId
    value: TypedValue
    evidence: GovernedEvidenceInput | None = None


class GovernedEvaluationRequest(ApplicationModel):
    facts: tuple[GovernedFactInput, ...] = Field(max_length=100)


class GovernedEvidenceRequirementRead(ApplicationModel):
    source_type: SourceType
    extraction_method: ExtractionMethod


class GovernedFactBindingRead(ApplicationModel):
    role: CaseFactRole
    operator: Operator
    expected: ExpectedValue
    evidence_mode: EvidenceMode
    evidence_requirements: tuple[GovernedEvidenceRequirementRead, ...]


class GovernedFormFieldRead(ApplicationModel):
    fact_id: FactId
    value_type: CaseFactValueType
    bindings: tuple[GovernedFactBindingRead, ...]


class GovernedEvaluationFormRead(ApplicationModel):
    measure_id: str
    measure_version: str
    rule_pack_id: str
    rule_pack_version: str
    fields: tuple[GovernedFormFieldRead, ...]


class GovernedEvaluationRead(ApplicationModel):
    snapshot_id: str
    snapshot_sha256: str
    measure_id: str
    measure_version: str
    rule_pack_id: str
    rule_pack_version: str
    outcome: AggregateState
    reason_codes: tuple[ReasonCode, ...]
    missing_fact_paths: tuple[FactId, ...]


__all__ = [
    "GovernedEvaluationFormRead",
    "GovernedEvaluationRead",
    "GovernedEvaluationRequest",
    "GovernedEvidenceInput",
    "GovernedFactInput",
    "GovernedFactBindingRead",
    "GovernedFormFieldRead",
]
