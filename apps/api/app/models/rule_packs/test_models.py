from __future__ import annotations

import re
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from afos_api.rules.models import (
    AggregateReasonCode,
    AggregateResult,
    AggregateState,
    BooleanValue,
    DateValue,
    DecimalValue,
    EvaluationContext,
    EvidenceRef,
    ExtractionMethod,
    Fact,
    FactSet,
    IntegerValue,
    NormativeReference,
    Observation,
    ReasonCode,
    RuleEvaluationStage,
    RuleResult,
    RuleState,
    RuleStateCounts,
    Severity,
    SourceType,
    StringValue,
)

IDENTIFIER_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]*$"
RULE_ID_PATTERN = r"^[A-Z0-9][A-Z0-9._-]*$"
FACT_PATH_PATTERN = r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$"
SEMVER_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"
DECIMAL_PATTERN = re.compile(r"^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$")
DATE_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
UTC_TIMESTAMP_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")


class EditorialTestModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )


def _tuple_from_list(value: object) -> object:
    return tuple(value) if isinstance(value, list) else value


def _parse_enum(value: object, enum_type):
    if isinstance(value, enum_type):
        return value
    if not isinstance(value, str):
        raise ValueError("enum values must be strings")
    try:
        return enum_type(value)
    except ValueError as exc:
        raise ValueError("unknown enum value") from exc


def _validate_date_string(value: object) -> str:
    if not isinstance(value, str) or DATE_PATTERN.fullmatch(value) is None:
        raise ValueError("date must use YYYY-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("invalid ISO date") from exc
    return value


def validate_utc_timestamp(value: object) -> str:
    if not isinstance(value, str) or UTC_TIMESTAMP_PATTERN.fullmatch(value) is None:
        raise ValueError("timestamp must use YYYY-MM-DDTHH:MM:SSZ")
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise ValueError("invalid UTC timestamp") from exc
    return value


def _to_date(value: str) -> date:
    return date.fromisoformat(value)


def _to_datetime(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _require_unique(name: str, values: tuple[object, ...]) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"{name} must be unique")


class EditorialStringValue(EditorialTestModel):
    type: Literal["string"]
    value: str

    def to_engine(self) -> StringValue:
        return StringValue(type="string", value=self.value)


class EditorialBooleanValue(EditorialTestModel):
    type: Literal["boolean"]
    value: bool

    def to_engine(self) -> BooleanValue:
        return BooleanValue(type="boolean", value=self.value)


class EditorialIntegerValue(EditorialTestModel):
    type: Literal["integer"]
    value: int

    def to_engine(self) -> IntegerValue:
        return IntegerValue(type="integer", value=self.value)


class EditorialDecimalValue(EditorialTestModel):
    type: Literal["decimal"]
    value: Decimal

    @field_validator("value", mode="before")
    @classmethod
    def parse_decimal(cls, value: object) -> Decimal:
        if not isinstance(value, str) or DECIMAL_PATTERN.fullmatch(value) is None:
            raise ValueError("decimal must be a canonical base-10 string")
        try:
            parsed = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError("invalid decimal") from exc
        if not parsed.is_finite():
            raise ValueError("decimal must be finite")
        return parsed

    @field_serializer("value", when_used="json")
    def serialize_decimal(self, value: Decimal) -> str:
        return format(value, "f")

    def to_engine(self) -> DecimalValue:
        return DecimalValue(type="decimal", value=self.value)


class EditorialDateValue(EditorialTestModel):
    type: Literal["date"]
    value: str

    @field_validator("value")
    @classmethod
    def validate_value(cls, value: str) -> str:
        return _validate_date_string(value)

    def to_engine(self) -> DateValue:
        return DateValue(type="date", value=_to_date(self.value))


EditorialTypedValue = Annotated[
    EditorialStringValue
    | EditorialBooleanValue
    | EditorialIntegerValue
    | EditorialDecimalValue
    | EditorialDateValue,
    Field(discriminator="type"),
]
EditorialExpectedValue = EditorialTypedValue | tuple[EditorialTypedValue, ...] | None


def _expected_to_engine(value: EditorialExpectedValue):
    if value is None:
        return None
    if isinstance(value, tuple):
        return tuple(item.to_engine() for item in value)
    return value.to_engine()


class EditorialEvaluationContext(EditorialTestModel):
    evaluation_id: str = Field(pattern=IDENTIFIER_PATTERN)
    as_of: str

    @field_validator("as_of")
    @classmethod
    def validate_as_of(cls, value: str) -> str:
        return _validate_date_string(value)

    def to_engine(self) -> EvaluationContext:
        return EvaluationContext(evaluation_id=self.evaluation_id, as_of=_to_date(self.as_of))


class EditorialEvidenceRef(EditorialTestModel):
    evidence_id: str = Field(pattern=IDENTIFIER_PATTERN)
    source_id: str = Field(pattern=IDENTIFIER_PATTERN)
    source_type: SourceType
    document_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    document_version: str | None = Field(default=None, min_length=1)
    page: int | None = Field(default=None, ge=1)
    locator: str | None = Field(default=None, min_length=1)
    extraction_method: ExtractionMethod

    @field_validator("source_type", mode="before")
    @classmethod
    def parse_source_type(cls, value: object) -> SourceType:
        return _parse_enum(value, SourceType)

    @field_validator("extraction_method", mode="before")
    @classmethod
    def parse_extraction_method(cls, value: object) -> ExtractionMethod:
        return _parse_enum(value, ExtractionMethod)

    def to_engine(self) -> EvidenceRef:
        return EvidenceRef(
            evidence_id=self.evidence_id,
            source_id=self.source_id,
            source_type=self.source_type,
            document_id=self.document_id,
            document_version=self.document_version,
            page=self.page,
            locator=self.locator,
            extraction_method=self.extraction_method,
        )


class EditorialObservation(EditorialTestModel):
    value: EditorialTypedValue | None
    evidence: EditorialEvidenceRef
    observed_at: str
    effective_date: str | None = None
    observation_version: str = Field(min_length=1)

    @field_validator("observed_at")
    @classmethod
    def validate_observed_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @field_validator("effective_date")
    @classmethod
    def validate_effective_date(cls, value: str | None) -> str | None:
        return None if value is None else _validate_date_string(value)

    @field_validator("observation_version")
    @classmethod
    def validate_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("observation_version cannot be blank")
        return value

    def to_engine(self) -> Observation:
        return Observation(
            value=None if self.value is None else self.value.to_engine(),
            evidence=self.evidence.to_engine(),
            observed_at=_to_datetime(self.observed_at),
            effective_date=(None if self.effective_date is None else _to_date(self.effective_date)),
            observation_version=self.observation_version,
        )


class EditorialFact(EditorialTestModel):
    path: str = Field(pattern=FACT_PATH_PATTERN)
    observations: tuple[EditorialObservation, ...]

    @field_validator("observations", mode="before")
    @classmethod
    def parse_observations(cls, value: object) -> object:
        return _tuple_from_list(value)

    @model_validator(mode="after")
    def validate_evidence_ids(self) -> EditorialFact:
        _require_unique(
            "observation evidence IDs",
            tuple(item.evidence.evidence_id for item in self.observations),
        )
        return self

    def to_engine(self) -> Fact:
        observations = tuple(
            item.to_engine()
            for item in sorted(self.observations, key=lambda item: item.evidence.evidence_id)
        )
        return Fact(path=self.path, observations=observations)


class EditorialFactSet(EditorialTestModel):
    facts: tuple[EditorialFact, ...]

    @field_validator("facts", mode="before")
    @classmethod
    def parse_facts(cls, value: object) -> object:
        return _tuple_from_list(value)

    @model_validator(mode="after")
    def validate_uniqueness(self) -> EditorialFactSet:
        _require_unique("fact paths", tuple(item.path for item in self.facts))
        evidence_ids = tuple(
            observation.evidence.evidence_id
            for fact in self.facts
            for observation in fact.observations
        )
        _require_unique("test-case evidence IDs", evidence_ids)
        return self

    @property
    def evidence_ids(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                observation.evidence.evidence_id
                for fact in self.facts
                for observation in fact.observations
            )
        )

    def to_engine(self) -> FactSet:
        return FactSet(
            facts=tuple(item.to_engine() for item in sorted(self.facts, key=lambda x: x.path))
        )


class EditorialNormativeReference(EditorialTestModel):
    source_id: str = Field(min_length=1)
    source_version: str = Field(min_length=1)
    locator: str = Field(min_length=1)

    @field_validator("source_id", "source_version", "locator")
    @classmethod
    def validate_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("normative reference fields cannot be blank")
        return value

    @property
    def key(self) -> tuple[str, str, str]:
        return self.source_id, self.source_version, self.locator

    def to_engine(self) -> NormativeReference:
        return NormativeReference(
            source_id=self.source_id,
            source_version=self.source_version,
            locator=self.locator,
        )


class EditorialExpectedRuleResult(EditorialTestModel):
    evaluation_id: str = Field(pattern=IDENTIFIER_PATTERN)
    rule_id: str = Field(pattern=RULE_ID_PATTERN)
    rule_version: str = Field(pattern=SEMVER_PATTERN)
    state: RuleState
    reason_code: ReasonCode
    evaluation_stage: RuleEvaluationStage
    severity: Severity
    message: str = Field(min_length=1)
    observed: EditorialTypedValue | None = None
    expected: EditorialExpectedValue = None
    applicability_evidence_ids: tuple[str, ...] = ()
    used_evidence_ids: tuple[str, ...] = ()
    conflicting_evidence_ids: tuple[str, ...] = ()
    normative_references: tuple[EditorialNormativeReference, ...] = Field(min_length=1)
    as_of: str

    @field_validator("state", mode="before")
    @classmethod
    def parse_state(cls, value: object) -> RuleState:
        return _parse_enum(value, RuleState)

    @field_validator("reason_code", mode="before")
    @classmethod
    def parse_reason(cls, value: object) -> ReasonCode:
        return _parse_enum(value, ReasonCode)

    @field_validator("evaluation_stage", mode="before")
    @classmethod
    def parse_stage(cls, value: object) -> RuleEvaluationStage:
        return _parse_enum(value, RuleEvaluationStage)

    @field_validator("severity", mode="before")
    @classmethod
    def parse_severity(cls, value: object) -> Severity:
        return _parse_enum(value, Severity)

    @field_validator(
        "expected",
        "applicability_evidence_ids",
        "used_evidence_ids",
        "conflicting_evidence_ids",
        "normative_references",
        mode="before",
    )
    @classmethod
    def parse_sequences(cls, value: object) -> object:
        return _tuple_from_list(value)

    @field_validator("as_of")
    @classmethod
    def validate_as_of(cls, value: str) -> str:
        return _validate_date_string(value)

    @model_validator(mode="after")
    def validate_unique_sets(self) -> EditorialExpectedRuleResult:
        for name, values in (
            ("applicability evidence IDs", self.applicability_evidence_ids),
            ("used evidence IDs", self.used_evidence_ids),
            ("conflicting evidence IDs", self.conflicting_evidence_ids),
        ):
            _require_unique(name, values)
        _require_unique(
            "normative references", tuple(item.key for item in self.normative_references)
        )
        return self

    def to_engine(self) -> RuleResult:
        return RuleResult(
            evaluation_id=self.evaluation_id,
            rule_id=self.rule_id,
            rule_version=self.rule_version,
            state=self.state,
            reason_code=self.reason_code,
            evaluation_stage=self.evaluation_stage,
            severity=self.severity,
            message=self.message,
            observed=None if self.observed is None else self.observed.to_engine(),
            expected=_expected_to_engine(self.expected),
            applicability_evidence_ids=tuple(sorted(self.applicability_evidence_ids)),
            used_evidence_ids=tuple(sorted(self.used_evidence_ids)),
            conflicting_evidence_ids=tuple(sorted(self.conflicting_evidence_ids)),
            normative_references=tuple(
                item.to_engine()
                for item in sorted(self.normative_references, key=lambda item: item.key)
            ),
            as_of=_to_date(self.as_of),
        )


class EditorialExpectedRuleStateCounts(EditorialTestModel):
    passed: int = Field(ge=0)
    failed: int = Field(ge=0)
    unknown: int = Field(ge=0)
    not_applicable: int = Field(ge=0)
    conflict: int = Field(ge=0)

    def to_engine(self) -> RuleStateCounts:
        return RuleStateCounts(**self.model_dump())


class EditorialExpectedAggregateResult(EditorialTestModel):
    evaluation_id: str = Field(pattern=IDENTIFIER_PATTERN)
    as_of: str
    aggregate_state: AggregateState
    aggregate_reason_code: AggregateReasonCode
    total_rules: int = Field(ge=0)
    counts: EditorialExpectedRuleStateCounts
    evaluated_rule_ids: tuple[str, ...]
    blocking_rule_ids: tuple[str, ...]
    unknown_rule_ids: tuple[str, ...]
    conflicting_rule_ids: tuple[str, ...]
    applicable_rule_ids: tuple[str, ...]

    @field_validator("as_of")
    @classmethod
    def validate_as_of(cls, value: str) -> str:
        return _validate_date_string(value)

    @field_validator("aggregate_state", mode="before")
    @classmethod
    def parse_state(cls, value: object) -> AggregateState:
        return _parse_enum(value, AggregateState)

    @field_validator("aggregate_reason_code", mode="before")
    @classmethod
    def parse_reason(cls, value: object) -> AggregateReasonCode:
        return _parse_enum(value, AggregateReasonCode)

    @field_validator(
        "evaluated_rule_ids",
        "blocking_rule_ids",
        "unknown_rule_ids",
        "conflicting_rule_ids",
        "applicable_rule_ids",
        mode="before",
    )
    @classmethod
    def parse_ids(cls, value: object) -> object:
        return _tuple_from_list(value)

    @model_validator(mode="after")
    def validate_unique_ids(self) -> EditorialExpectedAggregateResult:
        for name, values in (
            ("evaluated rule IDs", self.evaluated_rule_ids),
            ("blocking rule IDs", self.blocking_rule_ids),
            ("unknown rule IDs", self.unknown_rule_ids),
            ("conflicting rule IDs", self.conflicting_rule_ids),
            ("applicable rule IDs", self.applicable_rule_ids),
        ):
            _require_unique(name, values)
        return self

    def to_engine(self) -> AggregateResult:
        return AggregateResult(
            evaluation_id=self.evaluation_id,
            as_of=_to_date(self.as_of),
            aggregate_state=self.aggregate_state,
            aggregate_reason_code=self.aggregate_reason_code,
            total_rules=self.total_rules,
            counts=self.counts.to_engine(),
            evaluated_rule_ids=tuple(sorted(self.evaluated_rule_ids)),
            blocking_rule_ids=tuple(sorted(self.blocking_rule_ids)),
            unknown_rule_ids=tuple(sorted(self.unknown_rule_ids)),
            conflicting_rule_ids=tuple(sorted(self.conflicting_rule_ids)),
            applicable_rule_ids=tuple(sorted(self.applicable_rule_ids)),
        )


class EditorialRuleTestCase(EditorialTestModel):
    test_case_id: str = Field(pattern=IDENTIFIER_PATTERN)
    rule_id: str = Field(pattern=RULE_ID_PATTERN)
    rule_version: str = Field(pattern=SEMVER_PATTERN)
    evaluation_context: EditorialEvaluationContext
    facts: EditorialFactSet
    expected_result: EditorialExpectedRuleResult

    @model_validator(mode="after")
    def validate_correlation_identity(self) -> EditorialRuleTestCase:
        if not (
            self.test_case_id
            == self.evaluation_context.evaluation_id
            == self.expected_result.evaluation_id
        ):
            raise ValueError("test case and evaluation identities must match")
        return self


class EditorialAggregateTestCase(EditorialTestModel):
    test_case_id: str = Field(pattern=IDENTIFIER_PATTERN)
    evaluation_context: EditorialEvaluationContext
    facts: EditorialFactSet
    expected_result: EditorialExpectedAggregateResult

    @model_validator(mode="after")
    def validate_correlation_identity(self) -> EditorialAggregateTestCase:
        if not (
            self.test_case_id
            == self.evaluation_context.evaluation_id
            == self.expected_result.evaluation_id
        ):
            raise ValueError("test case and evaluation identities must match")
        return self


class EditorialRuleTestSuiteV0(EditorialTestModel):
    schema_version: Literal["afos.rule-test-suite/v0"]
    suite_id: str = Field(pattern=IDENTIFIER_PATTERN)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN)
    pack_version: str = Field(pattern=SEMVER_PATTERN)
    cases: tuple[EditorialRuleTestCase, ...] = Field(min_length=1, max_length=64)

    @field_validator("cases", mode="before")
    @classmethod
    def parse_cases(cls, value: object) -> object:
        return _tuple_from_list(value)

    @model_validator(mode="after")
    def validate_case_ids(self) -> EditorialRuleTestSuiteV0:
        _require_unique("test case IDs", tuple(item.test_case_id for item in self.cases))
        return self


class EditorialAggregateTestSuiteV0(EditorialTestModel):
    schema_version: Literal["afos.aggregate-test-suite/v0"]
    suite_id: str = Field(pattern=IDENTIFIER_PATTERN)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN)
    pack_version: str = Field(pattern=SEMVER_PATTERN)
    cases: tuple[EditorialAggregateTestCase, ...] = Field(min_length=1, max_length=64)

    @field_validator("cases", mode="before")
    @classmethod
    def parse_cases(cls, value: object) -> object:
        return _tuple_from_list(value)

    @model_validator(mode="after")
    def validate_case_ids(self) -> EditorialAggregateTestSuiteV0:
        _require_unique("test case IDs", tuple(item.test_case_id for item in self.cases))
        return self


EditorialTestSuite = EditorialRuleTestSuiteV0 | EditorialAggregateTestSuiteV0
