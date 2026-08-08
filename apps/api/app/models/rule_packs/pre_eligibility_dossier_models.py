from __future__ import annotations

import hmac
from datetime import date
from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from afos_api.rule_packs.case_intake_models import (
    MAX_CASE_EVIDENCE_IDS,
    FactPath,
    Identifier,
    Sha256,
)
from afos_api.rule_packs.models import SEMVER_PATTERN
from afos_api.rules.models import (
    AggregateState,
    ExtractionMethod,
    NormativeReference,
    ReasonCode,
    RuleEvaluationStage,
    RuleState,
    RuleStateCounts,
    SourceType,
)

PRE_ELIGIBILITY_DOSSIER_CONTRACT_VERSION = "afos.pre-eligibility-dossier/v0"
MAX_DOSSIER_RULES = 100
MAX_DOSSIER_EVIDENCE = MAX_CASE_EVIDENCE_IDS
MAX_DOSSIER_ACTIONS = MAX_DOSSIER_RULES
MAX_DOSSIER_FINDINGS = 20
MAX_MARKDOWN_BYTES = 200_000


class PreEligibilityDossierModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )
    __test__: ClassVar[bool] = False


class PreEligibilityDossierStatus(StrEnum):
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"


class PreEligibilityDossierReasonCode(StrEnum):
    INPUT_REVALIDATION_FAILED = "INPUT_REVALIDATION_FAILED"
    EVALUATION_NOT_COMPLETED = "EVALUATION_NOT_COMPLETED"
    REPLAY_FAILED = "REPLAY_FAILED"
    EVALUATION_REPLAY_MISMATCH = "EVALUATION_REPLAY_MISMATCH"
    CROSS_BINDING_MISMATCH = "CROSS_BINDING_MISMATCH"
    LIMIT_EXCEEDED = "LIMIT_EXCEEDED"
    DOSSIER_CONSTRUCTION_FAILED = "DOSSIER_CONSTRUCTION_FAILED"


DOSSIER_FINDING_MESSAGES = {
    PreEligibilityDossierReasonCode.INPUT_REVALIDATION_FAILED: "dossier input revalidation failed",
    PreEligibilityDossierReasonCode.EVALUATION_NOT_COMPLETED: (
        "pre-eligibility evaluation is not completed"
    ),
    PreEligibilityDossierReasonCode.REPLAY_FAILED: (
        "pre-eligibility evaluation replay did not complete"
    ),
    PreEligibilityDossierReasonCode.EVALUATION_REPLAY_MISMATCH: (
        "provided evaluation does not match replay"
    ),
    PreEligibilityDossierReasonCode.CROSS_BINDING_MISMATCH: (
        "dossier input bindings are not coherent"
    ),
    PreEligibilityDossierReasonCode.LIMIT_EXCEEDED: "dossier limits were exceeded",
    PreEligibilityDossierReasonCode.DOSSIER_CONSTRUCTION_FAILED: (
        "dossier construction did not complete"
    ),
}


class RequirementClassification(StrEnum):
    SATISFIED = "SATISFIED"
    NOT_SATISFIED = "NOT_SATISFIED"
    INFORMATION_REQUIRED = "INFORMATION_REQUIRED"
    CONFLICT_REQUIRES_REVIEW = "CONFLICT_REQUIRES_REVIEW"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class DossierActionType(StrEnum):
    ACQUIRE_MISSING_INFORMATION = "ACQUIRE_MISSING_INFORMATION"
    RESOLVE_CONFLICTING_EVIDENCE = "RESOLVE_CONFLICTING_EVIDENCE"
    VERIFY_UNSATISFIED_REQUIREMENT = "VERIFY_UNSATISFIED_REQUIREMENT"


class PreEligibilityDossierFinding(PreEligibilityDossierModel):
    reason_code: PreEligibilityDossierReasonCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_static_message(self) -> PreEligibilityDossierFinding:
        if self.message != DOSSIER_FINDING_MESSAGES[self.reason_code]:
            raise ValueError("finding message must be static")
        return self


class RequirementFinding(PreEligibilityDossierModel):
    rule_id: str = Field(min_length=1, max_length=100)
    rule_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    executable_rule_sha256: Sha256
    title: str = Field(min_length=1, max_length=500)
    fact_path: FactPath
    state: RuleState
    evaluation_stage: RuleEvaluationStage
    reason_code: ReasonCode
    message: str = Field(min_length=1, max_length=2000)
    normative_references: tuple[NormativeReference, ...] = Field(min_length=1, max_length=100)
    used_evidence_ids: tuple[Identifier, ...] = Field(max_length=MAX_DOSSIER_EVIDENCE)
    applicability_evidence_ids: tuple[Identifier, ...] = Field(max_length=MAX_DOSSIER_EVIDENCE)
    conflicting_evidence_ids: tuple[Identifier, ...] = Field(max_length=MAX_DOSSIER_EVIDENCE)
    hard_requirement: Literal[True] = True
    operational_classification: RequirementClassification

    @model_validator(mode="after")
    def validate_finding(self) -> RequirementFinding:
        expected = {
            RuleState.PASS: RequirementClassification.SATISFIED,
            RuleState.FAIL: RequirementClassification.NOT_SATISFIED,
            RuleState.UNKNOWN: RequirementClassification.INFORMATION_REQUIRED,
            RuleState.CONFLICT: RequirementClassification.CONFLICT_REQUIRES_REVIEW,
            RuleState.NOT_APPLICABLE: RequirementClassification.NOT_APPLICABLE,
        }[self.state]
        if self.operational_classification is not expected:
            raise ValueError("operational classification does not match rule state")
        for values in (
            self.used_evidence_ids,
            self.applicability_evidence_ids,
            self.conflicting_evidence_ids,
        ):
            if type(values) is not tuple or values != tuple(sorted(set(values))):
                raise ValueError("evidence identifiers must be built-in ordered tuples")
        if not set(self.applicability_evidence_ids).issubset(self.used_evidence_ids):
            raise ValueError("applicability evidence must be included in used evidence")
        if not set(self.conflicting_evidence_ids).issubset(self.used_evidence_ids):
            raise ValueError("conflicting evidence must be included in used evidence")
        return self


class EvidenceInventoryItem(PreEligibilityDossierModel):
    evidence_id: Identifier
    fact_path: FactPath
    source_type: SourceType
    document_id: Identifier | None = None
    document_version: str | None = Field(default=None, min_length=1, max_length=100)
    extraction_method: ExtractionMethod

    @model_validator(mode="after")
    def validate_document_fields(self) -> EvidenceInventoryItem:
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
            raise ValueError("extraction method is incompatible with source type")
        has_document = self.document_id is not None and self.document_version is not None
        if self.source_type is SourceType.DOCUMENT:
            if not has_document:
                raise ValueError("document evidence requires document identity")
        elif self.document_id is not None or self.document_version is not None:
            raise ValueError("non-document evidence cannot contain document identity")
        return self


class DossierAction(PreEligibilityDossierModel):
    action_type: DossierActionType
    rule_id: str = Field(min_length=1, max_length=100)
    fact_path: FactPath


class DossierScopeAndLimitations(PreEligibilityDossierModel):
    statement_version: Literal["afos.pre-eligibility-dossier-limitations/v0"] = (
        "afos.pre-eligibility-dossier-limitations/v0"
    )
    measure_id: Identifier
    measure_version: str = Field(min_length=1, max_length=100)
    as_of: date
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    missing_fact_paths: tuple[FactPath, ...] = Field(max_length=100)
    areas_not_modeled: tuple[str, ...] = (
        "requirements absent from the executable Rule Pack",
        "administrative discretion and post-submission checks",
    )
    pre_evaluation_statement: Literal[
        "This is a pre-evaluation based on available data and the identified Rule Pack."
    ] = "This is a pre-evaluation based on available data and the identified Rule Pack."
    no_administrative_decision_statement: Literal[
        "This dossier is not an administrative eligibility decision."
    ] = "This dossier is not an administrative eligibility decision."
    human_review_statement: Literal[
        "Human review and release are required before operational use."
    ] = "Human review and release are required before operational use."

    @model_validator(mode="after")
    def validate_static_scope(self) -> DossierScopeAndLimitations:
        expected_areas = (
            "requirements absent from the executable Rule Pack",
            "administrative discretion and post-submission checks",
        )
        if type(self.missing_fact_paths) is not tuple or self.missing_fact_paths != tuple(
            sorted(set(self.missing_fact_paths))
        ):
            raise ValueError("missing fact paths must be a built-in unique ordered tuple")
        if type(self.areas_not_modeled) is not tuple or self.areas_not_modeled != expected_areas:
            raise ValueError("areas not modeled must use the static v0 statements")
        return self


class PreEligibilityDossier(PreEligibilityDossierModel):
    schema_version: Literal["afos.pre-eligibility-dossier/v0"] = (
        PRE_ELIGIBILITY_DOSSIER_CONTRACT_VERSION
    )
    contract_version: Literal[PRE_ELIGIBILITY_DOSSIER_CONTRACT_VERSION] = (
        PRE_ELIGIBILITY_DOSSIER_CONTRACT_VERSION
    )
    dossier_id: Identifier
    case_id: Identifier
    applicant_id: Identifier
    project_id: Identifier
    evaluation_id: Identifier
    measure_id: Identifier
    measure_version: str = Field(min_length=1, max_length=100)
    pack_id: Identifier
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    release_id: Identifier
    prepared_at: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
    as_of: date
    effective_from: date
    effective_to: date | None
    pack_semantic_sha256: Sha256
    draft_pack_semantic_sha256: Sha256
    release_sha256: Sha256
    executable_rule_pack_sha256: Sha256
    fact_set_sha256: Sha256
    case_snapshot_sha256: Sha256
    document_catalog_sha256: Sha256
    runtime_evaluation_sha256: Sha256
    pre_eligibility_evaluation_sha256: Sha256
    eligibility_state: AggregateState
    total_rules: int = Field(ge=1, le=MAX_DOSSIER_RULES)
    counts: RuleStateCounts
    blocking_rule_ids: tuple[str, ...] = Field(max_length=MAX_DOSSIER_RULES)
    requirements: tuple[RequirementFinding, ...] = Field(min_length=1, max_length=MAX_DOSSIER_RULES)
    available_evidence_ids: tuple[Identifier, ...] = Field(max_length=MAX_DOSSIER_EVIDENCE)
    evidence_inventory: tuple[EvidenceInventoryItem, ...] = Field(max_length=MAX_DOSSIER_EVIDENCE)
    actions: tuple[DossierAction, ...] = Field(max_length=MAX_DOSSIER_ACTIONS)
    scope_and_limitations: DossierScopeAndLimitations
    pre_eligibility_dossier_sha256: Sha256

    @field_validator("prepared_at")
    @classmethod
    def validate_timestamp(cls, value: str) -> str:
        from afos_api.rule_packs.test_models import validate_utc_timestamp

        return validate_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_dossier(self) -> PreEligibilityDossier:
        from afos_api.rule_packs.pre_eligibility_dossier_hashes import (
            deterministic_dossier_id,
            pre_eligibility_dossier_sha256,
        )

        keys = tuple((item.rule_id, item.rule_version) for item in self.requirements)
        if type(self.requirements) is not tuple or keys != tuple(sorted(set(keys))):
            raise ValueError("requirements must be a built-in unique ordered tuple")
        if len({item.rule_id for item in self.requirements}) != len(self.requirements):
            raise ValueError("requirements must contain one version per rule identifier")
        if len(self.requirements) != self.total_rules:
            raise ValueError("requirement count mismatch")
        computed_counts = {
            state: sum(item.state is state for item in self.requirements) for state in RuleState
        }
        if (
            self.counts.passed != computed_counts[RuleState.PASS]
            or self.counts.failed != computed_counts[RuleState.FAIL]
            or self.counts.unknown != computed_counts[RuleState.UNKNOWN]
            or self.counts.not_applicable != computed_counts[RuleState.NOT_APPLICABLE]
            or self.counts.conflict != computed_counts[RuleState.CONFLICT]
        ):
            raise ValueError("state counts mismatch")
        if computed_counts[RuleState.FAIL]:
            expected_state = AggregateState.NOT_ELIGIBLE
        elif (
            computed_counts[RuleState.UNKNOWN]
            or computed_counts[RuleState.CONFLICT]
            or computed_counts[RuleState.NOT_APPLICABLE] == self.total_rules
        ):
            expected_state = AggregateState.NOT_DETERMINABLE
        else:
            expected_state = AggregateState.ELIGIBLE
        if self.eligibility_state is not expected_state:
            raise ValueError("eligibility state does not match requirement states")
        expected_blocking = tuple(
            item.rule_id for item in self.requirements if item.state is RuleState.FAIL
        )
        if self.blocking_rule_ids != expected_blocking:
            raise ValueError("blocking rule identifiers mismatch")
        if type(self.blocking_rule_ids) is not tuple or self.blocking_rule_ids != tuple(
            sorted(set(self.blocking_rule_ids))
        ):
            raise ValueError("blocking rule identifiers must be a built-in ordered tuple")
        evidence_keys = tuple(
            (item.evidence_id, item.fact_path) for item in self.evidence_inventory
        )
        if type(self.evidence_inventory) is not tuple or evidence_keys != tuple(
            sorted(set(evidence_keys))
        ):
            raise ValueError("evidence inventory must be a built-in unique ordered tuple")
        evidence_ids = tuple(item.evidence_id for item in self.evidence_inventory)
        if evidence_ids != tuple(sorted(set(evidence_ids))):
            raise ValueError("evidence identifiers must be globally unique and ordered")
        if type(self.available_evidence_ids) is not tuple or self.available_evidence_ids != tuple(
            sorted(set(self.available_evidence_ids))
        ):
            raise ValueError("available evidence identifiers must be a built-in ordered tuple")
        if self.available_evidence_ids != evidence_ids:
            raise ValueError("available evidence identifiers must match evidence inventory")
        referenced_evidence = tuple(
            sorted(
                {
                    evidence_id
                    for item in self.requirements
                    for evidence_id in (
                        *item.used_evidence_ids,
                        *item.applicability_evidence_ids,
                        *item.conflicting_evidence_ids,
                    )
                }
            )
        )
        if not set(referenced_evidence).issubset(self.available_evidence_ids):
            raise ValueError("referenced evidence must be available")
        expected_actions = tuple(
            DossierAction(
                action_type={
                    RequirementClassification.NOT_SATISFIED: (
                        DossierActionType.VERIFY_UNSATISFIED_REQUIREMENT
                    ),
                    RequirementClassification.INFORMATION_REQUIRED: (
                        DossierActionType.ACQUIRE_MISSING_INFORMATION
                    ),
                    RequirementClassification.CONFLICT_REQUIRES_REVIEW: (
                        DossierActionType.RESOLVE_CONFLICTING_EVIDENCE
                    ),
                }[item.operational_classification],
                rule_id=item.rule_id,
                fact_path=item.fact_path,
            )
            for item in self.requirements
            if item.operational_classification
            in {
                RequirementClassification.NOT_SATISFIED,
                RequirementClassification.INFORMATION_REQUIRED,
                RequirementClassification.CONFLICT_REQUIRES_REVIEW,
            }
        )
        if type(self.actions) is not tuple or self.actions != expected_actions:
            raise ValueError("action checklist mismatch")
        if self.dossier_id != deterministic_dossier_id(
            case_id=self.case_id,
            evaluation_sha256=self.pre_eligibility_evaluation_sha256,
        ):
            raise ValueError("dossier identity mismatch")
        if not hmac.compare_digest(self.pack_semantic_sha256, self.draft_pack_semantic_sha256):
            raise ValueError("pack semantic binding mismatch")
        scope = self.scope_and_limitations
        if (
            scope.measure_id != self.measure_id
            or scope.measure_version != self.measure_version
            or scope.as_of != self.as_of
            or scope.pack_version != self.pack_version
        ):
            raise ValueError("scope and dossier binding mismatch")
        if (
            self.effective_from > self.as_of
            or (self.effective_to is not None and self.effective_to < self.as_of)
            or (self.effective_to is not None and self.effective_to < self.effective_from)
        ):
            raise ValueError("effective period is not coherent")
        if type(self) is PreEligibilityDossier and not hmac.compare_digest(
            pre_eligibility_dossier_sha256(self), self.pre_eligibility_dossier_sha256
        ):
            raise ValueError("pre-eligibility dossier hash mismatch")
        return self


class PreEligibilityDossierOutcome(PreEligibilityDossierModel):
    schema_version: Literal["afos.pre-eligibility-dossier-outcome/v0"] = (
        "afos.pre-eligibility-dossier-outcome/v0"
    )
    status: PreEligibilityDossierStatus
    dossier: PreEligibilityDossier | None
    blocking_findings: tuple[PreEligibilityDossierFinding, ...] = Field(
        max_length=MAX_DOSSIER_FINDINGS
    )

    @model_validator(mode="after")
    def validate_outcome(self) -> PreEligibilityDossierOutcome:
        ordered = tuple(
            sorted(set(self.blocking_findings), key=lambda item: item.reason_code.value)
        )
        if type(self.blocking_findings) is not tuple or self.blocking_findings != ordered:
            raise ValueError("blocking findings must be a built-in unique ordered tuple")
        if self.status is PreEligibilityDossierStatus.COMPLETED:
            if self.dossier is None or self.blocking_findings:
                raise ValueError("completed outcome requires only a dossier")
        elif self.dossier is not None or not self.blocking_findings:
            raise ValueError("blocked outcome requires only blocking findings")
        return self
