from __future__ import annotations

import hmac
from enum import StrEnum
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from afos_api.rules.engine import aggregate_results
from afos_api.rules.models import (
    AggregateReasonCode,
    AggregateResult,
    AggregateState,
    EvaluationContext,
    ReasonCode,
    RuleResult,
    RuleState,
)

IDENTIFIER_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]*$"
RULE_ID_PATTERN = r"^[A-Z0-9][A-Z0-9._-]*$"
SEMVER_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"
MAX_FINDINGS = 100
MAX_RUNNER_RULES = 100


class RunnerModel(BaseModel):
    __test__: ClassVar[bool] = False
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )


class RunnerEnum(StrEnum):
    __test__ = False


class TestRunOutcomeStatus(RunnerEnum):
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"


class TestRunReportStatus(RunnerEnum):
    PASSED = "PASSED"
    FAILED = "FAILED"


class TestCaseStatus(RunnerEnum):
    PASSED = "PASSED"
    FAILED = "FAILED"


class TestCaseKind(RunnerEnum):
    RULE = "RULE"
    AGGREGATE = "AGGREGATE"


class TestRunFindingSeverity(RunnerEnum):
    ERROR = "ERROR"


class TestRunBlockingReasonCode(RunnerEnum):
    INPUT_CANDIDATE_INCOHERENT = "INPUT_CANDIDATE_INCOHERENT"
    RUN_METADATA_INVALID = "RUN_METADATA_INVALID"
    CANDIDATE_NOT_READY = "CANDIDATE_NOT_READY"
    CANDIDATE_RULE_LIMIT_EXCEEDED = "CANDIDATE_RULE_LIMIT_EXCEEDED"
    SAME_PATH_APPLICABILITY_UNSUPPORTED = "SAME_PATH_APPLICABILITY_UNSUPPORTED"
    TEMPORARY_RULE_CONVERSION_FAILED = "TEMPORARY_RULE_CONVERSION_FAILED"
    TEST_EXECUTION_ERROR = "TEST_EXECUTION_ERROR"
    TEST_REPORT_BUILD_FAILED = "TEST_REPORT_BUILD_FAILED"


BLOCKING_MESSAGES = {
    TestRunBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT: (
        "candidate input is not a coherent publication candidate"
    ),
    TestRunBlockingReasonCode.RUN_METADATA_INVALID: "run metadata is invalid",
    TestRunBlockingReasonCode.CANDIDATE_NOT_READY: "candidate is not ready for testing",
    TestRunBlockingReasonCode.CANDIDATE_RULE_LIMIT_EXCEEDED: (
        "candidate exceeds the deterministic runner rule limit"
    ),
    TestRunBlockingReasonCode.SAME_PATH_APPLICABILITY_UNSUPPORTED: (
        "same-path predicate applicability is unsupported"
    ),
    TestRunBlockingReasonCode.TEMPORARY_RULE_CONVERSION_FAILED: (
        "temporary rule conversion failed"
    ),
    TestRunBlockingReasonCode.TEST_EXECUTION_ERROR: "test execution failed structurally",
    TestRunBlockingReasonCode.TEST_REPORT_BUILD_FAILED: "test report construction failed",
}


class RuleResultMismatchField(RunnerEnum):
    EVALUATION_ID = "evaluation_id"
    RULE_ID = "rule_id"
    RULE_VERSION = "rule_version"
    STATE = "state"
    REASON_CODE = "reason_code"
    EVALUATION_STAGE = "evaluation_stage"
    SEVERITY = "severity"
    MESSAGE = "message"
    OBSERVED = "observed"
    EXPECTED = "expected"
    APPLICABILITY_EVIDENCE_IDS = "applicability_evidence_ids"
    USED_EVIDENCE_IDS = "used_evidence_ids"
    CONFLICTING_EVIDENCE_IDS = "conflicting_evidence_ids"
    NORMATIVE_REFERENCES = "normative_references"
    AS_OF = "as_of"


class AggregateResultMismatchField(RunnerEnum):
    EVALUATION_ID = "evaluation_id"
    AS_OF = "as_of"
    AGGREGATE_STATE = "aggregate_state"
    AGGREGATE_REASON_CODE = "aggregate_reason_code"
    TOTAL_RULES = "total_rules"
    COUNTS = "counts"
    EVALUATED_RULE_IDS = "evaluated_rule_ids"
    BLOCKING_RULE_IDS = "blocking_rule_ids"
    UNKNOWN_RULE_IDS = "unknown_rule_ids"
    CONFLICTING_RULE_IDS = "conflicting_rule_ids"
    APPLICABLE_RULE_IDS = "applicable_rule_ids"


RULE_RESULT_FIELDS = tuple(field.value for field in RuleResultMismatchField)
AGGREGATE_RESULT_FIELDS = tuple(field.value for field in AggregateResultMismatchField)


def rule_result_mismatches(
    actual: RuleResult, expected: RuleResult
) -> tuple[RuleResultMismatchField, ...]:
    return tuple(
        sorted(
            (
                field
                for field in RuleResultMismatchField
                if getattr(actual, field.value) != getattr(expected, field.value)
            ),
            key=lambda item: item.value,
        )
    )


def aggregate_result_mismatches(
    actual: AggregateResult, expected: AggregateResult
) -> tuple[AggregateResultMismatchField, ...]:
    return tuple(
        sorted(
            (
                field
                for field in AggregateResultMismatchField
                if getattr(actual, field.value) != getattr(expected, field.value)
            ),
            key=lambda item: item.value,
        )
    )


def _validated_rule_result(value: RuleResult) -> RuleResult:
    return RuleResult.model_validate_json(value.model_dump_json())


def _validated_aggregate_result(value: AggregateResult) -> AggregateResult:
    return AggregateResult.model_validate_json(value.model_dump_json())


class TestRunFinding(RunnerModel):
    severity: Literal[TestRunFindingSeverity.ERROR] = TestRunFindingSeverity.ERROR
    reason_code: TestRunBlockingReasonCode
    message: str
    subject_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)

    @model_validator(mode="after")
    def validate_finding(self) -> TestRunFinding:
        if self.message != BLOCKING_MESSAGES[self.reason_code]:
            raise ValueError("test run finding message must be static")
        return self


def finding_sort_key(finding: TestRunFinding) -> tuple[str, str, str]:
    return finding.severity.value, finding.reason_code.value, finding.subject_id or ""


class CandidateRuleIdentity(RunnerModel):
    rule_id: str = Field(pattern=RULE_ID_PATTERN)
    rule_version: str = Field(pattern=SEMVER_PATTERN)


class CandidateTestCaseIdentity(RunnerModel):
    test_case_id: str = Field(pattern=IDENTIFIER_PATTERN)
    semantic_sha256: str = Field(pattern=SHA256_PATTERN)


class CandidateSuiteIdentity(RunnerModel):
    kind: TestCaseKind
    suite_id: str = Field(pattern=IDENTIFIER_PATTERN)
    suite_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    test_cases: tuple[CandidateTestCaseIdentity, ...] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def validate_identity(self) -> CandidateSuiteIdentity:
        ids = tuple(item.test_case_id for item in self.test_cases)
        if ids != tuple(sorted(ids)) or len(set(ids)) != len(ids):
            raise ValueError("suite test case identities must be unique and ordered")
        return self


class RuleTestCaseResult(RunnerModel):
    kind: Literal[TestCaseKind.RULE] = TestCaseKind.RULE
    suite_id: str = Field(pattern=IDENTIFIER_PATTERN)
    test_case_id: str = Field(pattern=IDENTIFIER_PATTERN)
    test_case_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    suite_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    status: TestCaseStatus
    rule_id: str = Field(pattern=RULE_ID_PATTERN)
    rule_version: str = Field(pattern=SEMVER_PATTERN)
    actual_result: RuleResult
    expected_result: RuleResult
    mismatch_fields: tuple[RuleResultMismatchField, ...] = Field(max_length=15)

    @model_validator(mode="after")
    def validate_case_result(self) -> RuleTestCaseResult:
        actual = _validated_rule_result(self.actual_result)
        expected = _validated_rule_result(self.expected_result)
        if (actual.rule_id, actual.rule_version) != (self.rule_id, self.rule_version):
            raise ValueError("actual rule result does not match the target rule")
        if (expected.rule_id, expected.rule_version) != (self.rule_id, self.rule_version):
            raise ValueError("expected rule result does not match the target rule")
        if (
            actual.evaluation_id != self.test_case_id
            or expected.evaluation_id != self.test_case_id
            or actual.as_of != expected.as_of
        ):
            raise ValueError("rule results do not match the test case evaluation identity")
        mismatches = rule_result_mismatches(actual, expected)
        if self.mismatch_fields != tuple(sorted(set(self.mismatch_fields), key=lambda x: x.value)):
            raise ValueError("rule mismatch fields must be unique and ordered")
        if self.mismatch_fields != mismatches:
            raise ValueError("rule mismatch fields must match actual and expected results")
        expected_status = TestCaseStatus.PASSED if not mismatches else TestCaseStatus.FAILED
        if self.status is not expected_status:
            raise ValueError("rule case status is inconsistent with mismatch fields")
        return self


class AggregateTestCaseResult(RunnerModel):
    kind: Literal[TestCaseKind.AGGREGATE] = TestCaseKind.AGGREGATE
    suite_id: str = Field(pattern=IDENTIFIER_PATTERN)
    test_case_id: str = Field(pattern=IDENTIFIER_PATTERN)
    test_case_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    suite_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    status: TestCaseStatus
    actual_result: AggregateResult
    expected_result: AggregateResult
    rule_results: tuple[RuleResult, ...] = Field(min_length=1, max_length=MAX_RUNNER_RULES)
    mismatch_fields: tuple[AggregateResultMismatchField, ...] = Field(max_length=11)

    @model_validator(mode="after")
    def validate_case_result(self) -> AggregateTestCaseResult:
        actual = _validated_aggregate_result(self.actual_result)
        expected = _validated_aggregate_result(self.expected_result)
        results = tuple(_validated_rule_result(item) for item in self.rule_results)
        keys = tuple((item.rule_id, item.rule_version) for item in results)
        if keys != tuple(sorted(keys)) or len({item.rule_id for item in results}) != len(results):
            raise ValueError("aggregate rule results must be unique and ordered")
        if tuple(item.rule_id for item in results) != actual.evaluated_rule_ids:
            raise ValueError("aggregate rule results must be complete")
        if (
            actual.evaluation_id != self.test_case_id
            or expected.evaluation_id != self.test_case_id
            or actual.as_of != expected.as_of
        ):
            raise ValueError("aggregate results do not match the test case evaluation identity")
        context = EvaluationContext(evaluation_id=actual.evaluation_id, as_of=actual.as_of)
        if aggregate_results(results, context) != actual:
            raise ValueError("actual aggregate result is inconsistent with rule results")
        mismatches = aggregate_result_mismatches(actual, expected)
        if self.mismatch_fields != tuple(sorted(set(self.mismatch_fields), key=lambda x: x.value)):
            raise ValueError("aggregate mismatch fields must be unique and ordered")
        if self.mismatch_fields != mismatches:
            raise ValueError("aggregate mismatch fields must match actual and expected results")
        expected_status = TestCaseStatus.PASSED if not mismatches else TestCaseStatus.FAILED
        if self.status is not expected_status:
            raise ValueError("aggregate case status is inconsistent with mismatch fields")
        return self


TestCaseResult = Annotated[
    RuleTestCaseResult | AggregateTestCaseResult, Field(discriminator="kind")
]


class RuleCoverage(RunnerModel):
    rule_id: str = Field(pattern=RULE_ID_PATTERN)
    rule_version: str = Field(pattern=SEMVER_PATTERN)
    direct_test_case_ids: tuple[str, ...] = Field(max_length=1_000)
    aggregate_test_case_ids: tuple[str, ...] = Field(max_length=1_000)
    direct_case_count: int = Field(ge=0, le=1_000)
    aggregate_case_count: int = Field(ge=0, le=1_000)
    actual_rule_states: tuple[RuleState, ...] = Field(max_length=5)
    actual_reason_codes: tuple[ReasonCode, ...] = Field(max_length=9)
    passed_case_count: int = Field(ge=0, le=2_000)
    failed_case_count: int = Field(ge=0, le=2_000)

    @model_validator(mode="after")
    def validate_coverage(self) -> RuleCoverage:
        if self.direct_test_case_ids != tuple(sorted(set(self.direct_test_case_ids))):
            raise ValueError("direct test case IDs must be unique and ordered")
        if self.aggregate_test_case_ids != tuple(sorted(set(self.aggregate_test_case_ids))):
            raise ValueError("aggregate test case IDs must be unique and ordered")
        if self.direct_case_count != len(self.direct_test_case_ids):
            raise ValueError("direct case count must match direct test case IDs")
        if self.aggregate_case_count != len(self.aggregate_test_case_ids):
            raise ValueError("aggregate case count must match aggregate test case IDs")
        if self.actual_rule_states != tuple(
            sorted(set(self.actual_rule_states), key=lambda x: x.value)
        ):
            raise ValueError("actual rule states must be unique and ordered")
        if self.actual_reason_codes != tuple(
            sorted(set(self.actual_reason_codes), key=lambda x: x.value)
        ):
            raise ValueError("actual reason codes must be unique and ordered")
        if self.passed_case_count + self.failed_case_count != (
            self.direct_case_count + self.aggregate_case_count
        ):
            raise ValueError("coverage case outcome counts are inconsistent")
        return self


class CoverageSummary(RunnerModel):
    total_rules: int = Field(ge=1, le=MAX_RUNNER_RULES)
    directly_covered_rule_ids: tuple[str, ...] = Field(max_length=MAX_RUNNER_RULES)
    directly_uncovered_rule_ids: tuple[str, ...] = Field(max_length=MAX_RUNNER_RULES)
    execution_covered_rule_ids: tuple[str, ...] = Field(max_length=MAX_RUNNER_RULES)
    execution_uncovered_rule_ids: tuple[str, ...] = Field(max_length=MAX_RUNNER_RULES)
    direct_covered_rule_count: int = Field(ge=0, le=MAX_RUNNER_RULES)
    execution_covered_rule_count: int = Field(ge=0, le=MAX_RUNNER_RULES)
    direct_coverage_basis_points: int = Field(ge=0, le=10_000)
    execution_coverage_basis_points: int = Field(ge=0, le=10_000)
    actual_rule_states: tuple[RuleState, ...] = Field(max_length=5)
    actual_rule_reason_codes: tuple[ReasonCode, ...] = Field(max_length=9)
    actual_aggregate_states: tuple[AggregateState, ...] = Field(max_length=3)
    actual_aggregate_reason_codes: tuple[AggregateReasonCode, ...] = Field(max_length=5)


class TestCoverage(RunnerModel):
    per_rule: tuple[RuleCoverage, ...] = Field(min_length=1, max_length=MAX_RUNNER_RULES)
    summary: CoverageSummary


def build_coverage(
    rules: tuple[CandidateRuleIdentity, ...],
    rule_results: tuple[RuleTestCaseResult, ...],
    aggregate_results_: tuple[AggregateTestCaseResult, ...],
) -> TestCoverage:
    entries: list[RuleCoverage] = []
    for identity in rules:
        direct = tuple(item for item in rule_results if item.rule_id == identity.rule_id)
        aggregate_pairs = tuple(
            (case, result)
            for case in aggregate_results_
            for result in case.rule_results
            if result.rule_id == identity.rule_id
        )
        states = tuple(
            sorted(
                {item.actual_result.state for item in direct}
                | {result.state for _, result in aggregate_pairs},
                key=lambda item: item.value,
            )
        )
        reasons = tuple(
            sorted(
                {item.actual_result.reason_code for item in direct}
                | {result.reason_code for _, result in aggregate_pairs},
                key=lambda item: item.value,
            )
        )
        statuses = tuple(item.status for item in direct) + tuple(
            case.status for case, _ in aggregate_pairs
        )
        entries.append(
            RuleCoverage(
                rule_id=identity.rule_id,
                rule_version=identity.rule_version,
                direct_test_case_ids=tuple(sorted(item.test_case_id for item in direct)),
                aggregate_test_case_ids=tuple(
                    sorted(case.test_case_id for case, _ in aggregate_pairs)
                ),
                direct_case_count=len(direct),
                aggregate_case_count=len(aggregate_pairs),
                actual_rule_states=states,
                actual_reason_codes=reasons,
                passed_case_count=sum(item is TestCaseStatus.PASSED for item in statuses),
                failed_case_count=sum(item is TestCaseStatus.FAILED for item in statuses),
            )
        )
    ordered = tuple(sorted(entries, key=lambda item: (item.rule_id, item.rule_version)))
    direct_ids = tuple(item.rule_id for item in ordered if item.direct_case_count)
    execution_ids = tuple(
        item.rule_id for item in ordered if item.direct_case_count or item.aggregate_case_count
    )
    all_ids = tuple(item.rule_id for item in ordered)
    total = len(ordered)
    return TestCoverage(
        per_rule=ordered,
        summary=CoverageSummary(
            total_rules=total,
            directly_covered_rule_ids=direct_ids,
            directly_uncovered_rule_ids=tuple(item for item in all_ids if item not in direct_ids),
            execution_covered_rule_ids=execution_ids,
            execution_uncovered_rule_ids=tuple(
                item for item in all_ids if item not in execution_ids
            ),
            direct_covered_rule_count=len(direct_ids),
            execution_covered_rule_count=len(execution_ids),
            direct_coverage_basis_points=len(direct_ids) * 10_000 // total,
            execution_coverage_basis_points=len(execution_ids) * 10_000 // total,
            actual_rule_states=tuple(
                sorted(
                    {state for item in ordered for state in item.actual_rule_states},
                    key=lambda x: x.value,
                )
            ),
            actual_rule_reason_codes=tuple(
                sorted(
                    {code for item in ordered for code in item.actual_reason_codes},
                    key=lambda x: x.value,
                )
            ),
            actual_aggregate_states=tuple(
                sorted(
                    {item.actual_result.aggregate_state for item in aggregate_results_},
                    key=lambda x: x.value,
                )
            ),
            actual_aggregate_reason_codes=tuple(
                sorted(
                    {item.actual_result.aggregate_reason_code for item in aggregate_results_},
                    key=lambda x: x.value,
                )
            ),
        ),
    )


class TestRunReport(RunnerModel):
    schema_version: Literal["afos.test-run-report/v0"] = "afos.test-run-report/v0"
    runner_contract_version: Literal["afos.deterministic-test-runner/v0"] = (
        "afos.deterministic-test-runner/v0"
    )
    rule_engine_contract_version: Literal["afos.rule-engine/v0"] = "afos.rule-engine/v0"
    status: TestRunReportStatus
    run_id: str = Field(pattern=IDENTIFIER_PATTERN)
    executed_at: str
    executed_by: str = Field(pattern=IDENTIFIER_PATTERN)
    candidate_id: str = Field(pattern=IDENTIFIER_PATTERN)
    candidate_sha256: str = Field(pattern=SHA256_PATTERN)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN)
    pack_version: str = Field(pattern=SEMVER_PATTERN)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN)
    measure_version: str = Field(min_length=1)
    candidate_rules: tuple[CandidateRuleIdentity, ...] = Field(
        min_length=1, max_length=MAX_RUNNER_RULES
    )
    candidate_suites: tuple[CandidateSuiteIdentity, ...] = Field(min_length=1, max_length=1_000)
    total_case_count: int = Field(ge=1, le=1_000)
    passed_case_count: int = Field(ge=0, le=1_000)
    failed_case_count: int = Field(ge=0, le=1_000)
    rule_case_results: tuple[RuleTestCaseResult, ...] = Field(max_length=1_000)
    aggregate_case_results: tuple[AggregateTestCaseResult, ...] = Field(max_length=1_000)
    coverage: TestCoverage
    test_report_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("measure_version")
    @classmethod
    def validate_measure_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("measure_version cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_report(self) -> TestRunReport:
        from afos_api.rule_packs.runner_hashes import test_report_sha256
        from afos_api.rule_packs.test_models import validate_utc_timestamp

        validate_utc_timestamp(self.executed_at)
        rule_keys = tuple((item.rule_id, item.rule_version) for item in self.candidate_rules)
        if rule_keys != tuple(sorted(rule_keys)) or len(
            {item.rule_id for item in self.candidate_rules}
        ) != len(self.candidate_rules):
            raise ValueError("candidate rule identities must be unique and ordered")
        suite_keys = tuple((item.kind.value, item.suite_id) for item in self.candidate_suites)
        if suite_keys != tuple(sorted(suite_keys)) or len(
            {item.suite_id for item in self.candidate_suites}
        ) != len(self.candidate_suites):
            raise ValueError("candidate suite identities must be unique and ordered")
        all_results: tuple[TestCaseResult, ...] = (
            *self.aggregate_case_results,
            *self.rule_case_results,
        )
        result_keys = tuple(
            (item.kind.value, item.suite_id, item.test_case_id) for item in all_results
        )
        if result_keys != tuple(sorted(result_keys)) or len(
            {item.test_case_id for item in all_results}
        ) != len(all_results):
            raise ValueError("case results must be unique and ordered")
        suite_map = {(item.kind, item.suite_id): item for item in self.candidate_suites}
        for result in all_results:
            suite = suite_map.get((result.kind, result.suite_id))
            case_map = (
                {} if suite is None else {item.test_case_id: item for item in suite.test_cases}
            )
            case = case_map.get(result.test_case_id)
            if (
                suite is None
                or case is None
                or suite.suite_semantic_sha256 != result.suite_semantic_sha256
                or case.semantic_sha256 != result.test_case_semantic_sha256
            ):
                raise ValueError("case result does not match candidate suite identity")
        declared_case_ids = tuple(
            item.test_case_id for suite in self.candidate_suites for item in suite.test_cases
        )
        result_case_ids = tuple(item.test_case_id for item in all_results)
        if len(declared_case_ids) != len(set(declared_case_ids)):
            raise ValueError("candidate test case identities must be globally unique")
        if len(declared_case_ids) != len(result_case_ids):
            raise ValueError("case result count must match declared candidate test cases")
        if set(declared_case_ids) != set(result_case_ids):
            raise ValueError("case results must cover every candidate test case")
        if {(item.rule_id, item.rule_version) for item in self.rule_case_results} - set(rule_keys):
            raise ValueError("rule case result does not match candidate rule identity")
        candidate_rule_map = {item.rule_id: item.rule_version for item in self.candidate_rules}
        for case_result in self.aggregate_case_results:
            result_rule_map = {item.rule_id: item.rule_version for item in case_result.rule_results}
            if result_rule_map != candidate_rule_map:
                raise ValueError("aggregate rule results do not match candidate rule identities")
        expected_count = len(all_results)
        passed = sum(item.status is TestCaseStatus.PASSED for item in all_results)
        failed = sum(item.status is TestCaseStatus.FAILED for item in all_results)
        if (self.total_case_count, self.passed_case_count, self.failed_case_count) != (
            expected_count,
            passed,
            failed,
        ):
            raise ValueError("test report counters are inconsistent")
        expected_status = TestRunReportStatus.PASSED if failed == 0 else TestRunReportStatus.FAILED
        if self.status is not expected_status:
            raise ValueError("test report status is inconsistent with case results")
        expected_coverage = build_coverage(
            self.candidate_rules, self.rule_case_results, self.aggregate_case_results
        )
        if self.coverage != expected_coverage:
            raise ValueError("test coverage is inconsistent with case results")
        if not hmac.compare_digest(test_report_sha256(self), self.test_report_sha256):
            raise ValueError("test report hash mismatch")
        return self


class TestRunOutcome(RunnerModel):
    schema_version: Literal["afos.test-run-outcome/v0"] = "afos.test-run-outcome/v0"
    status: TestRunOutcomeStatus
    test_report: TestRunReport | None
    blocking_findings: tuple[TestRunFinding, ...] = Field(max_length=MAX_FINDINGS)

    @model_validator(mode="after")
    def validate_outcome(self) -> TestRunOutcome:
        if self.blocking_findings != tuple(
            sorted(set(self.blocking_findings), key=finding_sort_key)
        ):
            raise ValueError("blocking findings must be unique and ordered")
        if self.status is TestRunOutcomeStatus.COMPLETED:
            if self.test_report is None or self.blocking_findings:
                raise ValueError("completed outcome requires a report and no findings")
        elif self.test_report is not None or not self.blocking_findings:
            raise ValueError("blocked outcome requires findings and no report")
        return self
