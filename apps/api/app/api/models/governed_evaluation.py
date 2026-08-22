from __future__ import annotations

import hmac
from collections import defaultdict
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Literal

from pydantic import Field, field_serializer, field_validator, model_validator

from app.models.approval_governance import GovernanceModel
from app.models.release import IDENTIFIER_PATTERN, RULE_ID_PATTERN, SEMVER_PATTERN, SHA256_PATTERN
from app.models.release_governance import ExecutableRulePackV1
from app.models.rules import (
    AggregateResult,
    AggregateState,
    AlwaysApplicability,
    DateValue,
    DecimalValue,
    EvaluationContext,
    EvidenceRef,
    ExtractionMethod,
    Fact,
    FactSet,
    IntegerValue,
    Observation,
    Operator,
    PredicateApplicability,
    QualifiedEvidencePolicy,
    ReasonCode,
    Rule,
    RuleEvaluationStage,
    RuleResult,
    RuleState,
    SourceType,
    TypedValue,
)
from app.api.rule_packs.release_registry_resolution_v2 import RulePackReleaseResolutionRecordV2

GOVERNED_EVALUATION_CONTRACT_VERSION = "afos.governed-evaluation/v1"
MAX_EVIDENCE_ITEMS = 10_000
MAX_EXCLUDED_EVIDENCE = 10_000
MAX_RULES = 100
MAX_BLOCKING_FINDINGS = 20
MAX_TEXT_CHARS = 1_024

RULE_RESULT_AUTHORITATIVE_FIELDS = (
    "evaluation_id",
    "rule_id",
    "rule_version",
    "state",
    "reason_code",
    "evaluation_stage",
    "severity",
    "message",
    "observed",
    "expected",
    "applicability_evidence_ids",
    "used_evidence_ids",
    "conflicting_evidence_ids",
    "normative_references",
    "as_of",
)


def canonical_utc_z(value: datetime) -> str:
    if (
        type(value) is not datetime
        or value.tzinfo is None
        or value.utcoffset() != timedelta(0)
        or value.microsecond != 0
    ):
        raise ValueError("datetime must be UTC-aware with integer seconds")
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


class VerificationStatus(StrEnum):
    VERIFIED = "VERIFIED"
    PENDING = "PENDING"
    REJECTED = "REJECTED"


class EvidenceCompletenessState(StrEnum):
    COMPLETE = "COMPLETE"
    INCOMPLETE = "INCOMPLETE"
    NOT_REQUIRED = "NOT_REQUIRED"


class EvidenceCompletenessReasonCode(StrEnum):
    FACT_MISSING = "FACT_MISSING"
    VALUE_NULL = "VALUE_NULL"
    TYPE_MISMATCH = "TYPE_MISMATCH"
    EVIDENCE_NOT_QUALIFIED = "EVIDENCE_NOT_QUALIFIED"
    EVIDENCE_CONFLICT = "EVIDENCE_CONFLICT"
    VERIFICATION_PENDING = "VERIFICATION_PENDING"
    VERIFICATION_REJECTED = "VERIFICATION_REJECTED"
    EVIDENCE_NOT_YET_VALID = "EVIDENCE_NOT_YET_VALID"
    EVIDENCE_EXPIRED = "EVIDENCE_EXPIRED"
    ASSERTION_NOT_YET_EFFECTIVE = "ASSERTION_NOT_YET_EFFECTIVE"
    ASSERTION_EXPIRED = "ASSERTION_EXPIRED"
    EVIDENCE_OBSERVED_AFTER_AS_OF = "EVIDENCE_OBSERVED_AFTER_AS_OF"
    EVIDENCE_VERIFIED_AFTER_AS_OF = "EVIDENCE_VERIFIED_AFTER_AS_OF"
    RULE_NOT_APPLICABLE = "RULE_NOT_APPLICABLE"
    RULE_OUTSIDE_EFFECTIVE_PERIOD = "RULE_OUTSIDE_EFFECTIVE_PERIOD"


class EvidenceExclusionReasonCode(StrEnum):
    VERIFICATION_PENDING = "VERIFICATION_PENDING"
    VERIFICATION_REJECTED = "VERIFICATION_REJECTED"
    EVIDENCE_NOT_YET_VALID = "EVIDENCE_NOT_YET_VALID"
    EVIDENCE_EXPIRED = "EVIDENCE_EXPIRED"
    ASSERTION_NOT_YET_EFFECTIVE = "ASSERTION_NOT_YET_EFFECTIVE"
    ASSERTION_EXPIRED = "ASSERTION_EXPIRED"
    EVIDENCE_OBSERVED_AFTER_AS_OF = "EVIDENCE_OBSERVED_AFTER_AS_OF"
    EVIDENCE_VERIFIED_AFTER_AS_OF = "EVIDENCE_VERIFIED_AFTER_AS_OF"


class GovernedEvaluationStatus(StrEnum):
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"


class GovernedEvaluationBlockingReasonCode(StrEnum):
    INPUT_RESOLUTION_INCOHERENT = "INPUT_RESOLUTION_INCOHERENT"
    INPUT_EVIDENCE_SNAPSHOT_INCOHERENT = "INPUT_EVIDENCE_SNAPSHOT_INCOHERENT"
    INPUT_LIMIT_EXCEEDED = "INPUT_LIMIT_EXCEEDED"
    PACK_BINDING_MISMATCH = "PACK_BINDING_MISMATCH"
    RULE_ENGINE_EXECUTION_FAILED = "RULE_ENGINE_EXECUTION_FAILED"
    RULE_RESULT_INCOHERENT = "RULE_RESULT_INCOHERENT"
    AGGREGATE_MISMATCH = "AGGREGATE_MISMATCH"
    SNAPSHOT_BUILD_FAILED = "SNAPSHOT_BUILD_FAILED"


CORE_BLOCKING_MESSAGES = {
    GovernedEvaluationBlockingReasonCode.INPUT_RESOLUTION_INCOHERENT: (
        "resolved executable pack input is not coherent"
    ),
    GovernedEvaluationBlockingReasonCode.INPUT_EVIDENCE_SNAPSHOT_INCOHERENT: (
        "governed evidence snapshot input is not coherent"
    ),
    GovernedEvaluationBlockingReasonCode.INPUT_LIMIT_EXCEEDED: (
        "governed evaluation input exceeds a limit"
    ),
    GovernedEvaluationBlockingReasonCode.PACK_BINDING_MISMATCH: (
        "resolved executable pack binding does not match"
    ),
    GovernedEvaluationBlockingReasonCode.RULE_ENGINE_EXECUTION_FAILED: (
        "rule engine execution did not complete"
    ),
    GovernedEvaluationBlockingReasonCode.RULE_RESULT_INCOHERENT: (
        "rule engine result does not match its executable rule"
    ),
    GovernedEvaluationBlockingReasonCode.AGGREGATE_MISMATCH: (
        "aggregate result does not match rule results"
    ),
    GovernedEvaluationBlockingReasonCode.SNAPSHOT_BUILD_FAILED: (
        "governed evaluation snapshot construction did not complete"
    ),
}


class EvidenceFactAssertionV1(GovernanceModel):
    fact_path: str = Field(pattern=r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$", max_length=200)
    value: TypedValue | None
    effective_from: datetime | None = None
    effective_to: datetime | None = None

    @field_validator("effective_from", "effective_to")
    @classmethod
    def validate_datetime(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            canonical_utc_z(value)
        return value

    @field_serializer("effective_from", "effective_to", when_used="json")
    def serialize_datetime(self, value: datetime | None) -> str | None:
        return None if value is None else canonical_utc_z(value)

    @model_validator(mode="after")
    def validate_interval(self) -> EvidenceFactAssertionV1:
        if self.effective_from is not None and self.effective_to is not None:
            if self.effective_to <= self.effective_from:
                raise ValueError("effective interval must be half-open and non-empty")
        return self


class EvidenceSourceV1(GovernanceModel):
    source_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    source_type: SourceType
    document_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN, max_length=100)
    document_version: str | None = Field(default=None, min_length=1, max_length=100)
    page: int | None = Field(default=None, ge=1, le=100_000)
    locator: str | None = Field(default=None, min_length=1, max_length=MAX_TEXT_CHARS)

    @model_validator(mode="after")
    def validate_document_coordinates(self) -> EvidenceSourceV1:
        if self.source_type is SourceType.DOCUMENT:
            if self.document_id is None or self.document_version is None:
                raise ValueError("document source requires document identity and version")
            if self.page is None and self.locator is None:
                raise ValueError("document source requires page or locator")
        elif any(
            value is not None for value in (self.document_id, self.document_version, self.page)
        ):
            raise ValueError("non-document source cannot contain document coordinates")
        return self


class EvidenceProvenanceV1(GovernanceModel):
    extraction_method: ExtractionMethod
    observed_at: datetime
    observation_version: str = Field(min_length=1, max_length=100)

    @field_validator("observed_at")
    @classmethod
    def validate_datetime(cls, value: datetime) -> datetime:
        canonical_utc_z(value)
        return value

    @field_serializer("observed_at", when_used="json")
    def serialize_datetime(self, value: datetime) -> str:
        return canonical_utc_z(value)


class EvidenceVerificationV1(GovernanceModel):
    verification_status: VerificationStatus
    verified_at: datetime | None = None
    valid_from: datetime | None = None
    valid_until: datetime | None = None

    @field_validator("verified_at", "valid_from", "valid_until")
    @classmethod
    def validate_datetime(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            canonical_utc_z(value)
        return value

    @field_serializer("verified_at", "valid_from", "valid_until", when_used="json")
    def serialize_datetime(self, value: datetime | None) -> str | None:
        return None if value is None else canonical_utc_z(value)

    @model_validator(mode="after")
    def validate_verification(self) -> EvidenceVerificationV1:
        if self.verification_status is VerificationStatus.VERIFIED:
            if self.verified_at is None:
                raise ValueError("verified evidence requires verified_at")
        elif self.verified_at is not None:
            raise ValueError("non-verified evidence cannot contain verified_at")
        if self.valid_from is not None and self.valid_until is not None:
            if self.valid_until <= self.valid_from:
                raise ValueError("verification interval must be half-open and non-empty")
        return self


class GovernedEvidenceItemV1(GovernanceModel):
    evidence_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    fact_assertion: EvidenceFactAssertionV1
    source: EvidenceSourceV1
    provenance: EvidenceProvenanceV1
    verification: EvidenceVerificationV1

    @model_validator(mode="after")
    def validate_exact_components(self) -> GovernedEvidenceItemV1:
        from app.models.rules import EvidenceRef

        if (
            type(self.fact_assertion) is not EvidenceFactAssertionV1
            or type(self.source) is not EvidenceSourceV1
            or type(self.provenance) is not EvidenceProvenanceV1
            or type(self.verification) is not EvidenceVerificationV1
        ):
            raise ValueError("evidence item requires exact component types")
        EvidenceRef(
            evidence_id=self.evidence_id,
            source_id=self.source.source_id,
            source_type=self.source.source_type,
            document_id=self.source.document_id,
            document_version=self.source.document_version,
            page=self.source.page,
            locator=self.source.locator,
            extraction_method=self.provenance.extraction_method,
        )
        if (
            self.verification.verification_status is VerificationStatus.VERIFIED
            and self.verification.verified_at is not None
            and self.verification.verified_at < self.provenance.observed_at
        ):
            raise ValueError("verified_at cannot precede observed_at")
        return self


def evidence_item_sort_key(item: GovernedEvidenceItemV1) -> tuple[str, str]:
    return (item.fact_assertion.fact_path, item.evidence_id)


class GovernedEvidenceSnapshotV1(GovernanceModel):
    schema_version: Literal["afos.governed-evidence-snapshot/v1"] = (
        "afos.governed-evidence-snapshot/v1"
    )
    evidence_items: tuple[GovernedEvidenceItemV1, ...] = Field(max_length=MAX_EVIDENCE_ITEMS)
    evidence_snapshot_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("evidence_items")
    @classmethod
    def canonicalize_items(
        cls, value: tuple[GovernedEvidenceItemV1, ...]
    ) -> tuple[GovernedEvidenceItemV1, ...]:
        if any(type(item) is not GovernedEvidenceItemV1 for item in value):
            raise ValueError("evidence snapshot requires exact evidence item types")
        identifiers = tuple(item.evidence_id for item in value)
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("evidence identifiers must be globally unique")
        return tuple(sorted(value, key=evidence_item_sort_key))

    @model_validator(mode="after")
    def validate_hash(self) -> GovernedEvidenceSnapshotV1:
        from app.api.rule_packs.governed_evaluation_hashes import governed_evidence_snapshot_sha256

        if not hmac.compare_digest(
            governed_evidence_snapshot_sha256(self), self.evidence_snapshot_sha256
        ):
            raise ValueError("governed evidence snapshot hash mismatch")
        return self


class ExcludedEvidenceV1(GovernanceModel):
    evidence_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    fact_path: str = Field(max_length=200)
    reason_codes: tuple[EvidenceExclusionReasonCode, ...] = Field(min_length=1, max_length=8)

    @field_validator("reason_codes")
    @classmethod
    def canonicalize_reasons(
        cls, value: tuple[EvidenceExclusionReasonCode, ...]
    ) -> tuple[EvidenceExclusionReasonCode, ...]:
        ordered = tuple(sorted(set(value), key=lambda item: item.value))
        if value != ordered:
            raise ValueError("exclusion reasons must be unique and ordered")
        return value


def authoritative_governed_evidence_projection(
    evidence_snapshot: GovernedEvidenceSnapshotV1,
    *,
    as_of: datetime,
) -> tuple[FactSet, tuple[ExcludedEvidenceV1, ...]]:
    """Project an already validated snapshot with the canonical temporal rules."""
    canonical_utc_z(as_of)
    grouped: dict[str, list[Observation]] = defaultdict(list)
    excluded: list[ExcludedEvidenceV1] = []
    for item in evidence_snapshot.evidence_items:
        reasons = _authoritative_exclusion_reasons(item, as_of)
        assertion = item.fact_assertion
        if reasons:
            excluded.append(
                ExcludedEvidenceV1(
                    evidence_id=item.evidence_id,
                    fact_path=assertion.fact_path,
                    reason_codes=reasons,
                )
            )
            continue
        source = item.source
        provenance = item.provenance
        grouped[assertion.fact_path].append(
            Observation(
                value=assertion.value,
                evidence=EvidenceRef(
                    evidence_id=item.evidence_id,
                    source_id=source.source_id,
                    source_type=source.source_type,
                    document_id=source.document_id,
                    document_version=source.document_version,
                    page=source.page,
                    locator=source.locator,
                    extraction_method=provenance.extraction_method,
                ),
                observed_at=provenance.observed_at,
                effective_date=(
                    None if assertion.effective_from is None else assertion.effective_from.date()
                ),
                observation_version=provenance.observation_version,
            )
        )
    facts = FactSet(
        facts=tuple(
            Fact(
                path=path,
                observations=tuple(
                    sorted(observations, key=lambda value: value.evidence.evidence_id)
                ),
            )
            for path, observations in sorted(grouped.items())
        )
    )
    return facts, tuple(sorted(excluded, key=lambda value: (value.fact_path, value.evidence_id)))


def _authoritative_exclusion_reasons(
    item: GovernedEvidenceItemV1, as_of: datetime
) -> tuple[EvidenceExclusionReasonCode, ...]:
    reasons: set[EvidenceExclusionReasonCode] = set()
    verification = item.verification
    assertion = item.fact_assertion
    provenance = item.provenance
    if verification.verification_status is VerificationStatus.PENDING:
        reasons.add(EvidenceExclusionReasonCode.VERIFICATION_PENDING)
    elif verification.verification_status is VerificationStatus.REJECTED:
        reasons.add(EvidenceExclusionReasonCode.VERIFICATION_REJECTED)
    if provenance.observed_at > as_of:
        reasons.add(EvidenceExclusionReasonCode.EVIDENCE_OBSERVED_AFTER_AS_OF)
    if verification.verified_at is not None and verification.verified_at > as_of:
        reasons.add(EvidenceExclusionReasonCode.EVIDENCE_VERIFIED_AFTER_AS_OF)
    if verification.valid_from is not None and as_of < verification.valid_from:
        reasons.add(EvidenceExclusionReasonCode.EVIDENCE_NOT_YET_VALID)
    if verification.valid_until is not None and as_of >= verification.valid_until:
        reasons.add(EvidenceExclusionReasonCode.EVIDENCE_EXPIRED)
    if assertion.effective_from is not None and as_of < assertion.effective_from:
        reasons.add(EvidenceExclusionReasonCode.ASSERTION_NOT_YET_EFFECTIVE)
    if assertion.effective_to is not None and as_of >= assertion.effective_to:
        reasons.add(EvidenceExclusionReasonCode.ASSERTION_EXPIRED)
    return tuple(sorted(reasons, key=lambda value: value.value))


class EvaluatedRuleIdentityV1(GovernanceModel):
    rule_id: str = Field(pattern=RULE_ID_PATTERN, max_length=100)
    rule_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    executable_rule_sha256: str = Field(pattern=SHA256_PATTERN)


class RuleEvidenceCompletenessV1(GovernanceModel):
    rule_id: str = Field(pattern=RULE_ID_PATTERN, max_length=100)
    rule_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    state: EvidenceCompletenessState
    reason_codes: tuple[EvidenceCompletenessReasonCode, ...] = Field(max_length=15)
    evidence_ids: tuple[str, ...] = Field(max_length=MAX_EVIDENCE_ITEMS)

    @model_validator(mode="after")
    def validate_assessment(self) -> RuleEvidenceCompletenessV1:
        ordered_reasons = tuple(sorted(set(self.reason_codes), key=lambda item: item.value))
        if self.reason_codes != ordered_reasons:
            raise ValueError("completeness reasons must be unique and ordered")
        if self.evidence_ids != tuple(sorted(set(self.evidence_ids))):
            raise ValueError("assessment evidence identifiers must be unique and ordered")
        if self.state is EvidenceCompletenessState.COMPLETE and self.reason_codes:
            raise ValueError("complete evidence assessment cannot contain reasons")
        if self.state is EvidenceCompletenessState.INCOMPLETE and not self.reason_codes:
            raise ValueError("incomplete evidence assessment requires reasons")
        if self.state is EvidenceCompletenessState.NOT_REQUIRED and not self.reason_codes:
            raise ValueError("not-required evidence assessment requires a reason")
        return self


class EvidenceCompletenessV1(GovernanceModel):
    overall_state: EvidenceCompletenessState
    rule_assessments: tuple[RuleEvidenceCompletenessV1, ...] = Field(
        min_length=1, max_length=MAX_RULES
    )

    @model_validator(mode="after")
    def validate_overall(self) -> EvidenceCompletenessV1:
        keys = tuple((item.rule_id, item.rule_version) for item in self.rule_assessments)
        if keys != tuple(sorted(set(keys))):
            raise ValueError("rule evidence assessments must be unique and ordered")
        states = tuple(item.state for item in self.rule_assessments)
        expected = (
            EvidenceCompletenessState.INCOMPLETE
            if EvidenceCompletenessState.INCOMPLETE in states
            else EvidenceCompletenessState.COMPLETE
            if EvidenceCompletenessState.COMPLETE in states
            else EvidenceCompletenessState.NOT_REQUIRED
        )
        if self.overall_state is not expected:
            raise ValueError("overall evidence completeness does not match rule assessments")
        return self


def authoritative_evidence_completeness(
    entries: tuple[object, ...],
    results: tuple[RuleResult, ...],
    exclusions: tuple[ExcludedEvidenceV1, ...],
) -> EvidenceCompletenessV1:
    """Rebuild exact completeness without trusting a presented assessment."""
    exclusions_by_path: dict[str, set[EvidenceCompletenessReasonCode]] = defaultdict(set)
    for item in exclusions:
        exclusions_by_path[item.fact_path].update(
            EvidenceCompletenessReasonCode(reason.value) for reason in item.reason_codes
        )
    assessments: list[RuleEvidenceCompletenessV1] = []
    for entry, result in zip(entries, results, strict=True):
        rule = entry.rule  # type: ignore[attr-defined]
        if result.state is RuleState.NOT_APPLICABLE:
            reason = (
                EvidenceCompletenessReasonCode.RULE_OUTSIDE_EFFECTIVE_PERIOD
                if result.reason_code is ReasonCode.RULE_OUTSIDE_EFFECTIVE_PERIOD
                else EvidenceCompletenessReasonCode.RULE_NOT_APPLICABLE
            )
            state = EvidenceCompletenessState.NOT_REQUIRED
            reasons = (reason,)
        elif result.state in {RuleState.PASS, RuleState.FAIL}:
            state = EvidenceCompletenessState.COMPLETE
            reasons = ()
        else:
            state = EvidenceCompletenessState.INCOMPLETE
            reason_map = {
                ReasonCode.MISSING_FACT: EvidenceCompletenessReasonCode.FACT_MISSING,
                ReasonCode.NULL_VALUE: EvidenceCompletenessReasonCode.VALUE_NULL,
                ReasonCode.TYPE_MISMATCH: EvidenceCompletenessReasonCode.TYPE_MISMATCH,
                ReasonCode.EVIDENCE_NOT_QUALIFIED: (
                    EvidenceCompletenessReasonCode.EVIDENCE_NOT_QUALIFIED
                ),
                ReasonCode.APPLICABILITY_UNDETERMINED: EvidenceCompletenessReasonCode.FACT_MISSING,
                ReasonCode.EVIDENCE_CONFLICT: EvidenceCompletenessReasonCode.EVIDENCE_CONFLICT,
            }
            collected = {reason_map[result.reason_code]}
            path = (
                rule.applicability.fact_path
                if result.evaluation_stage is RuleEvaluationStage.APPLICABILITY
                and isinstance(rule.applicability, PredicateApplicability)
                else rule.fact_path
            )
            excluded_reasons = exclusions_by_path.get(path, set())
            if excluded_reasons:
                collected.discard(EvidenceCompletenessReasonCode.FACT_MISSING)
                collected.update(excluded_reasons)
            reasons = tuple(sorted(collected, key=lambda item: item.value))
        assessments.append(
            RuleEvidenceCompletenessV1(
                rule_id=entry.rule_id,  # type: ignore[attr-defined]
                rule_version=entry.rule_version,  # type: ignore[attr-defined]
                state=state,
                reason_codes=reasons,
                evidence_ids=result.used_evidence_ids,
            )
        )
    states = {item.state for item in assessments}
    overall = (
        EvidenceCompletenessState.INCOMPLETE
        if EvidenceCompletenessState.INCOMPLETE in states
        else EvidenceCompletenessState.COMPLETE
        if EvidenceCompletenessState.COMPLETE in states
        else EvidenceCompletenessState.NOT_REQUIRED
    )
    return EvidenceCompletenessV1(overall_state=overall, rule_assessments=tuple(assessments))


class GovernedResolutionProofV1(GovernanceModel):
    schema_version: Literal["afos.governed-resolution-proof/v1"] = (
        "afos.governed-resolution-proof/v1"
    )
    activation_record_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    activation_record_sha256: str = Field(pattern=SHA256_PATTERN)
    registry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    registry_sha256: str = Field(pattern=SHA256_PATTERN)
    registry_entry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    registry_entry_sha256: str = Field(pattern=SHA256_PATTERN)
    resolution_record: RulePackReleaseResolutionRecordV2
    executable_rule_pack: ExecutableRulePackV1

    @model_validator(mode="after")
    def validate_exact_artifacts(self) -> GovernedResolutionProofV1:
        if (
            type(self.resolution_record) is not RulePackReleaseResolutionRecordV2
            or type(self.executable_rule_pack) is not ExecutableRulePackV1
        ):
            raise ValueError("resolution proof requires exact resolved artifacts")
        return self


class GovernedEvaluationContextV1(GovernanceModel):
    resolution_as_of: datetime
    rule_engine_context: EvaluationContext

    @field_validator("resolution_as_of")
    @classmethod
    def validate_datetime(cls, value: datetime) -> datetime:
        canonical_utc_z(value)
        return value

    @field_serializer("resolution_as_of", when_used="json")
    def serialize_datetime(self, value: datetime) -> str:
        return canonical_utc_z(value)

    @model_validator(mode="after")
    def validate_context(self) -> GovernedEvaluationContextV1:
        if type(self.rule_engine_context) is not EvaluationContext:
            raise ValueError("governed context requires exact rule engine context")
        if self.rule_engine_context.as_of != self.resolution_as_of.date():
            raise ValueError("rule engine date must derive from resolution instant")
        return self


class GovernedEvaluationSnapshotV1(GovernanceModel):
    schema_version: Literal["afos.governed-evaluation-snapshot/v1"] = (
        "afos.governed-evaluation-snapshot/v1"
    )
    contract_version: Literal[GOVERNED_EVALUATION_CONTRACT_VERSION] = (
        GOVERNED_EVALUATION_CONTRACT_VERSION
    )
    evaluation_id: str = Field(pattern=r"^GEV1:[0-9a-f]{64}$", max_length=100)
    resolution_proof: GovernedResolutionProofV1
    context: GovernedEvaluationContextV1
    evidence_snapshot: GovernedEvidenceSnapshotV1
    evidence_snapshot_sha256: str = Field(pattern=SHA256_PATTERN)
    evaluated_fact_set: FactSet
    evaluated_fact_set_sha256: str = Field(pattern=SHA256_PATTERN)
    excluded_evidence: tuple[ExcludedEvidenceV1, ...] = Field(max_length=MAX_EXCLUDED_EVIDENCE)
    evaluated_rules: tuple[EvaluatedRuleIdentityV1, ...] = Field(min_length=1, max_length=MAX_RULES)
    rule_results: tuple[RuleResult, ...] = Field(min_length=1, max_length=MAX_RULES)
    aggregate_result: AggregateResult
    legal_eligibility: AggregateState
    evidence_completeness: EvidenceCompletenessV1
    governed_evaluation_snapshot_sha256: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_snapshot(self) -> GovernedEvaluationSnapshotV1:
        from app.api.rule_packs.governed_evaluation_hashes import (
            governed_evaluated_fact_set_sha256,
            governed_evaluation_content_id,
            governed_evaluation_snapshot_sha256,
        )

        proof = self.resolution_proof
        record = proof.resolution_record
        pack = proof.executable_rule_pack
        context = self.context.rule_engine_context
        identity_keys = tuple((item.rule_id, item.rule_version) for item in self.evaluated_rules)
        result_keys = tuple((item.rule_id, item.rule_version) for item in self.rule_results)
        assessment_keys = tuple(
            (item.rule_id, item.rule_version)
            for item in self.evidence_completeness.rule_assessments
        )
        expected_keys = tuple((item.rule_id, item.rule_version) for item in pack.entries)
        expected_identity = tuple(
            (item.rule_id, item.rule_version, item.executable_rule_sha256) for item in pack.entries
        )
        actual_identity = tuple(
            (item.rule_id, item.rule_version, item.executable_rule_sha256)
            for item in self.evaluated_rules
        )
        excluded_keys = tuple((item.fact_path, item.evidence_id) for item in self.excluded_evidence)
        if excluded_keys != tuple(sorted(set(excluded_keys))):
            raise ValueError("excluded evidence must be unique and ordered")
        if (
            type(proof) is not GovernedResolutionProofV1
            or type(self.context) is not GovernedEvaluationContextV1
            or type(self.evidence_snapshot) is not GovernedEvidenceSnapshotV1
            or type(self.evaluated_fact_set) is not FactSet
            or type(self.aggregate_result) is not AggregateResult
            or type(self.evidence_completeness) is not EvidenceCompletenessV1
            or any(type(item) is not RuleResult for item in self.rule_results)
            or any(type(item) is not EvaluatedRuleIdentityV1 for item in self.evaluated_rules)
        ):
            raise ValueError("snapshot requires exact artifact types")
        if (
            proof.registry_id != record.registry_id
            or proof.registry_entry_id != record.registry_entry_id
            or not hmac.compare_digest(proof.registry_sha256, record.registry_sha256)
            or not hmac.compare_digest(proof.registry_entry_sha256, record.registry_entry_sha256)
            or not hmac.compare_digest(pack.release_sha256, record.release_sha256)
            or not hmac.compare_digest(
                pack.executable_catalog_sha256, record.executable_catalog_sha256
            )
            or not hmac.compare_digest(
                pack.executable_rule_pack_sha256, record.executable_rule_pack_sha256
            )
        ):
            raise ValueError("snapshot resolution binding mismatch")
        if (
            self.context.resolution_as_of != record.as_of
            or not hmac.compare_digest(context.evaluation_id, self.evaluation_id)
            or not hmac.compare_digest(
                self.evaluation_id,
                governed_evaluation_content_id(
                    record.resolution_sha256, self.evidence_snapshot_sha256
                ),
            )
            or not hmac.compare_digest(
                self.evidence_snapshot_sha256,
                self.evidence_snapshot.evidence_snapshot_sha256,
            )
            or not hmac.compare_digest(
                self.evaluated_fact_set_sha256,
                governed_evaluated_fact_set_sha256(self.evaluated_fact_set),
            )
        ):
            raise ValueError("snapshot content binding mismatch")
        if (
            identity_keys != expected_keys
            or result_keys != expected_keys
            or assessment_keys != expected_keys
            or any(
                not hmac.compare_digest(actual[2], expected[2])
                for actual, expected in zip(actual_identity, expected_identity, strict=True)
            )
            or any(
                not hmac.compare_digest(item.evaluation_id, self.evaluation_id)
                or item.as_of != context.as_of
                for item in self.rule_results
            )
            or not hmac.compare_digest(self.aggregate_result.evaluation_id, self.evaluation_id)
            or self.aggregate_result.as_of != context.as_of
            or self.aggregate_result.evaluated_rule_ids
            != tuple(item.rule_id for item in pack.entries)
            or self.legal_eligibility is not self.aggregate_result.aggregate_state
        ):
            raise ValueError("snapshot evaluation binding mismatch")
        if not _rule_results_match_snapshot(
            self.rule_results,
            pack.entries,
            self.evaluated_fact_set,
            context,
        ):
            raise ValueError("snapshot rule result binding mismatch")
        expected_facts, expected_exclusions = authoritative_governed_evidence_projection(
            self.evidence_snapshot,
            as_of=self.context.resolution_as_of,
        )
        if (
            self.evaluated_fact_set != expected_facts
            or self.excluded_evidence != expected_exclusions
            or not hmac.compare_digest(
                self.evaluated_fact_set_sha256,
                governed_evaluated_fact_set_sha256(expected_facts),
            )
        ):
            raise ValueError("snapshot evidence projection binding mismatch")
        if not _aggregate_matches_results(self.aggregate_result, self.rule_results):
            raise ValueError("snapshot aggregate does not match rule results")
        expected_completeness = authoritative_evidence_completeness(
            pack.entries,
            self.rule_results,
            expected_exclusions,
        )
        if self.evidence_completeness != expected_completeness:
            raise ValueError("snapshot completeness does not match rule results")
        allowed = {
            AggregateState.ELIGIBLE: {EvidenceCompletenessState.COMPLETE},
            AggregateState.NOT_ELIGIBLE: {
                EvidenceCompletenessState.COMPLETE,
                EvidenceCompletenessState.INCOMPLETE,
            },
            AggregateState.NOT_DETERMINABLE: {
                EvidenceCompletenessState.INCOMPLETE,
                EvidenceCompletenessState.NOT_REQUIRED,
            },
        }
        if self.evidence_completeness.overall_state not in allowed[self.legal_eligibility]:
            raise ValueError("legal eligibility and evidence completeness are incompatible")
        if not hmac.compare_digest(
            governed_evaluation_snapshot_sha256(self),
            self.governed_evaluation_snapshot_sha256,
        ):
            raise ValueError("governed evaluation snapshot hash mismatch")
        return self


class GovernedEvaluationBlockingFinding(GovernanceModel):
    reason_code: GovernedEvaluationBlockingReasonCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_message(self) -> GovernedEvaluationBlockingFinding:
        if self.message != CORE_BLOCKING_MESSAGES[self.reason_code]:
            raise ValueError("core blocking finding message must be static")
        return self


class GovernedEvaluationOutcomeV1(GovernanceModel):
    schema_version: Literal["afos.governed-evaluation-outcome/v1"] = (
        "afos.governed-evaluation-outcome/v1"
    )
    status: GovernedEvaluationStatus
    snapshot: GovernedEvaluationSnapshotV1 | None
    blocking_findings: tuple[GovernedEvaluationBlockingFinding, ...] = Field(
        max_length=MAX_BLOCKING_FINDINGS
    )

    @model_validator(mode="after")
    def validate_outcome(self) -> GovernedEvaluationOutcomeV1:
        ordered = tuple(
            sorted(set(self.blocking_findings), key=lambda item: item.reason_code.value)
        )
        if self.blocking_findings != ordered:
            raise ValueError("core blocking findings must be unique and ordered")
        if self.status is GovernedEvaluationStatus.COMPLETED:
            if type(self.snapshot) is not GovernedEvaluationSnapshotV1 or self.blocking_findings:
                raise ValueError("completed outcome requires only a complete snapshot")
        elif self.snapshot is not None or not self.blocking_findings:
            raise ValueError("blocked outcome requires only blocking findings")
        return self


def _rule_results_match_snapshot(results, entries, facts, context) -> bool:
    for result, entry in zip(results, entries, strict=True):
        if not authoritative_rule_result_matches(result, entry.rule, facts, context):
            return False
    return True


def authoritative_rule_result_matches(
    supplied: RuleResult,
    rule: Rule,
    facts: FactSet,
    context: EvaluationContext,
) -> bool:
    """Verify a Rule Engine result without trusting or replaying that result."""
    expected = _authoritative_rule_result(rule, facts, context)
    if type(supplied) is not RuleResult or type(expected) is not RuleResult:
        return False
    return hmac.compare_digest(supplied.evaluation_id, expected.evaluation_id) and (
        _rule_result_authoritative_values(supplied) == _rule_result_authoritative_values(expected)
    )


def _rule_result_authoritative_values(result: RuleResult) -> tuple[object, ...]:
    """Read every authoritative RuleResult field directly, without projection."""
    return (
        result.rule_id,
        result.rule_version,
        result.state,
        result.reason_code,
        result.evaluation_stage,
        result.severity,
        result.message,
        result.observed,
        result.expected,
        result.applicability_evidence_ids,
        result.used_evidence_ids,
        result.conflicting_evidence_ids,
        result.normative_references,
        result.as_of,
    )


def _authoritative_rule_result(
    rule: Rule, facts: FactSet, context: EvaluationContext
) -> RuleResult:
    if (
        type(rule) is not Rule
        or type(facts) is not FactSet
        or type(context) is not EvaluationContext
    ):
        raise TypeError("semantic oracle requires exact authoritative inputs")
    if not rule.is_executable:
        raise ValueError("semantic oracle requires an executable rule")
    if context.as_of < rule.effective_from or (
        rule.effective_to is not None and context.as_of > rule.effective_to
    ):
        return _oracle_result(
            rule,
            context,
            state=RuleState.NOT_APPLICABLE,
            reason_code=ReasonCode.RULE_OUTSIDE_EFFECTIVE_PERIOD,
            stage=RuleEvaluationStage.TEMPORAL,
            message=rule.messages.not_applicable,
        )

    applicability_ids: tuple[str, ...] = ()
    applicability = rule.applicability
    if type(applicability) is PredicateApplicability:
        value, reason, evidence_ids, conflicts = _oracle_resolve_fact(
            applicability.fact_path,
            facts,
            rule.applicability_evidence_policy,
        )
        if reason is ReasonCode.EVIDENCE_CONFLICT:
            return _oracle_result(
                rule,
                context,
                state=RuleState.CONFLICT,
                reason_code=reason,
                stage=RuleEvaluationStage.APPLICABILITY,
                message=rule.messages.conflict,
                applicability_evidence_ids=conflicts,
                conflicting_evidence_ids=conflicts,
            )
        if reason is ReasonCode.EVIDENCE_NOT_QUALIFIED:
            return _oracle_result(
                rule,
                context,
                state=RuleState.UNKNOWN,
                reason_code=reason,
                stage=RuleEvaluationStage.APPLICABILITY,
                message=rule.messages.unknown,
                applicability_evidence_ids=evidence_ids,
                used_evidence_ids=evidence_ids,
            )
        if reason is not None:
            return _oracle_result(
                rule,
                context,
                state=RuleState.UNKNOWN,
                reason_code=ReasonCode.APPLICABILITY_UNDETERMINED,
                stage=RuleEvaluationStage.APPLICABILITY,
                message=rule.messages.unknown,
                observed=value,
                applicability_evidence_ids=evidence_ids,
                used_evidence_ids=evidence_ids,
            )
        if value is None:
            raise ValueError("resolved applicability cannot omit its value")
        applicable = _oracle_apply_operator(applicability.operator, value, applicability.expected)
        if applicable is None:
            return _oracle_result(
                rule,
                context,
                state=RuleState.UNKNOWN,
                reason_code=ReasonCode.APPLICABILITY_UNDETERMINED,
                stage=RuleEvaluationStage.APPLICABILITY,
                message=rule.messages.unknown,
                observed=value,
                applicability_evidence_ids=evidence_ids,
                used_evidence_ids=evidence_ids,
            )
        if not applicable:
            return _oracle_result(
                rule,
                context,
                state=RuleState.NOT_APPLICABLE,
                reason_code=ReasonCode.APPLICABILITY_NOT_MET,
                stage=RuleEvaluationStage.APPLICABILITY,
                message=rule.messages.not_applicable,
                observed=value,
                applicability_evidence_ids=evidence_ids,
                used_evidence_ids=evidence_ids,
            )
        applicability_ids = evidence_ids
    elif type(applicability) is not AlwaysApplicability:
        raise ValueError("semantic oracle received an unsupported applicability")

    value, reason, evidence_ids, conflicts = _oracle_resolve_fact(
        rule.fact_path,
        facts,
        rule.requirement_evidence_policy,
    )
    if reason is ReasonCode.EVIDENCE_CONFLICT:
        return _oracle_result(
            rule,
            context,
            state=RuleState.CONFLICT,
            reason_code=reason,
            stage=RuleEvaluationStage.REQUIREMENT,
            message=rule.messages.conflict,
            applicability_evidence_ids=applicability_ids,
            conflicting_evidence_ids=conflicts,
        )
    if reason is not None:
        return _oracle_result(
            rule,
            context,
            state=RuleState.UNKNOWN,
            reason_code=reason,
            stage=RuleEvaluationStage.REQUIREMENT,
            message=rule.messages.unknown,
            observed=value,
            applicability_evidence_ids=applicability_ids,
            used_evidence_ids=evidence_ids,
        )
    if value is None:
        raise ValueError("resolved requirement cannot omit its value")
    passed = _oracle_apply_operator(rule.operator, value, rule.expected)
    if passed is None:
        return _oracle_result(
            rule,
            context,
            state=RuleState.UNKNOWN,
            reason_code=ReasonCode.TYPE_MISMATCH,
            stage=RuleEvaluationStage.REQUIREMENT,
            message=rule.messages.unknown,
            observed=value,
            applicability_evidence_ids=applicability_ids,
            used_evidence_ids=evidence_ids,
        )
    return _oracle_result(
        rule,
        context,
        state=RuleState.PASS if passed else RuleState.FAIL,
        reason_code=(
            ReasonCode.PREDICATE_SATISFIED if passed else ReasonCode.PREDICATE_NOT_SATISFIED
        ),
        stage=RuleEvaluationStage.REQUIREMENT,
        message=rule.messages.pass_message if passed else rule.messages.fail,
        observed=value,
        applicability_evidence_ids=applicability_ids,
        used_evidence_ids=evidence_ids,
    )


def _oracle_resolve_fact(
    path: str,
    facts: FactSet,
    policy: QualifiedEvidencePolicy | None,
):
    fact = facts.get(path)
    if fact is None or not fact.observations:
        return None, ReasonCode.MISSING_FACT, (), ()
    evidence_ids = tuple(
        sorted(observation.evidence.evidence_id for observation in fact.observations)
    )
    if policy is not None and any(
        not policy.allows(observation.evidence) for observation in fact.observations
    ):
        return None, ReasonCode.EVIDENCE_NOT_QUALIFIED, evidence_ids, ()
    values = tuple(observation.value for observation in fact.observations)
    if any(value is None for value in values):
        return None, ReasonCode.NULL_VALUE, evidence_ids, ()
    first = values[0]
    if any(value != first for value in values[1:]):
        return None, ReasonCode.EVIDENCE_CONFLICT, (), evidence_ids
    return first, None, evidence_ids, ()


def _oracle_apply_operator(operator: Operator, observed, expected) -> bool | None:
    if operator is Operator.EXISTS:
        return True
    if operator is Operator.IN:
        if (
            not isinstance(expected, tuple)
            or not expected
            or type(observed) is not type(expected[0])
        ):
            return None
        return observed in expected
    if expected is None or isinstance(expected, tuple) or type(observed) is not type(expected):
        return None
    if operator is Operator.EQUALS:
        return observed.value == expected.value
    if operator is Operator.NOT_EQUALS:
        return observed.value != expected.value
    if operator is Operator.GTE:
        if not isinstance(observed, (IntegerValue, DecimalValue, DateValue)):
            return None
        return observed.value >= expected.value
    if operator is Operator.LTE:
        if not isinstance(observed, (IntegerValue, DecimalValue, DateValue)):
            return None
        return observed.value <= expected.value
    raise ValueError("semantic oracle received an unsupported operator")


def _oracle_result(
    rule: Rule,
    context: EvaluationContext,
    *,
    state: RuleState,
    reason_code: ReasonCode,
    stage: RuleEvaluationStage,
    message: str,
    observed=None,
    applicability_evidence_ids: tuple[str, ...] = (),
    used_evidence_ids: tuple[str, ...] = (),
    conflicting_evidence_ids: tuple[str, ...] = (),
) -> RuleResult:
    all_used = tuple(
        sorted(
            set(applicability_evidence_ids) | set(used_evidence_ids) | set(conflicting_evidence_ids)
        )
    )
    return RuleResult(
        evaluation_id=context.evaluation_id,
        rule_id=rule.id,
        rule_version=rule.rule_version,
        state=state,
        reason_code=reason_code,
        evaluation_stage=stage,
        severity=rule.severity,
        message=message,
        observed=observed,
        expected=rule.expected,
        applicability_evidence_ids=tuple(sorted(set(applicability_evidence_ids))),
        used_evidence_ids=all_used,
        conflicting_evidence_ids=tuple(sorted(set(conflicting_evidence_ids))),
        normative_references=rule.normative_references,
        as_of=context.as_of,
    )


def _aggregate_matches_results(aggregate, results) -> bool:
    ordered = tuple(sorted(results, key=lambda item: item.rule_id))
    passed = sum(item.state is RuleState.PASS for item in ordered)
    failed = sum(item.state is RuleState.FAIL for item in ordered)
    unknown = sum(item.state is RuleState.UNKNOWN for item in ordered)
    not_applicable = sum(item.state is RuleState.NOT_APPLICABLE for item in ordered)
    conflict = sum(item.state is RuleState.CONFLICT for item in ordered)
    blocking = tuple(item.rule_id for item in ordered if item.state is RuleState.FAIL)
    unknown_ids = tuple(item.rule_id for item in ordered if item.state is RuleState.UNKNOWN)
    conflict_ids = tuple(item.rule_id for item in ordered if item.state is RuleState.CONFLICT)
    applicable = tuple(
        item.rule_id for item in ordered if item.evaluation_stage is RuleEvaluationStage.REQUIREMENT
    )
    if blocking:
        state, reason = AggregateState.NOT_ELIGIBLE, "HARD_FAIL_PRESENT"
    elif unknown_ids or conflict_ids:
        state, reason = AggregateState.NOT_DETERMINABLE, "UNRESOLVED_RULE_RESULTS"
    elif ordered and not_applicable == len(ordered):
        state, reason = AggregateState.NOT_DETERMINABLE, "NO_APPLICABLE_REQUIREMENTS"
    elif ordered:
        state, reason = AggregateState.ELIGIBLE, "ALL_APPLICABLE_RULES_PASSED"
    else:
        state, reason = AggregateState.NOT_DETERMINABLE, "NO_RULE_RESULTS"
    return (
        aggregate.aggregate_state is state
        and aggregate.aggregate_reason_code.value == reason
        and aggregate.total_rules == len(ordered)
        and aggregate.counts.passed == passed
        and aggregate.counts.failed == failed
        and aggregate.counts.unknown == unknown
        and aggregate.counts.not_applicable == not_applicable
        and aggregate.counts.conflict == conflict
        and aggregate.evaluated_rule_ids == tuple(item.rule_id for item in ordered)
        and aggregate.blocking_rule_ids == blocking
        and aggregate.unknown_rule_ids == unknown_ids
        and aggregate.conflicting_rule_ids == conflict_ids
        and aggregate.applicable_rule_ids == applicable
    )
