from __future__ import annotations

import hmac
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from afos_api.rule_packs.models import IDENTIFIER_PATTERN, SEMVER_PATTERN, SHA256_PATTERN
from afos_api.rules.models import EvaluationContext, EvidenceRef, FactSet, TypedValue

CASE_INTAKE_CONTRACT_VERSION = "afos.pre-eligibility-case-intake/v0"
MAX_CASE_FACT_PATHS = 100
MAX_CASE_OBSERVATIONS = 1000
MAX_CASE_EVIDENCE_IDS = 1000
MAX_CASE_DOCUMENTS = 100
MAX_CASE_FINDINGS = 1000
MAX_CASE_FACT_BINDINGS = 200
MAX_CASE_PARSE_FACTS = MAX_CASE_FACT_PATHS + 1
MAX_CASE_PARSE_OBSERVATIONS_PER_FACT = MAX_CASE_OBSERVATIONS + 1
MAX_CASE_PARSE_DOCUMENTS = MAX_CASE_DOCUMENTS + 1

FactPath = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$", max_length=200)]
Identifier = Annotated[str, Field(pattern=IDENTIFIER_PATTERN, min_length=1, max_length=100)]
Sha256 = Annotated[str, Field(pattern=SHA256_PATTERN)]


class CaseIntakeModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )
    __test__: ClassVar[bool] = False


class CaseDocument(CaseIntakeModel):
    document_id: Identifier
    document_version: str = Field(min_length=1, max_length=100)
    document_type: str = Field(min_length=1, max_length=100)
    media_type: str = Field(
        pattern=r"^[A-Za-z0-9!#$&^_.+-]+/[A-Za-z0-9!#$&^_.+-]+$", max_length=100
    )
    content_sha256: Sha256
    received_at: datetime
    source_label: str = Field(min_length=1, max_length=100)

    @field_validator("document_version", "document_type", "source_label")
    @classmethod
    def require_non_blank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("document text fields cannot be blank")
        return value

    @field_validator("received_at")
    @classmethod
    def require_received_at_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("received_at must include an explicit timezone")
        return value


class CaseObservation(CaseIntakeModel):
    value: TypedValue
    evidence: EvidenceRef
    observed_at: datetime
    effective_date: date | None = None
    observation_version: str = Field(min_length=1, max_length=100)

    @field_validator("observed_at")
    @classmethod
    def require_observed_at_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("observed_at must include an explicit timezone")
        return value

    @field_validator("observation_version")
    @classmethod
    def require_non_blank_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("observation_version cannot be blank")
        return value


class CaseFactInput(CaseIntakeModel):
    path: FactPath
    observations: tuple[CaseObservation, ...] = Field(
        max_length=MAX_CASE_PARSE_OBSERVATIONS_PER_FACT
    )


class PreEligibilityCaseIntakeV0(CaseIntakeModel):
    schema_version: Literal["afos.pre-eligibility-case-intake/v0"] = (
        "afos.pre-eligibility-case-intake/v0"
    )
    case_id: Identifier
    applicant_id: Identifier
    project_id: Identifier
    pack_id: Identifier
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    pack_semantic_sha256: Sha256
    as_of: date
    prepared_at: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
    prepared_by: Identifier
    documents: tuple[CaseDocument, ...] = Field(default=(), max_length=MAX_CASE_PARSE_DOCUMENTS)
    facts: tuple[CaseFactInput, ...] = Field(default=(), max_length=MAX_CASE_PARSE_FACTS)

    @field_validator("prepared_at")
    @classmethod
    def validate_prepared_at(cls, value: str) -> str:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("prepared_at must be a valid canonical UTC timestamp") from exc
        if parsed.utcoffset() is None or parsed.utcoffset().total_seconds() != 0:
            raise ValueError("prepared_at must be UTC")
        return value

    @property
    def prepared_datetime(self) -> datetime:
        return datetime.fromisoformat(self.prepared_at.replace("Z", "+00:00"))


class CaseFactValueType(StrEnum):
    STRING = "string"
    BOOLEAN = "boolean"
    INTEGER = "integer"
    DECIMAL = "decimal"
    DATE = "date"


class CaseFactRole(StrEnum):
    APPLICABILITY = "APPLICABILITY"
    REQUIREMENT = "REQUIREMENT"


class ExpectedCaseFact(CaseIntakeModel):
    rule_id: str = Field(min_length=1, max_length=100)
    rule_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    fact_path: FactPath
    value_type: CaseFactValueType
    fact_roles: tuple[CaseFactRole, ...] = Field(min_length=1, max_length=2)

    @field_validator("fact_roles")
    @classmethod
    def require_unique_ordered_roles(
        cls, value: tuple[CaseFactRole, ...]
    ) -> tuple[CaseFactRole, ...]:
        if value != tuple(sorted(set(value), key=lambda item: item.value)):
            raise ValueError("fact roles must be unique and ordered")
        return value


class PreEligibilityCaseSnapshot(CaseIntakeModel):
    schema_version: Literal["afos.pre-eligibility-case-snapshot/v0"] = (
        "afos.pre-eligibility-case-snapshot/v0"
    )
    contract_version: Literal[CASE_INTAKE_CONTRACT_VERSION] = CASE_INTAKE_CONTRACT_VERSION
    case_id: Identifier
    applicant_id: Identifier
    project_id: Identifier
    measure_id: Identifier
    measure_version: str = Field(min_length=1, max_length=100)
    pack_id: Identifier
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    pack_semantic_sha256: Sha256
    pack_effective_from: date
    pack_effective_to: date | None
    as_of: date
    prepared_at: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
    prepared_by: Identifier
    document_catalog: tuple[CaseDocument, ...] = Field(max_length=MAX_CASE_DOCUMENTS)
    facts: FactSet
    evaluation_context: EvaluationContext
    expected_fact_catalog: tuple[ExpectedCaseFact, ...] = Field(
        min_length=1, max_length=MAX_CASE_FACT_BINDINGS
    )
    present_fact_paths: tuple[FactPath, ...] = Field(max_length=MAX_CASE_FACT_PATHS)
    missing_fact_paths: tuple[FactPath, ...] = Field(max_length=MAX_CASE_FACT_PATHS)
    document_catalog_sha256: Sha256
    fact_set_sha256: Sha256
    case_snapshot_sha256: Sha256

    @field_validator("measure_version")
    @classmethod
    def require_non_blank_measure_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("measure_version cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_snapshot(self) -> PreEligibilityCaseSnapshot:
        from afos_api.rule_packs.case_intake_hashes import (
            case_snapshot_sha256,
            document_catalog_sha256,
        )
        from afos_api.rule_packs.runtime_evaluation_hashes import fact_set_sha256

        document_keys = tuple(
            (item.document_id, item.document_version) for item in self.document_catalog
        )
        document_ids = tuple(item.document_id for item in self.document_catalog)
        if document_keys != tuple(sorted(set(document_keys))) or len(document_ids) != len(
            set(document_ids)
        ):
            raise ValueError("document catalog must be unique and ordered")
        fact_keys = tuple(
            (item.rule_id, item.rule_version, item.fact_path) for item in self.expected_fact_catalog
        )
        if fact_keys != tuple(sorted(fact_keys)) or len(set(fact_keys)) != len(fact_keys):
            raise ValueError("expected fact catalog must be unique and ordered")
        expected_paths = tuple(sorted({item.fact_path for item in self.expected_fact_catalog}))
        if len(expected_paths) > MAX_CASE_FACT_PATHS:
            raise ValueError("expected fact catalog exceeds the fact path limit")
        types_by_path: dict[str, set[str]] = {}
        for item in self.expected_fact_catalog:
            types_by_path.setdefault(item.fact_path, set()).add(item.value_type.value)
        if any(len(value_types) != 1 for value_types in types_by_path.values()):
            raise ValueError("expected fact catalog contains conflicting path types")
        present = tuple(sorted(fact.path for fact in self.facts.facts))
        if self.present_fact_paths != present or present != tuple(sorted(set(present))):
            raise ValueError("present fact paths must match the fact set")
        if self.missing_fact_paths != tuple(
            path for path in expected_paths if path not in set(present)
        ):
            raise ValueError("missing fact paths must complement present fact paths")
        if set(present) - set(expected_paths):
            raise ValueError("fact set contains paths outside the expected catalog")
        observation_count = sum(len(fact.observations) for fact in self.facts.facts)
        evidence_ids = tuple(
            observation.evidence.evidence_id
            for fact in self.facts.facts
            for observation in fact.observations
        )
        if (
            len(self.facts.facts) > MAX_CASE_FACT_PATHS
            or observation_count > MAX_CASE_OBSERVATIONS
            or len(evidence_ids) > MAX_CASE_EVIDENCE_IDS
            or len(evidence_ids) != len(set(evidence_ids))
        ):
            raise ValueError("fact set exceeds case snapshot limits or uniqueness")
        if any(
            fact.observations
            != tuple(
                sorted(
                    fact.observations,
                    key=lambda observation: observation.evidence.evidence_id,
                )
            )
            for fact in self.facts.facts
        ):
            raise ValueError("fact observations must be deterministically ordered")
        prepared_datetime = datetime.fromisoformat(self.prepared_at.replace("Z", "+00:00"))
        required_types_by_path = {
            path: next(iter(value_types)) for path, value_types in types_by_path.items()
        }
        versions_by_document_id = {
            item.document_id: item.document_version for item in self.document_catalog
        }
        for fact in self.facts.facts:
            for observation in fact.observations:
                if observation.value is None or (
                    observation.value.type != required_types_by_path[fact.path]
                ):
                    raise ValueError("fact value type does not match expected catalog")
                if observation.observed_at > prepared_datetime or (
                    observation.effective_date is not None
                    and observation.effective_date > self.as_of
                ):
                    raise ValueError("observation is not temporally coherent")
                evidence = observation.evidence
                if evidence.document_id is not None and (
                    versions_by_document_id.get(evidence.document_id) != evidence.document_version
                ):
                    raise ValueError("document evidence does not match document catalog")
        if any(item.received_at > prepared_datetime for item in self.document_catalog):
            raise ValueError("document receipt cannot follow case preparation")
        if self.evaluation_context != EvaluationContext(
            evaluation_id=self.case_id, as_of=self.as_of
        ):
            raise ValueError("evaluation context must be derived from case identity")
        if self.as_of < self.pack_effective_from or (
            self.pack_effective_to is not None and self.as_of > self.pack_effective_to
        ):
            raise ValueError("case date is outside the pack effective period")
        if self.pack_effective_to is not None and self.pack_effective_to < self.pack_effective_from:
            raise ValueError("pack effective period is invalid")
        if not hmac.compare_digest(
            document_catalog_sha256(self.document_catalog), self.document_catalog_sha256
        ):
            raise ValueError("document catalog hash mismatch")
        if not hmac.compare_digest(fact_set_sha256(self.facts), self.fact_set_sha256):
            raise ValueError("fact set hash mismatch")
        if not hmac.compare_digest(case_snapshot_sha256(self), self.case_snapshot_sha256):
            raise ValueError("case snapshot hash mismatch")
        return self


class CasePreparationStatus(StrEnum):
    READY = "READY"
    BLOCKED = "BLOCKED"


class CasePreparationReasonCode(StrEnum):
    INPUT_REVALIDATION_FAILED = "INPUT_REVALIDATION_FAILED"
    DRAFT_VALIDATION_MISMATCH = "DRAFT_VALIDATION_MISMATCH"
    PACK_IDENTITY_MISMATCH = "PACK_IDENTITY_MISMATCH"
    PACK_HASH_MISMATCH = "PACK_HASH_MISMATCH"
    RULE_CATALOG_INVALID = "RULE_CATALOG_INVALID"
    UNKNOWN_FACT_PATH = "UNKNOWN_FACT_PATH"
    FACT_VALUE_TYPE_MISMATCH = "FACT_VALUE_TYPE_MISMATCH"
    DUPLICATE_EVIDENCE_ID = "DUPLICATE_EVIDENCE_ID"
    DOCUMENT_REFERENCE_NOT_FOUND = "DOCUMENT_REFERENCE_NOT_FOUND"
    DOCUMENT_VERSION_MISMATCH = "DOCUMENT_VERSION_MISMATCH"
    DOCUMENT_CATALOG_INVALID = "DOCUMENT_CATALOG_INVALID"
    TEMPORAL_INCONSISTENCY = "TEMPORAL_INCONSISTENCY"
    INPUT_LIMIT_EXCEEDED = "INPUT_LIMIT_EXCEEDED"
    SNAPSHOT_CONSTRUCTION_FAILED = "SNAPSHOT_CONSTRUCTION_FAILED"


CASE_PREPARATION_MESSAGES = {
    CasePreparationReasonCode.INPUT_REVALIDATION_FAILED: (
        "case intake input could not be revalidated"
    ),
    CasePreparationReasonCode.DRAFT_VALIDATION_MISMATCH: (
        "draft validation is not eligible for case preparation"
    ),
    CasePreparationReasonCode.PACK_IDENTITY_MISMATCH: "case and draft pack identity do not match",
    CasePreparationReasonCode.PACK_HASH_MISMATCH: "case and draft semantic hashes do not match",
    CasePreparationReasonCode.RULE_CATALOG_INVALID: "draft rule catalog is not coherent",
    CasePreparationReasonCode.UNKNOWN_FACT_PATH: (
        "case contains a fact path outside the draft catalog"
    ),
    CasePreparationReasonCode.FACT_VALUE_TYPE_MISMATCH: (
        "case fact value type does not match the draft catalog"
    ),
    CasePreparationReasonCode.DUPLICATE_EVIDENCE_ID: (
        "case evidence identifiers are not globally unique"
    ),
    CasePreparationReasonCode.DOCUMENT_REFERENCE_NOT_FOUND: (
        "document evidence does not resolve in the catalog"
    ),
    CasePreparationReasonCode.DOCUMENT_VERSION_MISMATCH: (
        "document evidence version does not match the catalog"
    ),
    CasePreparationReasonCode.DOCUMENT_CATALOG_INVALID: ("case document catalog is not coherent"),
    CasePreparationReasonCode.TEMPORAL_INCONSISTENCY: "case temporal constraints are not coherent",
    CasePreparationReasonCode.INPUT_LIMIT_EXCEEDED: "case intake exceeds contract limits",
    CasePreparationReasonCode.SNAPSHOT_CONSTRUCTION_FAILED: (
        "case snapshot construction did not complete"
    ),
}


class CasePreparationFinding(CaseIntakeModel):
    reason_code: CasePreparationReasonCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def require_static_message(self) -> CasePreparationFinding:
        if self.message != CASE_PREPARATION_MESSAGES[self.reason_code]:
            raise ValueError("case preparation finding message must be static")
        return self


class PreEligibilityCasePreparationOutcome(CaseIntakeModel):
    schema_version: Literal["afos.pre-eligibility-case-preparation-outcome/v0"] = (
        "afos.pre-eligibility-case-preparation-outcome/v0"
    )
    status: CasePreparationStatus
    snapshot: PreEligibilityCaseSnapshot | None
    blocking_findings: tuple[CasePreparationFinding, ...] = Field(max_length=MAX_CASE_FINDINGS)

    @model_validator(mode="after")
    def validate_state_machine(self) -> PreEligibilityCasePreparationOutcome:
        expected = tuple(
            sorted(set(self.blocking_findings), key=lambda item: item.reason_code.value)
        )
        if self.blocking_findings != expected:
            raise ValueError("blocking findings must be unique and ordered")
        if self.status is CasePreparationStatus.READY:
            if self.snapshot is None or self.blocking_findings:
                raise ValueError("ready outcome requires only a snapshot")
        elif self.snapshot is not None or not self.blocking_findings:
            raise ValueError("blocked outcome requires only blocking findings")
        return self
