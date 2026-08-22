from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

IDENTIFIER_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]*$"
FACT_PATH_PATTERN = r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$"
RULE_ID_PATTERN = r"^[A-Z0-9][A-Z0-9._-]*$"
SEMVER_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"
DECIMAL_PATTERN = re.compile(r"^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$")
DATE_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


class RuleEngineModel(BaseModel):
    """Strict and immutable base scoped to the Rule Engine contract."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class RuleState(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    UNKNOWN = "UNKNOWN"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    CONFLICT = "CONFLICT"


class RuleEvaluationStage(StrEnum):
    TEMPORAL = "TEMPORAL"
    APPLICABILITY = "APPLICABILITY"
    REQUIREMENT = "REQUIREMENT"


# Backwards-compatible public name. The state describes a rule result, not evidence.
EvidenceState = RuleState


class ReasonCode(StrEnum):
    PREDICATE_SATISFIED = "PREDICATE_SATISFIED"
    PREDICATE_NOT_SATISFIED = "PREDICATE_NOT_SATISFIED"
    MISSING_FACT = "MISSING_FACT"
    NULL_VALUE = "NULL_VALUE"
    TYPE_MISMATCH = "TYPE_MISMATCH"
    EVIDENCE_NOT_QUALIFIED = "EVIDENCE_NOT_QUALIFIED"
    APPLICABILITY_NOT_MET = "APPLICABILITY_NOT_MET"
    APPLICABILITY_UNDETERMINED = "APPLICABILITY_UNDETERMINED"
    EVIDENCE_CONFLICT = "EVIDENCE_CONFLICT"
    RULE_OUTSIDE_EFFECTIVE_PERIOD = "RULE_OUTSIDE_EFFECTIVE_PERIOD"


class AggregateState(StrEnum):
    ELIGIBLE = "ELIGIBLE"
    NOT_ELIGIBLE = "NOT_ELIGIBLE"
    NOT_DETERMINABLE = "NOT_DETERMINABLE"


class AggregateReasonCode(StrEnum):
    ALL_APPLICABLE_RULES_PASSED = "ALL_APPLICABLE_RULES_PASSED"
    HARD_FAIL_PRESENT = "HARD_FAIL_PRESENT"
    UNRESOLVED_RULE_RESULTS = "UNRESOLVED_RULE_RESULTS"
    NO_APPLICABLE_REQUIREMENTS = "NO_APPLICABLE_REQUIREMENTS"
    NO_RULE_RESULTS = "NO_RULE_RESULTS"


class Operator(StrEnum):
    EQUALS = "equals"
    NOT_EQUALS = "not_equals"
    EXISTS = "exists"
    IN = "in"
    GTE = "gte"
    LTE = "lte"


class Severity(StrEnum):
    HARD = "HARD"


class LifecycleStatus(StrEnum):
    DRAFT = "DRAFT"
    IN_REVIEW = "IN_REVIEW"
    APPROVED = "APPROVED"
    RETIRED = "RETIRED"


class BindingLevel(StrEnum):
    UNVALIDATED = "UNVALIDATED"
    VALIDATED = "VALIDATED"


class SourceType(StrEnum):
    DOCUMENT = "DOCUMENT"
    HUMAN_DECLARATION = "HUMAN_DECLARATION"
    OFFICIAL_REGISTRY = "OFFICIAL_REGISTRY"


class ExtractionMethod(StrEnum):
    HUMAN_DECLARED = "HUMAN_DECLARED"
    DOCUMENT_EXTRACTED = "DOCUMENT_EXTRACTED"
    HUMAN_VERIFIED = "HUMAN_VERIFIED"
    REGISTRY_IMPORTED = "REGISTRY_IMPORTED"


class EvidenceQualification(RuleEngineModel):
    """One exact provenance pair admitted by a qualified-evidence policy."""

    source_type: SourceType
    extraction_method: ExtractionMethod

    @property
    def key(self) -> tuple[str, str]:
        return (self.source_type.value, self.extraction_method.value)


class QualifiedEvidencePolicy(RuleEngineModel):
    """Canonical allowlist of exact evidence provenance pairs."""

    allowed_qualifications: tuple[EvidenceQualification, ...] = Field(min_length=1)

    @field_validator("allowed_qualifications")
    @classmethod
    def require_exact_unique_canonical_pairs(
        cls, value: tuple[EvidenceQualification, ...]
    ) -> tuple[EvidenceQualification, ...]:
        if any(type(item) is not EvidenceQualification for item in value):
            raise ValueError("evidence qualifications require exact model instances")
        keys = tuple(item.key for item in value)
        if len(keys) != len(set(keys)):
            raise ValueError("evidence qualification pairs must be unique")
        return tuple(sorted(value, key=lambda item: item.key))

    def allows(self, evidence: EvidenceRef) -> bool:
        key = (evidence.source_type.value, evidence.extraction_method.value)
        return any(item.key == key for item in self.allowed_qualifications)


class StringValue(RuleEngineModel):
    type: Literal["string"]
    value: str


class BooleanValue(RuleEngineModel):
    type: Literal["boolean"]
    value: bool


class IntegerValue(RuleEngineModel):
    type: Literal["integer"]
    value: int


class DecimalValue(RuleEngineModel):
    type: Literal["decimal"]
    value: Decimal

    @field_validator("value", mode="before")
    @classmethod
    def parse_canonical_decimal(cls, value: object) -> Decimal:
        if isinstance(value, Decimal):
            parsed = value
        elif isinstance(value, str) and DECIMAL_PATTERN.fullmatch(value) is not None:
            try:
                parsed = Decimal(value)
            except InvalidOperation as exc:
                raise ValueError("invalid decimal value") from exc
        else:
            raise ValueError("decimal values must be canonical base-10 strings")
        if not parsed.is_finite():
            raise ValueError("decimal values must be finite")
        return parsed

    @field_serializer("value", when_used="json")
    def serialize_decimal(self, value: Decimal) -> str:
        return format(value, "f")


class DateValue(RuleEngineModel):
    type: Literal["date"]
    value: date

    @field_validator("value", mode="before")
    @classmethod
    def parse_iso_date(cls, value: object) -> date:
        if isinstance(value, datetime):
            raise ValueError("datetime values are not date values")
        if isinstance(value, date):
            return value
        if not isinstance(value, str) or DATE_PATTERN.fullmatch(value) is None:
            raise ValueError("date values must use YYYY-MM-DD")
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("invalid ISO 8601 date") from exc


type TypedValue = Annotated[
    StringValue | BooleanValue | IntegerValue | DecimalValue | DateValue,
    Field(discriminator="type"),
]
type ExpectedValue = TypedValue | tuple[TypedValue, ...] | None


class EvidenceRef(RuleEngineModel):
    evidence_id: str = Field(pattern=IDENTIFIER_PATTERN)
    source_id: str = Field(pattern=IDENTIFIER_PATTERN)
    source_type: SourceType
    document_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    document_version: str | None = Field(default=None, min_length=1)
    page: int | None = Field(default=None, ge=1)
    locator: str | None = Field(default=None, min_length=1)
    extraction_method: ExtractionMethod

    @model_validator(mode="after")
    def validate_document_provenance(self) -> EvidenceRef:
        allowed_methods = {
            SourceType.DOCUMENT: {
                ExtractionMethod.DOCUMENT_EXTRACTED,
                ExtractionMethod.HUMAN_VERIFIED,
            },
            SourceType.HUMAN_DECLARATION: {
                ExtractionMethod.HUMAN_DECLARED,
                ExtractionMethod.HUMAN_VERIFIED,
            },
            SourceType.OFFICIAL_REGISTRY: {
                ExtractionMethod.REGISTRY_IMPORTED,
                ExtractionMethod.HUMAN_VERIFIED,
            },
        }
        if self.extraction_method not in allowed_methods[self.source_type]:
            raise ValueError("extraction_method is incompatible with source_type")
        if self.source_type is SourceType.DOCUMENT:
            if self.document_id is None or self.document_version is None:
                raise ValueError("document evidence requires document_id and document_version")
            if self.page is None and self.locator is None:
                raise ValueError("document evidence requires page or locator")
        elif any(
            value is not None for value in (self.document_id, self.document_version, self.page)
        ):
            raise ValueError("non-document evidence cannot contain document coordinates")
        return self


class Observation(RuleEngineModel):
    value: TypedValue | None
    evidence: EvidenceRef
    observed_at: datetime
    effective_date: date | None = None
    observation_version: str = Field(min_length=1)

    @field_validator("observed_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("observed_at must include an explicit timezone")
        return value

    @field_validator("observation_version")
    @classmethod
    def require_non_blank_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("observation_version cannot be blank")
        return value


class Fact(RuleEngineModel):
    path: str = Field(pattern=FACT_PATH_PATTERN)
    observations: tuple[Observation, ...]

    @model_validator(mode="after")
    def require_unique_evidence_ids(self) -> Fact:
        evidence_ids = [observation.evidence.evidence_id for observation in self.observations]
        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("evidence_id must be unique within a fact")
        return self


class FactSet(RuleEngineModel):
    facts: tuple[Fact, ...]

    @model_validator(mode="after")
    def require_unique_fact_paths(self) -> FactSet:
        paths = [fact.path for fact in self.facts]
        if len(paths) != len(set(paths)):
            raise ValueError("fact paths must be unique")
        return self

    def get(self, path: str) -> Fact | None:
        return next((fact for fact in self.facts if fact.path == path), None)


class EvaluationContext(RuleEngineModel):
    as_of: date
    evaluation_id: str = Field(pattern=IDENTIFIER_PATTERN)


class NormativeReference(RuleEngineModel):
    source_id: str = Field(min_length=1)
    source_version: str = Field(min_length=1)
    locator: str = Field(min_length=1)

    @field_validator("source_id", "source_version", "locator")
    @classmethod
    def require_non_blank_fields(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("normative reference fields cannot be blank")
        return value

    @property
    def is_complete(self) -> bool:
        values = (self.source_id, self.source_version, self.locator)
        return all(value.strip() and value.strip().upper() != "PENDING" for value in values)


class RuleMessages(RuleEngineModel):
    pass_message: str = Field(min_length=1)
    fail: str = Field(min_length=1)
    unknown: str = Field(min_length=1)
    not_applicable: str = Field(min_length=1)
    conflict: str = Field(min_length=1)

    @field_validator("pass_message", "fail", "unknown", "not_applicable", "conflict")
    @classmethod
    def require_non_blank_messages(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("rule messages cannot be blank")
        return value


class AlwaysApplicability(RuleEngineModel):
    mode: Literal["always"]


class PredicateApplicability(RuleEngineModel):
    mode: Literal["predicate"]
    fact_path: str = Field(pattern=FACT_PATH_PATTERN)
    operator: Operator
    expected: ExpectedValue = None

    @model_validator(mode="after")
    def validate_operator_contract(self) -> PredicateApplicability:
        _validate_operator_expected(self.operator, self.expected)
        return self


type Applicability = Annotated[
    AlwaysApplicability | PredicateApplicability,
    Field(discriminator="mode"),
]


class Rule(RuleEngineModel):
    id: str = Field(pattern=RULE_ID_PATTERN)
    rule_version: str = Field(pattern=SEMVER_PATTERN)
    lifecycle_status: LifecycleStatus
    binding_level: BindingLevel
    title: str = Field(min_length=1)
    fact_path: str = Field(pattern=FACT_PATH_PATTERN)
    operator: Operator
    expected: ExpectedValue = None
    severity: Severity = Severity.HARD
    applicability: Applicability
    requirement_evidence_policy: QualifiedEvidencePolicy | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    applicability_evidence_policy: QualifiedEvidencePolicy | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    messages: RuleMessages
    normative_references: tuple[NormativeReference, ...]
    effective_from: date
    effective_to: date | None = None

    @field_validator("title")
    @classmethod
    def require_non_blank_title(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("rule title cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_rule_contract(self) -> Rule:
        _validate_operator_expected(self.operator, self.expected)
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot precede effective_from")
        if self.applicability_evidence_policy is not None and isinstance(
            self.applicability, AlwaysApplicability
        ):
            raise ValueError("applicability evidence policy requires predicate applicability")
        return self

    @property
    def is_executable(self) -> bool:
        return (
            self.lifecycle_status is LifecycleStatus.APPROVED
            and self.binding_level is BindingLevel.VALIDATED
            and bool(self.normative_references)
            and all(reference.is_complete for reference in self.normative_references)
        )


class RuleResult(RuleEngineModel):
    evaluation_id: str = Field(pattern=IDENTIFIER_PATTERN)
    rule_id: str = Field(pattern=RULE_ID_PATTERN)
    rule_version: str = Field(pattern=SEMVER_PATTERN)
    state: RuleState
    reason_code: ReasonCode
    evaluation_stage: RuleEvaluationStage
    severity: Severity
    message: str = Field(min_length=1)
    observed: TypedValue | None = None
    expected: ExpectedValue = None
    applicability_evidence_ids: tuple[str, ...] = ()
    used_evidence_ids: tuple[str, ...] = ()
    conflicting_evidence_ids: tuple[str, ...] = ()
    normative_references: tuple[NormativeReference, ...] = Field(min_length=1)
    as_of: date

    @model_validator(mode="after")
    def validate_state_reason_pair(self) -> RuleResult:
        allowed = {
            RuleState.PASS: {ReasonCode.PREDICATE_SATISFIED},
            RuleState.FAIL: {ReasonCode.PREDICATE_NOT_SATISFIED},
            RuleState.UNKNOWN: {
                ReasonCode.MISSING_FACT,
                ReasonCode.NULL_VALUE,
                ReasonCode.TYPE_MISMATCH,
                ReasonCode.EVIDENCE_NOT_QUALIFIED,
                ReasonCode.APPLICABILITY_UNDETERMINED,
            },
            RuleState.NOT_APPLICABLE: {
                ReasonCode.APPLICABILITY_NOT_MET,
                ReasonCode.RULE_OUTSIDE_EFFECTIVE_PERIOD,
            },
            RuleState.CONFLICT: {ReasonCode.EVIDENCE_CONFLICT},
        }
        if self.reason_code not in allowed[self.state]:
            raise ValueError("reason_code is incompatible with rule state")

        stage_reasons = {
            RuleEvaluationStage.TEMPORAL: {ReasonCode.RULE_OUTSIDE_EFFECTIVE_PERIOD},
            RuleEvaluationStage.APPLICABILITY: {
                ReasonCode.APPLICABILITY_NOT_MET,
                ReasonCode.APPLICABILITY_UNDETERMINED,
                ReasonCode.EVIDENCE_NOT_QUALIFIED,
                ReasonCode.EVIDENCE_CONFLICT,
            },
            RuleEvaluationStage.REQUIREMENT: {
                ReasonCode.PREDICATE_SATISFIED,
                ReasonCode.PREDICATE_NOT_SATISFIED,
                ReasonCode.MISSING_FACT,
                ReasonCode.NULL_VALUE,
                ReasonCode.TYPE_MISMATCH,
                ReasonCode.EVIDENCE_NOT_QUALIFIED,
                ReasonCode.EVIDENCE_CONFLICT,
            },
        }
        if self.reason_code not in stage_reasons[self.evaluation_stage]:
            raise ValueError("reason_code is incompatible with evaluation_stage")
        if self.state in {RuleState.PASS, RuleState.FAIL} and self.observed is None:
            raise ValueError("PASS and FAIL results require an observed value")
        if self.state in {RuleState.PASS, RuleState.FAIL} and (
            self.evaluation_stage is not RuleEvaluationStage.REQUIREMENT
        ):
            raise ValueError("PASS and FAIL results require the REQUIREMENT stage")
        if self.state is RuleState.CONFLICT:
            if len(self.conflicting_evidence_ids) < 2:
                raise ValueError("conflict results require at least two evidence IDs")
        elif self.conflicting_evidence_ids:
            raise ValueError("only conflict results can contain conflicting evidence IDs")
        if not self.message.strip():
            raise ValueError("message cannot be blank")

        evidence_fields = {
            "applicability_evidence_ids": self.applicability_evidence_ids,
            "used_evidence_ids": self.used_evidence_ids,
            "conflicting_evidence_ids": self.conflicting_evidence_ids,
        }
        for field_name, evidence_ids in evidence_fields.items():
            _validate_sorted_unique(field_name, evidence_ids)
        used = set(self.used_evidence_ids)
        if not set(self.applicability_evidence_ids).issubset(used):
            raise ValueError("applicability evidence must be included in used evidence")
        if not set(self.conflicting_evidence_ids).issubset(used):
            raise ValueError("conflicting evidence must be included in used evidence")
        if not all(reference.is_complete for reference in self.normative_references):
            raise ValueError("rule results require complete normative references")
        if self.state in {RuleState.PASS, RuleState.FAIL} and not self.used_evidence_ids:
            raise ValueError("PASS and FAIL results require used evidence")
        if (
            self.reason_code
            in {
                ReasonCode.NULL_VALUE,
                ReasonCode.TYPE_MISMATCH,
                ReasonCode.EVIDENCE_NOT_QUALIFIED,
            }
            and not self.used_evidence_ids
        ):
            raise ValueError(
                "NULL_VALUE, TYPE_MISMATCH and EVIDENCE_NOT_QUALIFIED require used evidence"
            )
        if (
            self.reason_code is ReasonCode.APPLICABILITY_NOT_MET
            and not self.applicability_evidence_ids
        ):
            raise ValueError("APPLICABILITY_NOT_MET requires applicability evidence")
        if (
            self.reason_code is ReasonCode.APPLICABILITY_UNDETERMINED
            and not self.applicability_evidence_ids
            and (self.observed is not None or self.used_evidence_ids)
        ):
            raise ValueError("APPLICABILITY_UNDETERMINED can omit evidence only for a missing fact")
        return self


class RuleStateCounts(RuleEngineModel):
    passed: int = Field(ge=0)
    failed: int = Field(ge=0)
    unknown: int = Field(ge=0)
    not_applicable: int = Field(ge=0)
    conflict: int = Field(ge=0)


class AggregateResult(RuleEngineModel):
    evaluation_id: str = Field(pattern=IDENTIFIER_PATTERN)
    as_of: date
    aggregate_state: AggregateState
    aggregate_reason_code: AggregateReasonCode
    total_rules: int = Field(ge=0)
    counts: RuleStateCounts
    evaluated_rule_ids: tuple[str, ...]
    blocking_rule_ids: tuple[str, ...]
    unknown_rule_ids: tuple[str, ...]
    conflicting_rule_ids: tuple[str, ...]
    applicable_rule_ids: tuple[str, ...]

    @model_validator(mode="after")
    def validate_aggregate_invariants(self) -> AggregateResult:
        count_total = (
            self.counts.passed
            + self.counts.failed
            + self.counts.unknown
            + self.counts.not_applicable
            + self.counts.conflict
        )
        if count_total != self.total_rules:
            raise ValueError("state counts must sum to total_rules")
        if len(self.evaluated_rule_ids) != self.total_rules:
            raise ValueError("evaluated_rule_ids length must equal total_rules")

        id_fields = {
            "evaluated_rule_ids": self.evaluated_rule_ids,
            "blocking_rule_ids": self.blocking_rule_ids,
            "unknown_rule_ids": self.unknown_rule_ids,
            "conflicting_rule_ids": self.conflicting_rule_ids,
            "applicable_rule_ids": self.applicable_rule_ids,
        }
        for field_name, rule_ids in id_fields.items():
            _validate_sorted_unique(field_name, rule_ids)

        evaluated = set(self.evaluated_rule_ids)
        for field_name, rule_ids in id_fields.items():
            if field_name != "evaluated_rule_ids" and not set(rule_ids).issubset(evaluated):
                raise ValueError(f"{field_name} must be a subset of evaluated_rule_ids")
        if len(self.unknown_rule_ids) != self.counts.unknown:
            raise ValueError("unknown_rule_ids must match the UNKNOWN count")
        if len(self.conflicting_rule_ids) != self.counts.conflict:
            raise ValueError("conflicting_rule_ids must match the CONFLICT count")

        if self.counts.failed:
            if self.aggregate_state is not AggregateState.NOT_ELIGIBLE:
                raise ValueError("any HARD FAIL requires NOT_ELIGIBLE")
        elif self.blocking_rule_ids:
            raise ValueError("blocking_rule_ids require at least one FAIL")

        if self.aggregate_state is AggregateState.NOT_ELIGIBLE:
            if (
                self.aggregate_reason_code is not AggregateReasonCode.HARD_FAIL_PRESENT
                or not self.blocking_rule_ids
            ):
                raise ValueError("NOT_ELIGIBLE requires HARD_FAIL_PRESENT and blocking rules")
            if len(self.blocking_rule_ids) != self.counts.failed:
                raise ValueError("all FAIL results must be blocking in the HARD-only v0")
        elif self.aggregate_state is AggregateState.ELIGIBLE:
            if self.aggregate_reason_code is not AggregateReasonCode.ALL_APPLICABLE_RULES_PASSED:
                raise ValueError("ELIGIBLE requires ALL_APPLICABLE_RULES_PASSED")
            if (
                not self.applicable_rule_ids
                or len(self.applicable_rule_ids) != self.counts.passed
                or self.counts.failed
                or self.counts.unknown
                or self.counts.conflict
            ):
                raise ValueError("ELIGIBLE requires only PASS and NOT_APPLICABLE results")
        else:
            allowed_reasons = {
                AggregateReasonCode.UNRESOLVED_RULE_RESULTS,
                AggregateReasonCode.NO_APPLICABLE_REQUIREMENTS,
                AggregateReasonCode.NO_RULE_RESULTS,
            }
            if self.aggregate_reason_code not in allowed_reasons:
                raise ValueError("NOT_DETERMINABLE has an incompatible reason code")
            if (
                self.aggregate_reason_code is AggregateReasonCode.NO_RULE_RESULTS
                and self.total_rules != 0
            ):
                raise ValueError("NO_RULE_RESULTS requires an empty result set")
            if self.aggregate_reason_code is AggregateReasonCode.NO_APPLICABLE_REQUIREMENTS and (
                self.total_rules == 0
                or self.counts.not_applicable != self.total_rules
                or self.applicable_rule_ids
            ):
                raise ValueError("NO_APPLICABLE_REQUIREMENTS requires only non-applicable rules")
            if self.aggregate_reason_code is AggregateReasonCode.UNRESOLVED_RULE_RESULTS and not (
                self.unknown_rule_ids or self.conflicting_rule_ids
            ):
                raise ValueError("UNRESOLVED_RULE_RESULTS requires unknown or conflicting rules")
        return self


def _validate_sorted_unique(field_name: str, identifiers: tuple[str, ...]) -> None:
    if identifiers != tuple(sorted(set(identifiers))):
        raise ValueError(f"{field_name} must be unique and sorted")


def _validate_operator_expected(operator: Operator, expected: ExpectedValue) -> None:
    if operator is Operator.EXISTS:
        if expected is not None:
            raise ValueError("exists does not accept an expected value")
        return

    if expected is None:
        raise ValueError(f"{operator.value} requires an expected value")

    if operator is Operator.IN:
        if not isinstance(expected, tuple) or not expected:
            raise ValueError("in requires a non-empty tuple of expected values")
        value_types = {item.type for item in expected}
        if len(value_types) != 1:
            raise ValueError("in requires homogeneous expected values")
        return

    if isinstance(expected, tuple):
        raise ValueError(f"{operator.value} requires a scalar expected value")

    if operator in {Operator.GTE, Operator.LTE} and not isinstance(
        expected, (IntegerValue, DecimalValue, DateValue)
    ):
        raise ValueError(f"{operator.value} supports only integer, decimal, or date")
