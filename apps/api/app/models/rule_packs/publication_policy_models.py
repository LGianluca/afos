from __future__ import annotations

import hmac
from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from afos_api.rule_packs.runner_models import TestRunReportStatus
from afos_api.rules.models import AggregateReasonCode, AggregateState, ReasonCode, RuleState

IDENTIFIER_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]*$"
RULE_ID_PATTERN = r"^[A-Z0-9][A-Z0-9._-]*$"
SEMVER_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"
MAX_POLICY_RULES = 100
MAX_VIOLATIONS = 500
MAX_BLOCKING_FINDINGS = 100

CANDIDATE_CONTRACT_VERSION = "afos.test-suite-candidate-snapshot/v0"
RUNNER_CONTRACT_VERSION = "afos.deterministic-test-runner/v0"
RULE_ENGINE_CONTRACT_VERSION = "afos.rule-engine/v0"
EVALUATOR_CONTRACT_VERSION = "afos.publication-policy-evaluator/v0"


class PublicationPolicyModel(BaseModel):
    __test__: ClassVar[bool] = False
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )


class PublicationPolicyEnum(StrEnum):
    __test__ = False


class PublicationPolicyOutcomeStatus(PublicationPolicyEnum):
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"


class PublicationPolicyDecision(PublicationPolicyEnum):
    SATISFIED = "SATISFIED"
    NOT_SATISFIED = "NOT_SATISFIED"


class PublicationPolicyViolationCode(PublicationPolicyEnum):
    TEST_REPORT_NOT_PASSED = "TEST_REPORT_NOT_PASSED"
    DIRECT_COVERAGE_BELOW_MINIMUM = "DIRECT_COVERAGE_BELOW_MINIMUM"
    EXECUTION_COVERAGE_BELOW_MINIMUM = "EXECUTION_COVERAGE_BELOW_MINIMUM"
    DIRECT_CASE_COUNT_BELOW_MINIMUM = "DIRECT_CASE_COUNT_BELOW_MINIMUM"
    REQUIRED_DIRECT_RULE_STATE_MISSING = "REQUIRED_DIRECT_RULE_STATE_MISSING"
    REQUIRED_DIRECT_REASON_CODE_MISSING = "REQUIRED_DIRECT_REASON_CODE_MISSING"
    AGGREGATE_CASE_COUNT_BELOW_MINIMUM = "AGGREGATE_CASE_COUNT_BELOW_MINIMUM"
    REQUIRED_AGGREGATE_STATE_MISSING = "REQUIRED_AGGREGATE_STATE_MISSING"
    REQUIRED_AGGREGATE_REASON_CODE_MISSING = "REQUIRED_AGGREGATE_REASON_CODE_MISSING"


VIOLATION_MESSAGES = {
    PublicationPolicyViolationCode.TEST_REPORT_NOT_PASSED: "test report is not passed",
    PublicationPolicyViolationCode.DIRECT_COVERAGE_BELOW_MINIMUM: (
        "direct coverage is below the policy minimum"
    ),
    PublicationPolicyViolationCode.EXECUTION_COVERAGE_BELOW_MINIMUM: (
        "execution coverage is below the policy minimum"
    ),
    PublicationPolicyViolationCode.DIRECT_CASE_COUNT_BELOW_MINIMUM: (
        "direct case count is below the policy minimum"
    ),
    PublicationPolicyViolationCode.REQUIRED_DIRECT_RULE_STATE_MISSING: (
        "a required direct rule state is missing"
    ),
    PublicationPolicyViolationCode.REQUIRED_DIRECT_REASON_CODE_MISSING: (
        "a required direct reason code is missing"
    ),
    PublicationPolicyViolationCode.AGGREGATE_CASE_COUNT_BELOW_MINIMUM: (
        "aggregate case count is below the policy minimum"
    ),
    PublicationPolicyViolationCode.REQUIRED_AGGREGATE_STATE_MISSING: (
        "a required aggregate state is missing"
    ),
    PublicationPolicyViolationCode.REQUIRED_AGGREGATE_REASON_CODE_MISSING: (
        "a required aggregate reason code is missing"
    ),
}


class PublicationPolicyBlockingReasonCode(PublicationPolicyEnum):
    INPUT_CANDIDATE_INCOHERENT = "INPUT_CANDIDATE_INCOHERENT"
    INPUT_TEST_REPORT_INCOHERENT = "INPUT_TEST_REPORT_INCOHERENT"
    INPUT_POLICY_INCOHERENT = "INPUT_POLICY_INCOHERENT"
    EVALUATION_METADATA_INVALID = "EVALUATION_METADATA_INVALID"
    CONTRACT_VERSION_UNSUPPORTED = "CONTRACT_VERSION_UNSUPPORTED"
    CANDIDATE_REPORT_IDENTITY_MISMATCH = "CANDIDATE_REPORT_IDENTITY_MISMATCH"
    CANDIDATE_REPORT_CATALOG_MISMATCH = "CANDIDATE_REPORT_CATALOG_MISMATCH"
    POLICY_SCOPE_MISMATCH = "POLICY_SCOPE_MISMATCH"
    POLICY_EVALUATION_BUILD_FAILED = "POLICY_EVALUATION_BUILD_FAILED"


BLOCKING_MESSAGES = {
    PublicationPolicyBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT: (
        "candidate input is not coherent"
    ),
    PublicationPolicyBlockingReasonCode.INPUT_TEST_REPORT_INCOHERENT: (
        "test report input is not coherent"
    ),
    PublicationPolicyBlockingReasonCode.INPUT_POLICY_INCOHERENT: (
        "publication policy input is not coherent"
    ),
    PublicationPolicyBlockingReasonCode.EVALUATION_METADATA_INVALID: (
        "evaluation metadata is invalid"
    ),
    PublicationPolicyBlockingReasonCode.CONTRACT_VERSION_UNSUPPORTED: (
        "a required contract version is unsupported"
    ),
    PublicationPolicyBlockingReasonCode.CANDIDATE_REPORT_IDENTITY_MISMATCH: (
        "candidate and test report identity do not match"
    ),
    PublicationPolicyBlockingReasonCode.CANDIDATE_REPORT_CATALOG_MISMATCH: (
        "candidate and test report catalogs do not match"
    ),
    PublicationPolicyBlockingReasonCode.POLICY_SCOPE_MISMATCH: (
        "publication policy scope does not match the candidate"
    ),
    PublicationPolicyBlockingReasonCode.POLICY_EVALUATION_BUILD_FAILED: (
        "publication policy evaluation construction failed"
    ),
}


def _ordered_unique(values: tuple[StrEnum, ...]) -> bool:
    return values == tuple(sorted(set(values), key=lambda item: item.value))


class PublicationPolicyV0(PublicationPolicyModel):
    schema_version: Literal["afos.publication-policy/v0"] = "afos.publication-policy/v0"
    policy_id: str = Field(pattern=IDENTIFIER_PATTERN)
    policy_version: str = Field(pattern=SEMVER_PATTERN)
    candidate_contract_version: str = Field(min_length=1, max_length=100)
    runner_contract_version: str = Field(min_length=1, max_length=100)
    rule_engine_contract_version: str = Field(min_length=1, max_length=100)
    require_test_report_passed: Literal[True]
    minimum_direct_coverage_basis_points: int = Field(ge=0, le=10_000)
    minimum_execution_coverage_basis_points: int = Field(ge=0, le=10_000)
    minimum_direct_cases_per_rule: int = Field(ge=0, le=1_000)
    minimum_aggregate_case_count: int = Field(ge=0, le=1_000)
    required_direct_rule_states_per_rule: tuple[RuleState, ...] = Field(max_length=5)
    required_direct_reason_codes_per_rule: tuple[ReasonCode, ...] = Field(max_length=9)
    required_aggregate_states: tuple[AggregateState, ...] = Field(max_length=3)
    required_aggregate_reason_codes: tuple[AggregateReasonCode, ...] = Field(max_length=5)
    target_pack_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    target_pack_version: str | None = Field(default=None, pattern=SEMVER_PATTERN)
    target_measure_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    target_measure_version: str | None = Field(default=None, min_length=1, max_length=200)
    policy_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator(
        "candidate_contract_version",
        "runner_contract_version",
        "rule_engine_contract_version",
        "target_measure_version",
    )
    @classmethod
    def reject_blank_strings(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("value cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_policy(self) -> PublicationPolicyV0:
        from afos_api.rule_packs.publication_policy_hashes import publication_policy_sha256

        for values in (
            self.required_direct_rule_states_per_rule,
            self.required_direct_reason_codes_per_rule,
            self.required_aggregate_states,
            self.required_aggregate_reason_codes,
        ):
            if not _ordered_unique(values):
                raise ValueError("policy set-like values must be unique and ordered")
        if self.target_pack_version is not None and self.target_pack_id is None:
            raise ValueError("target pack version requires target pack ID")
        if self.target_measure_version is not None and self.target_measure_id is None:
            raise ValueError("target measure version requires target measure ID")
        if not hmac.compare_digest(publication_policy_sha256(self), self.policy_sha256):
            raise ValueError("publication policy hash mismatch")
        return self


class PublicationPolicyRuleEvidence(PublicationPolicyModel):
    rule_id: str = Field(pattern=RULE_ID_PATTERN)
    rule_version: str = Field(pattern=SEMVER_PATTERN)
    direct_case_count: int = Field(ge=0, le=1_000)
    direct_rule_states: tuple[RuleState, ...] = Field(max_length=5)
    direct_reason_codes: tuple[ReasonCode, ...] = Field(max_length=9)

    @model_validator(mode="after")
    def validate_rule_evidence(self) -> PublicationPolicyRuleEvidence:
        if not _ordered_unique(self.direct_rule_states) or not _ordered_unique(
            self.direct_reason_codes
        ):
            raise ValueError("direct evidence values must be unique and ordered")
        if (self.direct_case_count == 0) != (
            not self.direct_rule_states and not self.direct_reason_codes
        ):
            raise ValueError("direct evidence count and observed values are inconsistent")
        return self


class PublicationPolicyEvidenceSnapshot(PublicationPolicyModel):
    candidate_id: str = Field(pattern=IDENTIFIER_PATTERN)
    candidate_sha256: str = Field(pattern=SHA256_PATTERN)
    test_run_id: str = Field(pattern=IDENTIFIER_PATTERN)
    test_report_sha256: str = Field(pattern=SHA256_PATTERN)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN)
    pack_version: str = Field(pattern=SEMVER_PATTERN)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN)
    measure_version: str = Field(min_length=1, max_length=200)
    test_report_status: TestRunReportStatus
    direct_coverage_basis_points: int = Field(ge=0, le=10_000)
    execution_coverage_basis_points: int = Field(ge=0, le=10_000)
    aggregate_case_count: int = Field(ge=0, le=1_000)
    per_rule: tuple[PublicationPolicyRuleEvidence, ...] = Field(
        min_length=1, max_length=MAX_POLICY_RULES
    )
    aggregate_states: tuple[AggregateState, ...] = Field(max_length=3)
    aggregate_reason_codes: tuple[AggregateReasonCode, ...] = Field(max_length=5)

    @field_validator("measure_version")
    @classmethod
    def reject_blank_measure_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("measure version cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_evidence(self) -> PublicationPolicyEvidenceSnapshot:
        rule_keys = tuple((item.rule_id, item.rule_version) for item in self.per_rule)
        if rule_keys != tuple(sorted(rule_keys)) or len(set(rule_keys)) != len(rule_keys):
            raise ValueError("rule evidence must be unique and ordered")
        if len({item.rule_id for item in self.per_rule}) != len(self.per_rule):
            raise ValueError("rule evidence IDs must be unique")
        if not _ordered_unique(self.aggregate_states) or not _ordered_unique(
            self.aggregate_reason_codes
        ):
            raise ValueError("aggregate evidence values must be unique and ordered")
        direct_count = sum(item.direct_case_count > 0 for item in self.per_rule)
        expected_direct_basis_points = direct_count * 10_000 // len(self.per_rule)
        expected_execution_basis_points = (
            10_000 if self.aggregate_case_count > 0 else expected_direct_basis_points
        )
        if (
            self.direct_coverage_basis_points != expected_direct_basis_points
            or self.execution_coverage_basis_points != expected_execution_basis_points
        ):
            raise ValueError("evidence coverage is inconsistent with case evidence")
        if (self.aggregate_case_count == 0) != (
            not self.aggregate_states and not self.aggregate_reason_codes
        ):
            raise ValueError("aggregate evidence count and observed values are inconsistent")
        return self


class PublicationPolicyViolation(PublicationPolicyModel):
    reason_code: PublicationPolicyViolationCode
    message: str
    subject_id: str | None = Field(default=None, pattern=RULE_ID_PATTERN)

    @model_validator(mode="after")
    def validate_violation(self) -> PublicationPolicyViolation:
        if self.message != VIOLATION_MESSAGES[self.reason_code]:
            raise ValueError("publication policy violation message must be static")
        rule_scoped = self.reason_code in {
            PublicationPolicyViolationCode.DIRECT_CASE_COUNT_BELOW_MINIMUM,
            PublicationPolicyViolationCode.REQUIRED_DIRECT_RULE_STATE_MISSING,
            PublicationPolicyViolationCode.REQUIRED_DIRECT_REASON_CODE_MISSING,
        }
        if rule_scoped != (self.subject_id is not None):
            raise ValueError("publication policy violation subject is inconsistent")
        return self


def violation_sort_key(violation: PublicationPolicyViolation) -> tuple[str, str]:
    return violation.reason_code.value, violation.subject_id or ""


def evaluate_policy_violations(
    policy: PublicationPolicyV0,
    evidence: PublicationPolicyEvidenceSnapshot,
) -> tuple[PublicationPolicyViolation, ...]:
    violations: set[PublicationPolicyViolation] = set()

    def add(code: PublicationPolicyViolationCode, subject_id: str | None = None) -> None:
        violations.add(
            PublicationPolicyViolation(
                reason_code=code,
                message=VIOLATION_MESSAGES[code],
                subject_id=subject_id,
            )
        )

    if evidence.test_report_status is not TestRunReportStatus.PASSED:
        add(PublicationPolicyViolationCode.TEST_REPORT_NOT_PASSED)
    if (
        evidence.direct_coverage_basis_points
        < policy.minimum_direct_coverage_basis_points
    ):
        add(PublicationPolicyViolationCode.DIRECT_COVERAGE_BELOW_MINIMUM)
    if (
        evidence.execution_coverage_basis_points
        < policy.minimum_execution_coverage_basis_points
    ):
        add(PublicationPolicyViolationCode.EXECUTION_COVERAGE_BELOW_MINIMUM)
    required_states = set(policy.required_direct_rule_states_per_rule)
    required_reasons = set(policy.required_direct_reason_codes_per_rule)
    for item in evidence.per_rule:
        if item.direct_case_count < policy.minimum_direct_cases_per_rule:
            add(PublicationPolicyViolationCode.DIRECT_CASE_COUNT_BELOW_MINIMUM, item.rule_id)
        if not required_states.issubset(item.direct_rule_states):
            add(
                PublicationPolicyViolationCode.REQUIRED_DIRECT_RULE_STATE_MISSING,
                item.rule_id,
            )
        if not required_reasons.issubset(item.direct_reason_codes):
            add(
                PublicationPolicyViolationCode.REQUIRED_DIRECT_REASON_CODE_MISSING,
                item.rule_id,
            )
    if evidence.aggregate_case_count < policy.minimum_aggregate_case_count:
        add(PublicationPolicyViolationCode.AGGREGATE_CASE_COUNT_BELOW_MINIMUM)
    if not set(policy.required_aggregate_states).issubset(evidence.aggregate_states):
        add(PublicationPolicyViolationCode.REQUIRED_AGGREGATE_STATE_MISSING)
    if not set(policy.required_aggregate_reason_codes).issubset(
        evidence.aggregate_reason_codes
    ):
        add(PublicationPolicyViolationCode.REQUIRED_AGGREGATE_REASON_CODE_MISSING)
    return tuple(sorted(violations, key=violation_sort_key))


class PublicationPolicyEvaluation(PublicationPolicyModel):
    schema_version: Literal["afos.publication-policy-evaluation/v0"] = (
        "afos.publication-policy-evaluation/v0"
    )
    evaluator_contract_version: Literal[EVALUATOR_CONTRACT_VERSION] = EVALUATOR_CONTRACT_VERSION
    candidate_contract_version: Literal[CANDIDATE_CONTRACT_VERSION] = (
        CANDIDATE_CONTRACT_VERSION
    )
    runner_contract_version: Literal[RUNNER_CONTRACT_VERSION] = RUNNER_CONTRACT_VERSION
    rule_engine_contract_version: Literal[RULE_ENGINE_CONTRACT_VERSION] = (
        RULE_ENGINE_CONTRACT_VERSION
    )
    decision: PublicationPolicyDecision
    evaluation_id: str = Field(pattern=IDENTIFIER_PATTERN)
    evaluated_at: str
    evaluated_by: str = Field(pattern=IDENTIFIER_PATTERN)
    candidate_id: str = Field(pattern=IDENTIFIER_PATTERN)
    candidate_sha256: str = Field(pattern=SHA256_PATTERN)
    test_run_id: str = Field(pattern=IDENTIFIER_PATTERN)
    test_report_sha256: str = Field(pattern=SHA256_PATTERN)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN)
    pack_version: str = Field(pattern=SEMVER_PATTERN)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN)
    measure_version: str = Field(min_length=1, max_length=200)
    policy: PublicationPolicyV0
    policy_sha256: str = Field(pattern=SHA256_PATTERN)
    evidence: PublicationPolicyEvidenceSnapshot
    violations: tuple[PublicationPolicyViolation, ...] = Field(max_length=MAX_VIOLATIONS)
    policy_evaluation_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("evaluated_at")
    @classmethod
    def validate_evaluated_at(cls, value: str) -> str:
        from afos_api.rule_packs.test_models import validate_utc_timestamp

        return validate_utc_timestamp(value)

    @field_validator("measure_version")
    @classmethod
    def reject_blank_measure_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("measure version cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_evaluation(self) -> PublicationPolicyEvaluation:
        from afos_api.rule_packs.publication_policy_hashes import (
            publication_policy_evaluation_sha256,
        )

        evidence_identity = (
            self.evidence.candidate_id,
            self.evidence.candidate_sha256,
            self.evidence.test_run_id,
            self.evidence.test_report_sha256,
            self.evidence.pack_id,
            self.evidence.pack_version,
            self.evidence.measure_id,
            self.evidence.measure_version,
        )
        evaluation_identity = (
            self.candidate_id,
            self.candidate_sha256,
            self.test_run_id,
            self.test_report_sha256,
            self.pack_id,
            self.pack_version,
            self.measure_id,
            self.measure_version,
        )
        if evidence_identity != evaluation_identity:
            raise ValueError("evaluation identity must match evidence")
        if self.policy_sha256 != self.policy.policy_sha256:
            raise ValueError("evaluation policy hash must match policy")
        if (
            self.policy.candidate_contract_version != self.candidate_contract_version
            or self.policy.runner_contract_version != self.runner_contract_version
            or self.policy.rule_engine_contract_version != self.rule_engine_contract_version
        ):
            raise ValueError("evaluation contract versions must match policy")
        scope_pairs = (
            (self.policy.target_pack_id, self.pack_id),
            (self.policy.target_pack_version, self.pack_version),
            (self.policy.target_measure_id, self.measure_id),
            (self.policy.target_measure_version, self.measure_version),
        )
        if any(target is not None and target != actual for target, actual in scope_pairs):
            raise ValueError("evaluation identity must match policy scope")
        expected_violations = evaluate_policy_violations(self.policy, self.evidence)
        if self.violations != tuple(sorted(set(self.violations), key=violation_sort_key)):
            raise ValueError("publication policy violations must be unique and ordered")
        if self.violations != expected_violations:
            raise ValueError("publication policy violations are inconsistent")
        expected_decision = (
            PublicationPolicyDecision.SATISFIED
            if not expected_violations
            else PublicationPolicyDecision.NOT_SATISFIED
        )
        if self.decision is not expected_decision:
            raise ValueError("publication policy decision is inconsistent")
        if not hmac.compare_digest(
            publication_policy_evaluation_sha256(self), self.policy_evaluation_sha256
        ):
            raise ValueError("publication policy evaluation hash mismatch")
        return self


class PublicationPolicyBlockingFinding(PublicationPolicyModel):
    reason_code: PublicationPolicyBlockingReasonCode
    message: str
    subject_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)

    @model_validator(mode="after")
    def validate_finding(self) -> PublicationPolicyBlockingFinding:
        if self.message != BLOCKING_MESSAGES[self.reason_code]:
            raise ValueError("publication policy blocking message must be static")
        return self


def blocking_finding_sort_key(
    finding: PublicationPolicyBlockingFinding,
) -> tuple[str, str]:
    return finding.reason_code.value, finding.subject_id or ""


class PublicationPolicyOutcome(PublicationPolicyModel):
    schema_version: Literal["afos.publication-policy-outcome/v0"] = (
        "afos.publication-policy-outcome/v0"
    )
    status: PublicationPolicyOutcomeStatus
    evaluation: PublicationPolicyEvaluation | None
    blocking_findings: tuple[PublicationPolicyBlockingFinding, ...] = Field(
        max_length=MAX_BLOCKING_FINDINGS
    )

    @model_validator(mode="after")
    def validate_outcome(self) -> PublicationPolicyOutcome:
        if self.blocking_findings != tuple(
            sorted(set(self.blocking_findings), key=blocking_finding_sort_key)
        ):
            raise ValueError("blocking findings must be unique and ordered")
        if self.status is PublicationPolicyOutcomeStatus.COMPLETED:
            if self.evaluation is None or self.blocking_findings:
                raise ValueError("completed outcome requires an evaluation and no findings")
        elif self.evaluation is not None or not self.blocking_findings:
            raise ValueError("blocked outcome requires findings and no evaluation")
        return self
