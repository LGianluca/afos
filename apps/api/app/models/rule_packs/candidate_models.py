from __future__ import annotations

import hmac
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from afos_api.rule_packs.models import validate_safe_relative_path
from afos_api.rule_packs.test_models import (
    EditorialAggregateTestSuiteV0,
    EditorialRuleTestSuiteV0,
    validate_utc_timestamp,
)
from afos_api.rules.models import BindingLevel, LifecycleStatus, Rule

IDENTIFIER_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]*$"
SEMVER_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"


class CandidateModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )


class CandidateBoundaryStatus(StrEnum):
    READY_FOR_TEST = "READY_FOR_TEST"


class CandidatePreparationStatus(StrEnum):
    READY = "READY"
    BLOCKED = "BLOCKED"


class CandidateFindingSeverity(StrEnum):
    ERROR = "ERROR"
    INFO = "INFO"


class CandidateArtifactKind(StrEnum):
    MANIFEST = "MANIFEST"
    RULE = "RULE"
    RULE_TEST_SUITE = "RULE_TEST_SUITE"
    AGGREGATE_TEST_SUITE = "AGGREGATE_TEST_SUITE"


class CandidateSuiteKind(StrEnum):
    RULE = "RULE"
    AGGREGATE = "AGGREGATE"


class CandidatePreparationReasonCode(StrEnum):
    INPUT_MODEL_INCOHERENT = "INPUT_MODEL_INCOHERENT"
    DRAFT_VALIDATION_INVALID = "DRAFT_VALIDATION_INVALID"
    DRAFT_MANIFEST_MISSING = "DRAFT_MANIFEST_MISSING"
    DRAFT_PACK_HASH_MISSING = "DRAFT_PACK_HASH_MISSING"
    DRAFT_PACK_HASH_MISMATCH = "DRAFT_PACK_HASH_MISMATCH"
    PACK_EMPTY = "PACK_EMPTY"
    RULE_DECLARATION_MISMATCH = "RULE_DECLARATION_MISMATCH"
    DUPLICATE_RULE_ID = "DUPLICATE_RULE_ID"
    DUPLICATE_RULE_ID_VERSION = "DUPLICATE_RULE_ID_VERSION"
    RULE_STATE_INVALID = "RULE_STATE_INVALID"
    EXECUTABLE_RULE_FORBIDDEN = "EXECUTABLE_RULE_FORBIDDEN"
    ARTIFACT_MODEL_INCOHERENT = "ARTIFACT_MODEL_INCOHERENT"
    ARTIFACT_PATH_INVALID = "ARTIFACT_PATH_INVALID"
    ARTIFACT_PATH_COLLISION = "ARTIFACT_PATH_COLLISION"
    ARTIFACT_DUPLICATE = "ARTIFACT_DUPLICATE"
    ARTIFACT_MISSING = "ARTIFACT_MISSING"
    ARTIFACT_UNDECLARED = "ARTIFACT_UNDECLARED"
    ARTIFACT_CONTENT_INVALID = "ARTIFACT_CONTENT_INVALID"
    ARTIFACT_SIZE_LIMIT_EXCEEDED = "ARTIFACT_SIZE_LIMIT_EXCEEDED"
    ARTIFACT_PACK_SIZE_LIMIT_EXCEEDED = "ARTIFACT_PACK_SIZE_LIMIT_EXCEEDED"
    ARTIFACT_COUNT_LIMIT_EXCEEDED = "ARTIFACT_COUNT_LIMIT_EXCEEDED"
    ARTIFACT_SOURCE_HASH_PENDING = "ARTIFACT_SOURCE_HASH_PENDING"
    ARTIFACT_SOURCE_HASH_MISMATCH = "ARTIFACT_SOURCE_HASH_MISMATCH"
    ARTIFACT_SEMANTIC_HASH_MISMATCH = "ARTIFACT_SEMANTIC_HASH_MISMATCH"
    ARTIFACT_SET_HASH_MISMATCH = "ARTIFACT_SET_HASH_MISMATCH"
    SOURCE_NOT_VERIFIED = "SOURCE_NOT_VERIFIED"
    SOURCE_PENDING = "SOURCE_PENDING"
    SOURCE_URI_INCOMPLETE = "SOURCE_URI_INCOMPLETE"
    SOURCE_CONTENT_HASH_INCOMPLETE = "SOURCE_CONTENT_HASH_INCOMPLETE"
    SOURCE_RETRIEVED_AT_MISSING = "SOURCE_RETRIEVED_AT_MISSING"
    INTERPRETATION_NOT_APPROVED = "INTERPRETATION_NOT_APPROVED"
    INTERPRETATION_REVIEW_INCOMPLETE = "INTERPRETATION_REVIEW_INCOMPLETE"
    INTERPRETATION_REVIEW_NOT_INDEPENDENT = "INTERPRETATION_REVIEW_NOT_INDEPENDENT"
    PROVENANCE_REFERENCE_ORPHAN = "PROVENANCE_REFERENCE_ORPHAN"
    PROVENANCE_REFERENCE_AMBIGUOUS = "PROVENANCE_REFERENCE_AMBIGUOUS"
    PROVENANCE_CHAIN_INCOMPLETE = "PROVENANCE_CHAIN_INCOMPLETE"
    UNRESOLVED_DRAFT_WARNING = "UNRESOLVED_DRAFT_WARNING"
    UNKNOWN_DRAFT_WARNING = "UNKNOWN_DRAFT_WARNING"
    FINDING_LIMIT_EXCEEDED = "FINDING_LIMIT_EXCEEDED"
    TEST_FILE_UNSAFE = "TEST_FILE_UNSAFE"
    TEST_SCHEMA_UNSUPPORTED = "TEST_SCHEMA_UNSUPPORTED"
    TEST_SCHEMA_INVALID = "TEST_SCHEMA_INVALID"
    TEST_SUITE_EMPTY = "TEST_SUITE_EMPTY"
    TEST_SUITE_CASE_LIMIT_EXCEEDED = "TEST_SUITE_CASE_LIMIT_EXCEEDED"
    CANDIDATE_CASE_LIMIT_EXCEEDED = "CANDIDATE_CASE_LIMIT_EXCEEDED"
    RULE_TEST_SUITE_MISSING = "RULE_TEST_SUITE_MISSING"
    DUPLICATE_SUITE_ID = "DUPLICATE_SUITE_ID"
    DUPLICATE_TEST_CASE_ID = "DUPLICATE_TEST_CASE_ID"
    DUPLICATE_TEST_CASE_SEMANTICS = "DUPLICATE_TEST_CASE_SEMANTICS"
    TEST_TARGET_NOT_FOUND = "TEST_TARGET_NOT_FOUND"
    TEST_TARGET_VERSION_MISMATCH = "TEST_TARGET_VERSION_MISMATCH"
    EXPECTED_RESULT_INCOHERENT = "EXPECTED_RESULT_INCOHERENT"
    EXPECTED_EVIDENCE_INCOHERENT = "EXPECTED_EVIDENCE_INCOHERENT"
    EXPECTED_NORMATIVE_REFERENCES_INCOHERENT = "EXPECTED_NORMATIVE_REFERENCES_INCOHERENT"
    CANDIDATE_TIMESTAMP_INVALID = "CANDIDATE_TIMESTAMP_INVALID"
    CANDIDATE_HASH_MISMATCH = "CANDIDATE_HASH_MISMATCH"
    CANDIDATE_READY = "CANDIDATE_READY"


FINDING_MESSAGES = {
    code: code.value.replace("_", " ").lower() for code in CandidatePreparationReasonCode
}
FINDING_MESSAGES[CandidatePreparationReasonCode.CANDIDATE_READY] = (
    "candidate snapshot is ready for deterministic testing"
)


class CandidateArtifactRef(CandidateModel):
    artifact_kind: CandidateArtifactKind
    source_file: str
    source_sha256: str = Field(pattern=SHA256_PATTERN)
    semantic_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("source_file")
    @classmethod
    def validate_source_file(cls, value: str) -> str:
        return validate_safe_relative_path(value, require_yaml=True)


class CandidateRuleSnapshot(CandidateModel):
    rule: Rule
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN)
    interpretation_id: str = Field(pattern=IDENTIFIER_PATTERN)
    interpretation_version: str = Field(pattern=SEMVER_PATTERN)
    source_file: str
    source_sha256: str = Field(pattern=SHA256_PATTERN)
    semantic_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("source_file")
    @classmethod
    def validate_source_file(cls, value: str) -> str:
        return validate_safe_relative_path(value, required_directory="rules", require_yaml=True)

    @model_validator(mode="after")
    def enforce_draft_snapshot(self) -> CandidateRuleSnapshot:
        from afos_api.rule_packs.canonical import editorial_rule_projection

        if (
            self.rule.lifecycle_status is not LifecycleStatus.DRAFT
            or self.rule.binding_level is not BindingLevel.UNVALIDATED
        ):
            raise ValueError("candidate rules must remain DRAFT and UNVALIDATED")
        if self.rule.is_executable:
            raise ValueError("candidate rules cannot be executable")
        projection = editorial_rule_projection(
            rule=self.rule,
            measure_id=self.measure_id,
            interpretation_id=self.interpretation_id,
            interpretation_version=self.interpretation_version,
        )
        # Rule semantic hashes predate domain-separated candidate hashes.
        from afos_api.rule_packs.canonical import semantic_sha256

        if not hmac.compare_digest(semantic_sha256(projection), self.semantic_sha256):
            raise ValueError("candidate rule semantic hash mismatch")
        return self


class CandidateTestCaseRef(CandidateModel):
    test_case_id: str = Field(pattern=IDENTIFIER_PATTERN)
    semantic_sha256: str = Field(pattern=SHA256_PATTERN)


CandidateSuite = Annotated[
    EditorialRuleTestSuiteV0 | EditorialAggregateTestSuiteV0,
    Field(discriminator="schema_version"),
]


class CandidateSuiteSnapshot(CandidateModel):
    kind: CandidateSuiteKind
    source_file: str
    source_sha256: str = Field(pattern=SHA256_PATTERN)
    semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    suite: CandidateSuite
    test_cases: tuple[CandidateTestCaseRef, ...]

    @field_validator("source_file")
    @classmethod
    def validate_source_file(cls, value: str) -> str:
        return validate_safe_relative_path(value, required_directory="tests", require_yaml=True)

    @model_validator(mode="after")
    def validate_suite_snapshot(self) -> CandidateSuiteSnapshot:
        from afos_api.rule_packs.candidate_hashes import test_case_semantic_sha256

        expected_kind = (
            CandidateSuiteKind.RULE
            if isinstance(self.suite, EditorialRuleTestSuiteV0)
            else CandidateSuiteKind.AGGREGATE
        )
        if self.kind is not expected_kind:
            raise ValueError("suite kind does not match suite schema")
        case_ids = tuple(case.test_case_id for case in self.suite.cases)
        reference_ids = tuple(case.test_case_id for case in self.test_cases)
        if case_ids != tuple(sorted(case_ids)) or reference_ids != tuple(sorted(reference_ids)):
            raise ValueError("candidate suite cases must be canonically ordered")
        if case_ids != reference_ids:
            raise ValueError("candidate suite case references must be complete")
        if len(set(reference_ids)) != len(reference_ids):
            raise ValueError("candidate suite case references must be unique")
        for case, reference in zip(self.suite.cases, self.test_cases, strict=True):
            actual_hash = test_case_semantic_sha256(
                case,
                kind=self.kind.value,
                pack_id=self.suite.pack_id,
                pack_version=self.suite.pack_version,
            )
            if not hmac.compare_digest(actual_hash, reference.semantic_sha256):
                raise ValueError("candidate test case semantic hash mismatch")
            fact_paths = tuple(item.path for item in case.facts.facts)
            if fact_paths != tuple(sorted(fact_paths)):
                raise ValueError("candidate facts must be canonically ordered")
            for fact in case.facts.facts:
                evidence_ids = tuple(item.evidence.evidence_id for item in fact.observations)
                if evidence_ids != tuple(sorted(evidence_ids)):
                    raise ValueError("candidate observations must be canonically ordered")
            expected = case.expected_result
            for field in (
                "applicability_evidence_ids",
                "used_evidence_ids",
                "conflicting_evidence_ids",
                "evaluated_rule_ids",
                "blocking_rule_ids",
                "unknown_rule_ids",
                "conflicting_rule_ids",
                "applicable_rule_ids",
            ):
                values = getattr(expected, field, None)
                if values is not None and values != tuple(sorted(values)):
                    raise ValueError("candidate expected IDs must be canonically ordered")
            references = getattr(expected, "normative_references", None)
            if references is not None:
                keys = tuple(item.key for item in references)
                if keys != tuple(sorted(keys)):
                    raise ValueError("candidate normative references must be canonically ordered")
        return self


class CandidateContractViolation(StrEnum):
    MEASURE_MISMATCH = "MEASURE_MISMATCH"
    SUITE_PACK_MISMATCH = "SUITE_PACK_MISMATCH"
    TARGET_NOT_FOUND = "TARGET_NOT_FOUND"
    TARGET_VERSION_MISMATCH = "TARGET_VERSION_MISMATCH"
    EXPECTED_RESULT_INCOHERENT = "EXPECTED_RESULT_INCOHERENT"
    EXPECTED_EVIDENCE_INCOHERENT = "EXPECTED_EVIDENCE_INCOHERENT"
    EXPECTED_NORMATIVE_REFERENCES_INCOHERENT = "EXPECTED_NORMATIVE_REFERENCES_INCOHERENT"
    AGGREGATE_RULE_SET_INCOHERENT = "AGGREGATE_RULE_SET_INCOHERENT"


def candidate_contract_violations(
    *,
    pack_id: str,
    pack_version: str,
    measure_id: str,
    rules: tuple[CandidateRuleSnapshot, ...],
    suites: tuple[CandidateSuiteSnapshot, ...],
) -> tuple[tuple[CandidateContractViolation, str | None], ...]:
    """Validate cross-snapshot invariants shared by preparation and the public model."""
    violations: set[tuple[CandidateContractViolation, str | None]] = set()
    rule_map = {(item.rule.id, item.rule.rule_version): item.rule for item in rules}
    rule_ids = {item[0] for item in rule_map}
    candidate_rule_ids = tuple(sorted(rule_ids))
    if any(item.measure_id != measure_id for item in rules):
        violations.add((CandidateContractViolation.MEASURE_MISMATCH, None))

    for snapshot in suites:
        suite = snapshot.suite
        if suite.pack_id != pack_id or suite.pack_version != pack_version:
            violations.add((CandidateContractViolation.SUITE_PACK_MISMATCH, suite.suite_id))
        for case in suite.cases:
            subject = case.test_case_id
            try:
                context = case.evaluation_context.to_engine()
                case.facts.to_engine()
                expected = case.expected_result.to_engine()
            except (TypeError, ValueError, ValidationError):
                violations.add((CandidateContractViolation.EXPECTED_RESULT_INCOHERENT, subject))
                continue
            if isinstance(suite, EditorialRuleTestSuiteV0):
                rule = rule_map.get((case.rule_id, case.rule_version))
                if rule is None:
                    violation = (
                        CandidateContractViolation.TARGET_VERSION_MISMATCH
                        if case.rule_id in rule_ids
                        else CandidateContractViolation.TARGET_NOT_FOUND
                    )
                    violations.add((violation, subject))
                    continue
                if (
                    case.test_case_id != context.evaluation_id
                    or expected.evaluation_id != context.evaluation_id
                    or expected.as_of != context.as_of
                    or expected.rule_id != case.rule_id
                    or expected.rule_version != case.rule_version
                    or expected.rule_id != rule.id
                    or expected.rule_version != rule.rule_version
                    or expected.severity != rule.severity
                    or expected.expected != rule.expected
                ):
                    violations.add((CandidateContractViolation.EXPECTED_RESULT_INCOHERENT, subject))
                references = tuple(
                    sorted(
                        rule.normative_references,
                        key=lambda item: (
                            item.source_id,
                            item.source_version,
                            item.locator,
                        ),
                    )
                )
                if expected.normative_references != references:
                    violations.add(
                        (
                            CandidateContractViolation.EXPECTED_NORMATIVE_REFERENCES_INCOHERENT,
                            subject,
                        )
                    )
                evidence_ids = set(case.facts.evidence_ids)
                referenced = set(expected.used_evidence_ids)
                referenced.update(expected.applicability_evidence_ids)
                referenced.update(expected.conflicting_evidence_ids)
                if not referenced.issubset(evidence_ids):
                    violations.add(
                        (CandidateContractViolation.EXPECTED_EVIDENCE_INCOHERENT, subject)
                    )
            else:
                if (
                    case.test_case_id != context.evaluation_id
                    or expected.evaluation_id != context.evaluation_id
                    or expected.as_of != context.as_of
                ):
                    violations.add((CandidateContractViolation.EXPECTED_RESULT_INCOHERENT, subject))
                aggregate_rule_ids = (
                    expected.evaluated_rule_ids,
                    expected.blocking_rule_ids,
                    expected.unknown_rule_ids,
                    expected.conflicting_rule_ids,
                    expected.applicable_rule_ids,
                )
                if (
                    expected.total_rules != len(rules)
                    or expected.evaluated_rule_ids != candidate_rule_ids
                    or any(not set(values).issubset(rule_ids) for values in aggregate_rule_ids)
                ):
                    violations.add(
                        (CandidateContractViolation.AGGREGATE_RULE_SET_INCOHERENT, subject)
                    )
    return tuple(sorted(violations, key=lambda item: (item[0].value, item[1] or "")))


class PublicationCandidate(CandidateModel):
    schema_version: Literal["afos.publication-candidate/v0"]
    candidate_contract_version: Literal["afos.test-suite-candidate-snapshot/v0"]
    status: Literal[CandidateBoundaryStatus.READY_FOR_TEST]
    candidate_id: str = Field(pattern=IDENTIFIER_PATTERN)
    created_at: str
    created_by: str = Field(pattern=IDENTIFIER_PATTERN)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN)
    pack_version: str = Field(pattern=SEMVER_PATTERN)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN)
    measure_version: str = Field(min_length=1)
    draft_pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    artifact_set_sha256: str = Field(pattern=SHA256_PATTERN)
    rules: tuple[CandidateRuleSnapshot, ...] = Field(min_length=1)
    test_suites: tuple[CandidateSuiteSnapshot, ...] = Field(min_length=1)
    artifacts: tuple[CandidateArtifactRef, ...] = Field(min_length=1)
    candidate_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("created_at")
    @classmethod
    def validate_created_at(cls, value: str) -> str:
        return validate_utc_timestamp(value)

    @field_validator("measure_version")
    @classmethod
    def validate_measure_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("measure_version cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_candidate(self) -> PublicationCandidate:
        from afos_api.rule_packs.candidate_hashes import (
            artifact_set_sha256,
            candidate_sha256,
            test_suite_semantic_sha256,
        )

        rule_keys = tuple((item.rule.id, item.rule.rule_version) for item in self.rules)
        if rule_keys != tuple(sorted(rule_keys)) or len(set(rule_keys)) != len(rule_keys):
            raise ValueError("candidate rules must be unique and canonically ordered")
        if len({item.rule.id for item in self.rules}) != len(self.rules):
            raise ValueError("candidate rule IDs must be unique")
        if candidate_contract_violations(
            pack_id=self.pack_id,
            pack_version=self.pack_version,
            measure_id=self.measure_id,
            rules=self.rules,
            suites=self.test_suites,
        ):
            raise ValueError("candidate cross-snapshot contract is inconsistent")

        suite_keys = tuple(
            (item.kind.value, item.suite.suite_id, item.source_file) for item in self.test_suites
        )
        if suite_keys != tuple(sorted(suite_keys)) or len(set(suite_keys)) != len(suite_keys):
            raise ValueError("candidate suites must be unique and canonically ordered")
        if not any(item.kind is CandidateSuiteKind.RULE for item in self.test_suites):
            raise ValueError("candidate requires at least one rule test suite")

        suite_ids = tuple(item.suite.suite_id for item in self.test_suites)
        case_refs = tuple(case for suite in self.test_suites for case in suite.test_cases)
        case_ids = tuple(item.test_case_id for item in case_refs)
        case_hashes = tuple(item.semantic_sha256 for item in case_refs)
        if len(set(suite_ids)) != len(suite_ids):
            raise ValueError("suite IDs must be unique across the candidate")
        if len(case_ids) > 1_000:
            raise ValueError("candidate cannot contain more than 1000 test cases")
        if len(set(case_ids)) != len(case_ids):
            raise ValueError("test case IDs must be unique across the candidate")
        if len(set(case_hashes)) != len(case_hashes):
            raise ValueError("test cases must be semantically unique")

        artifact_keys = tuple(
            (item.artifact_kind.value, item.source_file) for item in self.artifacts
        )
        if artifact_keys != tuple(sorted(artifact_keys)) or len(set(artifact_keys)) != len(
            artifact_keys
        ):
            raise ValueError("candidate artifacts must be unique and canonically ordered")
        if len({item.source_file for item in self.artifacts}) != len(self.artifacts):
            raise ValueError("candidate artifact paths must be unique")
        manifest_artifacts = tuple(
            item for item in self.artifacts if item.artifact_kind is CandidateArtifactKind.MANIFEST
        )
        if len(manifest_artifacts) != 1 or manifest_artifacts[0].source_file != "manifest.yaml":
            raise ValueError("candidate requires exactly one manifest artifact")
        artifact_by_path = {item.source_file: item for item in self.artifacts}
        expected_paths = {"manifest.yaml"}
        for rule in self.rules:
            expected_paths.add(rule.source_file)
            artifact = artifact_by_path.get(rule.source_file)
            if (
                artifact is None
                or artifact.artifact_kind is not CandidateArtifactKind.RULE
                or artifact.source_sha256 != rule.source_sha256
                or artifact.semantic_sha256 != rule.semantic_sha256
            ):
                raise ValueError("candidate rule artifact is inconsistent")
        for suite in self.test_suites:
            expected_paths.add(suite.source_file)
            artifact = artifact_by_path.get(suite.source_file)
            expected_artifact_kind = (
                CandidateArtifactKind.RULE_TEST_SUITE
                if suite.kind is CandidateSuiteKind.RULE
                else CandidateArtifactKind.AGGREGATE_TEST_SUITE
            )
            if (
                artifact is None
                or artifact.artifact_kind is not expected_artifact_kind
                or artifact.source_sha256 != suite.source_sha256
                or artifact.semantic_sha256 != suite.semantic_sha256
            ):
                raise ValueError("candidate suite artifact is inconsistent")
        if set(artifact_by_path) != expected_paths:
            raise ValueError("candidate artifact set is not complete")

        for suite in self.test_suites:
            actual = test_suite_semantic_sha256(suite.suite)
            if not hmac.compare_digest(actual, suite.semantic_sha256):
                raise ValueError("test suite semantic hash mismatch")
        if not hmac.compare_digest(artifact_set_sha256(self.artifacts), self.artifact_set_sha256):
            raise ValueError("artifact set hash mismatch")
        if not hmac.compare_digest(candidate_sha256(self), self.candidate_sha256):
            raise ValueError("candidate hash mismatch")
        return self


class CandidatePreparationFinding(CandidateModel):
    reason_code: CandidatePreparationReasonCode
    severity: CandidateFindingSeverity
    message: str
    subject_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)

    @model_validator(mode="after")
    def validate_static_message(self) -> CandidatePreparationFinding:
        if self.message != FINDING_MESSAGES[self.reason_code]:
            raise ValueError("candidate finding message must be static")
        if (
            self.reason_code is CandidatePreparationReasonCode.CANDIDATE_READY
            and self.severity is not CandidateFindingSeverity.INFO
        ):
            raise ValueError("candidate ready must be informational")
        if (
            self.reason_code is not CandidatePreparationReasonCode.CANDIDATE_READY
            and self.severity is not CandidateFindingSeverity.ERROR
        ):
            raise ValueError("blocking findings must be errors")
        return self


def candidate_finding_sort_key(
    finding: CandidatePreparationFinding,
) -> tuple[int, str, str]:
    severity_rank = 0 if finding.severity is CandidateFindingSeverity.ERROR else 1
    return severity_rank, finding.reason_code.value, finding.subject_id or ""


class CandidatePreparationReport(CandidateModel):
    schema_version: Literal["afos.candidate-preparation-report/v0"] = (
        "afos.candidate-preparation-report/v0"
    )
    status: CandidatePreparationStatus
    candidate_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    pack_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    pack_version: str | None = Field(default=None, pattern=SEMVER_PATTERN)
    error_count: int = Field(ge=0)
    info_count: int = Field(ge=0)
    findings: tuple[CandidatePreparationFinding, ...] = Field(max_length=1_000)

    @model_validator(mode="after")
    def validate_report(self) -> CandidatePreparationReport:
        errors = sum(item.severity is CandidateFindingSeverity.ERROR for item in self.findings)
        info = sum(item.severity is CandidateFindingSeverity.INFO for item in self.findings)
        if (errors, info) != (self.error_count, self.info_count):
            raise ValueError("candidate finding counts must match findings")
        if self.findings != tuple(sorted(self.findings, key=candidate_finding_sort_key)):
            raise ValueError("candidate findings must be deterministically ordered")
        if self.status is CandidatePreparationStatus.READY:
            if errors or tuple(item.reason_code for item in self.findings) != (
                CandidatePreparationReasonCode.CANDIDATE_READY,
            ):
                raise ValueError("ready report requires only CANDIDATE_READY")
            if self.candidate_id is None or self.pack_id is None or self.pack_version is None:
                raise ValueError("ready report requires candidate and pack identity")
        elif not errors:
            raise ValueError("blocked report requires at least one error")
        return self


class CandidatePreparationOutcome(CandidateModel):
    report: CandidatePreparationReport
    candidate: PublicationCandidate | None

    @model_validator(mode="after")
    def validate_outcome(self) -> CandidatePreparationOutcome:
        if self.report.status is CandidatePreparationStatus.READY:
            if self.candidate is None:
                raise ValueError("ready outcome requires a candidate")
            if (
                self.report.candidate_id != self.candidate.candidate_id
                or self.report.pack_id != self.candidate.pack_id
                or self.report.pack_version != self.candidate.pack_version
            ):
                raise ValueError("candidate and pack identity must match the report")
        elif self.candidate is not None:
            raise ValueError("blocked outcome cannot contain a candidate")
        return self
