from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from app.models.rules import (
    AlwaysApplicability,
    BindingLevel,
    BooleanValue,
    DateValue,
    DecimalValue,
    EvidenceQualification,
    ExtractionMethod,
    IntegerValue,
    LifecycleStatus,
    NormativeReference,
    Operator,
    PredicateApplicability,
    QualifiedEvidencePolicy,
    Rule,
    RuleMessages,
    Severity,
    SourceType,
    StringValue,
)

SEMVER_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"
IDENTIFIER_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]*$"
RULE_ID_PATTERN = r"^[A-Z0-9][A-Z0-9._-]*$"
FACT_PATH_PATTERN = r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$"
SOURCE_TYPE_PATTERN = r"^[A-Z][A-Z0-9_]*$"
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
DECIMAL_PATTERN = re.compile(r"^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$")
DATE_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


class RulePackModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class IssueSeverity(StrEnum):
    ERROR = "ERROR"
    WARNING = "WARNING"


class IssueCode(StrEnum):
    PUBLICATION_GATE_NOT_EVALUATED = "PUBLICATION_GATE_NOT_EVALUATED"
    TEST_VECTOR_CONTENT_NOT_EVALUATED = "TEST_VECTOR_CONTENT_NOT_EVALUATED"
    NON_DRAFT_ARTIFACT_UNSUPPORTED = "NON_DRAFT_ARTIFACT_UNSUPPORTED"
    ROOT_NOT_FOUND = "ROOT_NOT_FOUND"
    ROOT_NOT_DIRECTORY = "ROOT_NOT_DIRECTORY"
    ROOT_UNSAFE = "ROOT_UNSAFE"
    PATH_INVALID = "PATH_INVALID"
    PATH_TRAVERSAL = "PATH_TRAVERSAL"
    SYMLINK_FORBIDDEN = "SYMLINK_FORBIDDEN"
    FILE_EXTENSION_FORBIDDEN = "FILE_EXTENSION_FORBIDDEN"
    FILE_MISSING = "FILE_MISSING"
    FILE_ORPHAN = "FILE_ORPHAN"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    FILE_COUNT_EXCEEDED = "FILE_COUNT_EXCEEDED"
    PACK_TOO_LARGE = "PACK_TOO_LARGE"
    UTF8_INVALID = "UTF8_INVALID"
    UTF8_BOM_FORBIDDEN = "UTF8_BOM_FORBIDDEN"
    YAML_MALFORMED = "YAML_MALFORMED"
    YAML_MULTIPLE_DOCUMENTS = "YAML_MULTIPLE_DOCUMENTS"
    YAML_TAG_FORBIDDEN = "YAML_TAG_FORBIDDEN"
    YAML_ANCHOR_FORBIDDEN = "YAML_ANCHOR_FORBIDDEN"
    YAML_ALIAS_FORBIDDEN = "YAML_ALIAS_FORBIDDEN"
    YAML_MERGE_KEY_FORBIDDEN = "YAML_MERGE_KEY_FORBIDDEN"
    YAML_DUPLICATE_KEY = "YAML_DUPLICATE_KEY"
    YAML_DEPTH_EXCEEDED = "YAML_DEPTH_EXCEEDED"
    YAML_NODE_COUNT_EXCEEDED = "YAML_NODE_COUNT_EXCEEDED"
    SCHEMA_INVALID = "SCHEMA_INVALID"
    SOURCE_HASH_MISMATCH = "SOURCE_HASH_MISMATCH"
    SOURCE_HASH_PENDING = "SOURCE_HASH_PENDING"
    DUPLICATE_FILE_PATH = "DUPLICATE_FILE_PATH"
    DUPLICATE_RULE_ID = "DUPLICATE_RULE_ID"
    DUPLICATE_RULE_ID_VERSION = "DUPLICATE_RULE_ID_VERSION"
    RULE_IDENTITY_MISMATCH = "RULE_IDENTITY_MISMATCH"
    MEASURE_ID_MISMATCH = "MEASURE_ID_MISMATCH"
    EFFECTIVE_PERIOD_MISMATCH = "EFFECTIVE_PERIOD_MISMATCH"
    DUPLICATE_SOURCE = "DUPLICATE_SOURCE"
    SOURCE_REFERENCE_NOT_FOUND = "SOURCE_REFERENCE_NOT_FOUND"
    SOURCE_PENDING = "SOURCE_PENDING"
    DUPLICATE_INTERPRETATION = "DUPLICATE_INTERPRETATION"
    INTERPRETATION_NOT_FOUND = "INTERPRETATION_NOT_FOUND"
    INTERPRETATION_VERSION_MISMATCH = "INTERPRETATION_VERSION_MISMATCH"
    INTERPRETATION_SOURCE_NOT_FOUND = "INTERPRETATION_SOURCE_NOT_FOUND"
    INTERPRETATION_NOT_APPROVED = "INTERPRETATION_NOT_APPROVED"
    RULE_SOURCE_NOT_LINKED_BY_INTERPRETATION = "RULE_SOURCE_NOT_LINKED_BY_INTERPRETATION"
    ISSUE_LIMIT_EXCEEDED = "ISSUE_LIMIT_EXCEEDED"


class SourceVerificationStatus(StrEnum):
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"


class DeclaredPathError(ValueError):
    def __init__(self, code: IssueCode, safe_message: str) -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message


def validate_safe_relative_path(
    value: str,
    *,
    required_directory: str | None = None,
    require_yaml: bool = False,
) -> str:
    if not value or not value.isascii():
        raise DeclaredPathError(IssueCode.PATH_INVALID, "path must be non-empty ASCII")
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise DeclaredPathError(
            IssueCode.PATH_INVALID, "path contains forbidden control characters"
        )
    segments = value.split("/")
    if ".." in segments:
        raise DeclaredPathError(IssueCode.PATH_TRAVERSAL, "path traversal is forbidden")
    if (
        "\\" in value
        or "%" in value
        or value.startswith("/")
        or value.startswith("//")
        or (len(value) >= 2 and value[1] == ":")
        or any(segment in {"", "."} for segment in segments)
        or PurePosixPath(value).is_absolute()
    ):
        raise DeclaredPathError(IssueCode.PATH_INVALID, "path is not an allowed relative path")
    if require_yaml and not value.endswith(".yaml"):
        raise DeclaredPathError(
            IssueCode.FILE_EXTENSION_FORBIDDEN, "editorial documents must use .yaml"
        )
    if required_directory is not None and not value.startswith(f"{required_directory}/"):
        raise DeclaredPathError(
            IssueCode.PATH_INVALID, "artifact is outside its required directory"
        )
    return value


def _non_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("value cannot be blank")
    return value


def _parse_enum(value: object, enum_type: type[StrEnum]) -> StrEnum:
    if isinstance(value, enum_type):
        return value
    if not isinstance(value, str):
        raise ValueError("enum value must be a string")
    try:
        return enum_type(value)
    except ValueError as exc:
        raise ValueError("unknown enum value") from exc


def _parse_date(value: object) -> date:
    if not isinstance(value, str) or DATE_PATTERN.fullmatch(value) is None:
        raise ValueError("date must use YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("invalid ISO date") from exc


def _tuple_from_list(value: object) -> object:
    if isinstance(value, list):
        return tuple(value)
    return value


class FileDeclaration(RulePackModel):
    path: str
    source_sha256: str

    @field_validator("path")
    @classmethod
    def validate_path_shape(cls, value: str) -> str:
        return validate_safe_relative_path(value, require_yaml=True)

    @field_validator("source_sha256")
    @classmethod
    def validate_source_hash(cls, value: str) -> str:
        if value != "PENDING" and SHA256_PATTERN.fullmatch(value) is None:
            raise ValueError("source_sha256 must be PENDING or lowercase SHA-256")
        return value


class RuleFileDeclaration(FileDeclaration):
    rule_id: str = Field(pattern=RULE_ID_PATTERN)
    rule_version: str = Field(pattern=SEMVER_PATTERN)

    @field_validator("path")
    @classmethod
    def validate_rule_path(cls, value: str) -> str:
        return validate_safe_relative_path(value, required_directory="rules", require_yaml=True)


class TestVectorFileDeclaration(FileDeclaration):
    @field_validator("path")
    @classmethod
    def validate_test_path(cls, value: str) -> str:
        return validate_safe_relative_path(value, required_directory="tests", require_yaml=True)


class NormativeSource(RulePackModel):
    source_id: str = Field(pattern=IDENTIFIER_PATTERN)
    source_version: str = Field(min_length=1)
    title: str = Field(min_length=1)
    source_type: str = Field(pattern=SOURCE_TYPE_PATTERN)
    official_uri: str | None
    publication_date: date | None = None
    retrieved_at: datetime | None = None
    verification_status: SourceVerificationStatus
    content_sha256: str

    @field_validator("source_version", "title")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        return _non_blank(value)

    @field_validator("official_uri")
    @classmethod
    def validate_official_uri(cls, value: str | None) -> str | None:
        if value is None or value == "PENDING":
            return value
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
        ):
            raise ValueError("official_uri must be an absolute credential-free HTTPS URI")
        return value

    @field_validator("publication_date", mode="before")
    @classmethod
    def parse_publication_date(cls, value: object) -> object:
        return None if value is None else _parse_date(value)

    @field_validator("retrieved_at", mode="before")
    @classmethod
    def parse_retrieved_at(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("retrieved_at must be an ISO datetime string")
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("retrieved_at must be an ISO datetime string") from exc
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("retrieved_at must include a timezone")
        return parsed

    @field_validator("verification_status", mode="before")
    @classmethod
    def parse_verification_status(cls, value: object) -> SourceVerificationStatus:
        return SourceVerificationStatus(_parse_enum(value, SourceVerificationStatus))

    @field_validator("content_sha256")
    @classmethod
    def validate_content_hash(cls, value: str) -> str:
        if value != "PENDING" and SHA256_PATTERN.fullmatch(value) is None:
            raise ValueError("content_sha256 must be PENDING or lowercase SHA-256")
        return value


class InterpretationSourceRef(RulePackModel):
    source_id: str = Field(pattern=IDENTIFIER_PATTERN)
    source_version: str = Field(min_length=1)
    locator: str = Field(min_length=1)

    @field_validator("source_version", "locator")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        return _non_blank(value)


class EditorialInterpretation(RulePackModel):
    interpretation_id: str = Field(pattern=IDENTIFIER_PATTERN)
    interpretation_version: str = Field(pattern=SEMVER_PATTERN)
    title: str = Field(min_length=1)
    status: LifecycleStatus
    source_refs: tuple[InterpretationSourceRef, ...] = Field(min_length=1)
    rationale: str = Field(min_length=1)
    authored_by: str = Field(pattern=IDENTIFIER_PATTERN)
    reviewed_by: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    decision_record_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)

    @field_validator("source_refs", mode="before")
    @classmethod
    def parse_source_refs(cls, value: object) -> object:
        return _tuple_from_list(value)

    @field_validator("status", mode="before")
    @classmethod
    def parse_status(cls, value: object) -> LifecycleStatus:
        return LifecycleStatus(_parse_enum(value, LifecycleStatus))

    @field_validator("title", "rationale")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        return _non_blank(value)

    @model_validator(mode="after")
    def validate_review_and_sources(self) -> EditorialInterpretation:
        source_keys = [
            (reference.source_id, reference.source_version, reference.locator)
            for reference in self.source_refs
        ]
        if len(source_keys) != len(set(source_keys)):
            raise ValueError("interpretation source references must be unique")
        if self.status is LifecycleStatus.APPROVED:
            if self.reviewed_by is None or self.decision_record_id is None:
                raise ValueError("approved interpretation requires review metadata")
            if self.authored_by == self.reviewed_by:
                raise ValueError("approved interpretation author and reviewer must differ")
        return self


class EditorialStringValue(RulePackModel):
    type: Literal["string"]
    value: str

    def to_engine(self) -> StringValue:
        return StringValue(type="string", value=self.value)


class EditorialBooleanValue(RulePackModel):
    type: Literal["boolean"]
    value: bool

    def to_engine(self) -> BooleanValue:
        return BooleanValue(type="boolean", value=self.value)


class EditorialIntegerValue(RulePackModel):
    type: Literal["integer"]
    value: int

    def to_engine(self) -> IntegerValue:
        return IntegerValue(type="integer", value=self.value)


class EditorialDecimalValue(RulePackModel):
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


class EditorialDateValue(RulePackModel):
    type: Literal["date"]
    value: date

    @field_validator("value", mode="before")
    @classmethod
    def parse_date(cls, value: object) -> date:
        return _parse_date(value)

    def to_engine(self) -> DateValue:
        return DateValue(type="date", value=self.value)


EditorialTypedValue = Annotated[
    EditorialStringValue
    | EditorialBooleanValue
    | EditorialIntegerValue
    | EditorialDecimalValue
    | EditorialDateValue,
    Field(discriminator="type"),
]
EditorialExpectedValue = EditorialTypedValue | tuple[EditorialTypedValue, ...] | None


class EditorialEvidenceQualification(RulePackModel):
    source_type: SourceType
    extraction_method: ExtractionMethod

    @field_validator("source_type", mode="before")
    @classmethod
    def parse_source_type(cls, value: object) -> SourceType:
        if type(value) is SourceType:
            return value
        if type(value) is not str:
            raise ValueError("source_type must be an exact string or enum")
        return SourceType(value)

    @field_validator("extraction_method", mode="before")
    @classmethod
    def parse_extraction_method(cls, value: object) -> ExtractionMethod:
        if type(value) is ExtractionMethod:
            return value
        if type(value) is not str:
            raise ValueError("extraction_method must be an exact string or enum")
        return ExtractionMethod(value)

    @property
    def key(self) -> tuple[str, str]:
        return (self.source_type.value, self.extraction_method.value)

    def to_engine(self) -> EvidenceQualification:
        return EvidenceQualification(
            source_type=self.source_type,
            extraction_method=self.extraction_method,
        )


class EditorialQualifiedEvidencePolicy(RulePackModel):
    allowed_qualifications: tuple[EditorialEvidenceQualification, ...] = Field(min_length=1)

    @field_validator("allowed_qualifications", mode="before")
    @classmethod
    def parse_qualifications(cls, value: object) -> object:
        return _tuple_from_list(value)

    @field_validator("allowed_qualifications")
    @classmethod
    def require_exact_unique_canonical_pairs(
        cls, value: tuple[EditorialEvidenceQualification, ...]
    ) -> tuple[EditorialEvidenceQualification, ...]:
        if any(type(item) is not EditorialEvidenceQualification for item in value):
            raise ValueError("evidence qualifications require exact model instances")
        keys = tuple(item.key for item in value)
        if len(keys) != len(set(keys)):
            raise ValueError("evidence qualification pairs must be unique")
        return tuple(sorted(value, key=lambda item: item.key))

    def to_engine(self) -> QualifiedEvidencePolicy:
        return QualifiedEvidencePolicy(
            allowed_qualifications=tuple(item.to_engine() for item in self.allowed_qualifications)
        )


class EditorialNormativeReference(RulePackModel):
    source_id: str = Field(min_length=1)
    source_version: str = Field(min_length=1)
    locator: str = Field(min_length=1)

    @field_validator("source_id", "source_version", "locator")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        return _non_blank(value)

    def to_engine(self) -> NormativeReference:
        return NormativeReference(
            source_id=self.source_id,
            source_version=self.source_version,
            locator=self.locator,
        )


class EditorialRuleMessages(RulePackModel):
    pass_message: str = Field(min_length=1)
    fail: str = Field(min_length=1)
    unknown: str = Field(min_length=1)
    not_applicable: str = Field(min_length=1)
    conflict: str = Field(min_length=1)

    @field_validator("pass_message", "fail", "unknown", "not_applicable", "conflict")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        return _non_blank(value)

    def to_engine(self) -> RuleMessages:
        return RuleMessages(**self.model_dump())


class EditorialAlwaysApplicability(RulePackModel):
    mode: Literal["always"]

    def to_engine(self) -> AlwaysApplicability:
        return AlwaysApplicability(mode="always")


class EditorialPredicateApplicability(RulePackModel):
    mode: Literal["predicate"]
    fact_path: str = Field(pattern=FACT_PATH_PATTERN)
    operator: Operator
    expected: EditorialExpectedValue = None

    @field_validator("operator", mode="before")
    @classmethod
    def parse_operator(cls, value: object) -> Operator:
        return Operator(_parse_enum(value, Operator))

    @field_validator("expected", mode="before")
    @classmethod
    def parse_expected_list(cls, value: object) -> object:
        return _tuple_from_list(value)

    def to_engine(self) -> PredicateApplicability:
        return PredicateApplicability(
            mode="predicate",
            fact_path=self.fact_path,
            operator=self.operator,
            expected=_expected_to_engine(self.expected),
        )


EditorialApplicability = Annotated[
    EditorialAlwaysApplicability | EditorialPredicateApplicability,
    Field(discriminator="mode"),
]


class EditorialRule(RulePackModel):
    schema_version: Literal["afos.rule/v0"]
    id: str = Field(pattern=RULE_ID_PATTERN)
    rule_version: str = Field(pattern=SEMVER_PATTERN)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN)
    interpretation_id: str = Field(pattern=IDENTIFIER_PATTERN)
    interpretation_version: str = Field(pattern=SEMVER_PATTERN)
    lifecycle_status: LifecycleStatus
    binding_level: BindingLevel
    title: str = Field(min_length=1)
    fact_path: str = Field(pattern=FACT_PATH_PATTERN)
    operator: Operator
    expected: EditorialExpectedValue = None
    severity: Severity = Severity.HARD
    applicability: EditorialApplicability
    requirement_evidence_policy: EditorialQualifiedEvidencePolicy | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    applicability_evidence_policy: EditorialQualifiedEvidencePolicy | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    messages: EditorialRuleMessages
    normative_references: tuple[EditorialNormativeReference, ...] = Field(min_length=1)
    effective_from: date
    effective_to: date | None = None

    @field_validator("lifecycle_status", mode="before")
    @classmethod
    def parse_lifecycle(cls, value: object) -> LifecycleStatus:
        return LifecycleStatus(_parse_enum(value, LifecycleStatus))

    @field_validator("binding_level", mode="before")
    @classmethod
    def parse_binding(cls, value: object) -> BindingLevel:
        return BindingLevel(_parse_enum(value, BindingLevel))

    @field_validator("operator", mode="before")
    @classmethod
    def parse_operator(cls, value: object) -> Operator:
        return Operator(_parse_enum(value, Operator))

    @field_validator("severity", mode="before")
    @classmethod
    def parse_severity(cls, value: object) -> Severity:
        return Severity(_parse_enum(value, Severity))

    @field_validator("expected", "normative_references", mode="before")
    @classmethod
    def parse_sequences(cls, value: object) -> object:
        return _tuple_from_list(value)

    @field_validator("effective_from", mode="before")
    @classmethod
    def parse_effective_from(cls, value: object) -> date:
        return _parse_date(value)

    @field_validator("effective_to", mode="before")
    @classmethod
    def parse_effective_to(cls, value: object) -> object:
        return None if value is None else _parse_date(value)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return _non_blank(value)

    @model_validator(mode="after")
    def validate_period(self) -> EditorialRule:
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot precede effective_from")
        if self.applicability_evidence_policy is not None and isinstance(
            self.applicability, EditorialAlwaysApplicability
        ):
            raise ValueError("applicability evidence policy requires predicate applicability")
        reference_keys = [
            (reference.source_id, reference.source_version, reference.locator)
            for reference in self.normative_references
        ]
        if len(reference_keys) != len(set(reference_keys)):
            raise ValueError("normative references must be unique")
        return self

    def to_engine(self) -> Rule:
        applicability = self.applicability.to_engine()
        return Rule(
            id=self.id,
            rule_version=self.rule_version,
            lifecycle_status=self.lifecycle_status,
            binding_level=self.binding_level,
            title=self.title,
            fact_path=self.fact_path,
            operator=self.operator,
            expected=_expected_to_engine(self.expected),
            severity=self.severity,
            applicability=applicability,
            requirement_evidence_policy=(
                None
                if self.requirement_evidence_policy is None
                else self.requirement_evidence_policy.to_engine()
            ),
            applicability_evidence_policy=(
                None
                if self.applicability_evidence_policy is None
                else self.applicability_evidence_policy.to_engine()
            ),
            messages=self.messages.to_engine(),
            normative_references=tuple(
                reference.to_engine() for reference in self.normative_references
            ),
            effective_from=self.effective_from,
            effective_to=self.effective_to,
        )


class DraftRulePackManifest(RulePackModel):
    schema_version: Literal["afos.rule-pack/v0"]
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN)
    pack_version: str = Field(pattern=SEMVER_PATTERN)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN)
    measure_version: str = Field(min_length=1, max_length=100)
    country: str = Field(pattern=r"^[A-Z]{2}$")
    jurisdiction: str = Field(pattern=r"^[A-Z]{2}(?:-[A-Z0-9]{1,3})?$")
    locale: str = Field(pattern=r"^[a-z]{2}-[A-Z]{2}$")
    title: str = Field(min_length=1)
    lifecycle_status: LifecycleStatus
    binding_level: BindingLevel
    effective_from: date | None
    effective_to: date | None
    measure_owner: str = Field(pattern=IDENTIFIER_PATTERN)
    reviewer: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    normative_sources: tuple[NormativeSource, ...]
    interpretations: tuple[EditorialInterpretation, ...]
    rule_files: tuple[RuleFileDeclaration, ...]
    test_vector_files: tuple[TestVectorFileDeclaration, ...]

    @field_validator("lifecycle_status", mode="before")
    @classmethod
    def parse_lifecycle(cls, value: object) -> LifecycleStatus:
        return LifecycleStatus(_parse_enum(value, LifecycleStatus))

    @field_validator("binding_level", mode="before")
    @classmethod
    def parse_binding(cls, value: object) -> BindingLevel:
        return BindingLevel(_parse_enum(value, BindingLevel))

    @field_validator("effective_from", "effective_to", mode="before")
    @classmethod
    def parse_effective_dates(cls, value: object) -> object:
        return None if value is None else _parse_date(value)

    @field_validator(
        "normative_sources",
        "interpretations",
        "rule_files",
        "test_vector_files",
        mode="before",
    )
    @classmethod
    def parse_collections(cls, value: object) -> object:
        return _tuple_from_list(value)

    @field_validator("measure_version", "title")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        return _non_blank(value)

    @model_validator(mode="after")
    def validate_period(self) -> DraftRulePackManifest:
        if (
            self.effective_from is not None
            and self.effective_to is not None
            and self.effective_to < self.effective_from
        ):
            raise ValueError("effective_to cannot precede effective_from")
        if self.lifecycle_status is not LifecycleStatus.DRAFT and self.effective_from is None:
            raise ValueError("non-draft manifest requires effective_from")
        return self


class CompiledEditorialRule(RulePackModel):
    rule: Rule
    measure_id: str
    interpretation_id: str
    interpretation_version: str
    source_file: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    semantic_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def enforce_draft_boundary(self) -> CompiledEditorialRule:
        validate_safe_relative_path(self.source_file, required_directory="rules", require_yaml=True)
        if (
            self.rule.lifecycle_status is not LifecycleStatus.DRAFT
            or self.rule.binding_level is not BindingLevel.UNVALIDATED
            or self.rule.is_executable
        ):
            raise ValueError("compiled editorial rules must be DRAFT and UNVALIDATED")
        return self


class ValidationIssue(RulePackModel):
    source_file: str
    field_path: str
    issue_code: IssueCode
    severity: IssueSeverity
    message: str
    rule_id: str | None = None

    @field_validator("source_file")
    @classmethod
    def validate_relative_source_file(cls, value: str) -> str:
        return validate_safe_relative_path(value)

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        return _non_blank(value)


class ArtifactDigest(RulePackModel):
    source_file: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    semantic_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @field_validator("source_file")
    @classmethod
    def validate_relative_source_file(cls, value: str) -> str:
        return validate_safe_relative_path(value)


class ValidationReport(RulePackModel):
    schema_version: Literal["afos.validation-report/v0"] = "afos.validation-report/v0"
    pack_id: str | None = None
    pack_version: str | None = None
    is_structurally_valid: bool
    publication_gate_evaluated: Literal[False] = False
    is_publishable: Literal[False] = False
    is_executable: Literal[False] = False
    error_count: int = Field(ge=0)
    warning_count: int = Field(ge=0)
    issues: tuple[ValidationIssue, ...]
    artifact_digests: tuple[ArtifactDigest, ...]
    pack_semantic_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_report_invariants(self) -> ValidationReport:
        errors = sum(issue.severity is IssueSeverity.ERROR for issue in self.issues)
        warnings = sum(issue.severity is IssueSeverity.WARNING for issue in self.issues)
        if errors != self.error_count or warnings != self.warning_count:
            raise ValueError("issue counts must match issues")
        if self.is_structurally_valid != (errors == 0):
            raise ValueError("structural validity must depend only on errors")
        if self.issues != tuple(sorted(self.issues, key=issue_sort_key)):
            raise ValueError("issues must be deterministically ordered")
        paths = tuple(digest.source_file for digest in self.artifact_digests)
        if paths != tuple(sorted(set(paths))):
            raise ValueError("artifact digests must be unique and sorted")
        return self


class DraftRulePackValidation(RulePackModel):
    report: ValidationReport
    manifest: DraftRulePackManifest | None
    compiled_rules: tuple[CompiledEditorialRule, ...]

    @model_validator(mode="after")
    def enforce_fail_closed_result(self) -> DraftRulePackValidation:
        if not self.report.is_structurally_valid:
            if self.compiled_rules:
                raise ValueError("invalid packs cannot expose compiled rules")
            if self.report.pack_semantic_sha256 is not None:
                raise ValueError("invalid packs cannot expose a pack semantic hash")
        if self.compiled_rules and not self.report.is_structurally_valid:
            raise ValueError("compiled rules require a structurally valid report")
        if any(
            compiled.rule.lifecycle_status is not LifecycleStatus.DRAFT
            or compiled.rule.binding_level is not BindingLevel.UNVALIDATED
            or compiled.rule.is_executable
            for compiled in self.compiled_rules
        ):
            raise ValueError("compiled rules must remain non-executable draft artifacts")
        return self


def issue_sort_key(issue: ValidationIssue) -> tuple[int, str, str, str, str, str]:
    severity_rank = 0 if issue.severity is IssueSeverity.ERROR else 1
    return (
        severity_rank,
        issue.source_file,
        issue.field_path,
        issue.issue_code.value,
        issue.rule_id or "",
        issue.message,
    )


def _expected_to_engine(value: EditorialExpectedValue):
    if value is None:
        return None
    if isinstance(value, tuple):
        return tuple(item.to_engine() for item in value)
    return value.to_engine()
