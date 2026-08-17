from __future__ import annotations

import hmac
import re
from enum import StrEnum
from typing import ClassVar, NoReturn

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from app.models.candidate import (
    CandidateArtifactKind,
    CandidateBoundaryStatus,
    CandidatePreparationOutcome,
    CandidateSuiteKind,
    PublicationCandidate,
)
from app.models.runner import (
    AggregateTestCaseResult,
    CandidateRuleIdentity,
    CandidateSuiteIdentity,
    CandidateTestCaseIdentity,
    RuleTestCaseResult,
    TestCaseKind,
    TestRunOutcome,
    TestRunOutcomeStatus,
    TestRunReport,
    TestRunReportStatus,
)
from app.models.test import validate_utc_timestamp
from app.rule_packs.candidate_hashes import domain_sha256
from app.rule_packs.iperammortamento_candidate_snapshot import (
    validate_iperammortamento_candidate_snapshot_outcome,
)
from app.rule_packs.runner import run_candidate_tests
from app.rule_packs.runner_hashes import test_report_sha256

IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
EXPECTED_RULE_COUNT = 17
EXPECTED_SUITE_COUNT = 18
EXPECTED_RULE_CASE_COUNT = 102
EXPECTED_AGGREGATE_CASE_COUNT = 26
EXPECTED_CASE_COUNT = 128
EXPECTED_COVERAGE_BASIS_POINTS = 10_000
EXPECTED_PACK_ID = "IT.NAT.IPERAMM2026"
EXPECTED_PACK_VERSION = "0.3.0"
EXPECTED_MEASURE_ID = "IT.NAT.IPERAMM2026"
EXPECTED_MEASURE_VERSION = "LEGAL_BASELINE_2026-07-20"
EXPECTED_CANDIDATE_ID = "IT.NAT.IPERAMM2026.CANDIDATE.001"
EXPECTED_CANDIDATE_SHA256 = (
    "f7b0cc2b05db6ebff3609e723d2ab0d6ceccdc423db139125c5ea6caf46c3232"
)
EXPECTED_ARTIFACT_SET_SHA256 = (
    "1ad5625d3e1a7991ebfa11b14aee6dd2ea00a4718289d1cf9969f26d7d2ff75d"
)
EXECUTION_VECTOR_SCHEMA_VERSION = "afos.iperammortamento-execution-vector/v0"
EXECUTION_VECTOR_ARTIFACT_TYPE = "iperammortamento-governed-execution-vector"
EXPECTED_EXECUTION_VECTOR_SHA256 = (
    "5f0eb10058335a7d9f515a09fde2c2f62a8175743d0237a45fc41dd7a502e904"
)


class IperammortamentoRunnerReasonCode(StrEnum):
    INPUT_OUTCOME_INCOHERENT = "INPUT_OUTCOME_INCOHERENT"
    EXPECTED_CANDIDATE_ID_INVALID = "EXPECTED_CANDIDATE_ID_INVALID"
    EXPECTED_CANDIDATE_SHA256_INVALID = "EXPECTED_CANDIDATE_SHA256_INVALID"
    CANDIDATE_ID_MISMATCH = "CANDIDATE_ID_MISMATCH"
    CANDIDATE_SHA256_MISMATCH = "CANDIDATE_SHA256_MISMATCH"
    RUN_METADATA_INVALID = "RUN_METADATA_INVALID"
    RUNNER_EXECUTION_FAILED = "RUNNER_EXECUTION_FAILED"
    RUN_OUTCOME_INCOHERENT = "RUN_OUTCOME_INCOHERENT"
    RUN_BLOCKED = "RUN_BLOCKED"
    REPORT_NOT_PASSED = "REPORT_NOT_PASSED"
    REPORT_GOLDEN_MISMATCH = "REPORT_GOLDEN_MISMATCH"
    RUN_METADATA_BINDING_MISMATCH = "RUN_METADATA_BINDING_MISMATCH"
    CANDIDATE_REPORT_BINDING_MISMATCH = "CANDIDATE_REPORT_BINDING_MISMATCH"
    EXPECTED_RESULT_BINDING_MISMATCH = "EXPECTED_RESULT_BINDING_MISMATCH"
    EXECUTION_VECTOR_MISMATCH = "EXECUTION_VECTOR_MISMATCH"
    CANDIDATE_GOLDEN_MISMATCH = "CANDIDATE_GOLDEN_MISMATCH"
    ARTIFACT_SET_MISMATCH = "ARTIFACT_SET_MISMATCH"
    TEST_REPORT_SHA256_MISMATCH = "TEST_REPORT_SHA256_MISMATCH"


RUNNER_MESSAGES = {
    IperammortamentoRunnerReasonCode.INPUT_OUTCOME_INCOHERENT: (
        "candidate preparation outcome is incoherent"
    ),
    IperammortamentoRunnerReasonCode.EXPECTED_CANDIDATE_ID_INVALID: (
        "expected candidate identifier is invalid"
    ),
    IperammortamentoRunnerReasonCode.EXPECTED_CANDIDATE_SHA256_INVALID: (
        "expected candidate digest is invalid"
    ),
    IperammortamentoRunnerReasonCode.CANDIDATE_ID_MISMATCH: (
        "candidate identifier does not match the expected anchor"
    ),
    IperammortamentoRunnerReasonCode.CANDIDATE_SHA256_MISMATCH: (
        "candidate digest does not match the expected anchor"
    ),
    IperammortamentoRunnerReasonCode.RUN_METADATA_INVALID: "run metadata is invalid",
    IperammortamentoRunnerReasonCode.RUNNER_EXECUTION_FAILED: (
        "deterministic runner execution failed"
    ),
    IperammortamentoRunnerReasonCode.RUN_OUTCOME_INCOHERENT: (
        "deterministic runner outcome is incoherent"
    ),
    IperammortamentoRunnerReasonCode.RUN_BLOCKED: "deterministic runner is blocked",
    IperammortamentoRunnerReasonCode.REPORT_NOT_PASSED: "test report is not passed",
    IperammortamentoRunnerReasonCode.REPORT_GOLDEN_MISMATCH: (
        "test report does not match governed metrics"
    ),
    IperammortamentoRunnerReasonCode.RUN_METADATA_BINDING_MISMATCH: (
        "test report does not match requested run metadata"
    ),
    IperammortamentoRunnerReasonCode.CANDIDATE_REPORT_BINDING_MISMATCH: (
        "candidate and test report binding is inconsistent"
    ),
    IperammortamentoRunnerReasonCode.EXPECTED_RESULT_BINDING_MISMATCH: (
        "candidate and test report expected results are inconsistent"
    ),
    IperammortamentoRunnerReasonCode.EXECUTION_VECTOR_MISMATCH: (
        "test report execution vector does not match the governed baseline"
    ),
    IperammortamentoRunnerReasonCode.CANDIDATE_GOLDEN_MISMATCH: (
        "candidate does not match the governed baseline"
    ),
    IperammortamentoRunnerReasonCode.ARTIFACT_SET_MISMATCH: (
        "candidate artifact set does not match the governed baseline"
    ),
    IperammortamentoRunnerReasonCode.TEST_REPORT_SHA256_MISMATCH: (
        "test report digest is incoherent"
    ),
}


class IperammortamentoRunnerError(ValueError):
    def __init__(self, code: IperammortamentoRunnerReasonCode) -> None:
        self.code = code
        self.safe_message = RUNNER_MESSAGES[code]
        super().__init__(self.safe_message)


class IperammortamentoRunnerEnvelope(BaseModel):
    __test__: ClassVar[bool] = False
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )

    candidate: PublicationCandidate
    test_report: TestRunReport

    @model_validator(mode="after")
    def validate_binding(self) -> IperammortamentoRunnerEnvelope:
        if not _candidate_report_identity_bound(self.candidate, self.test_report):
            raise ValueError("candidate and test report binding is inconsistent")
        if not _candidate_report_expected_results_bound(self.candidate, self.test_report):
            raise ValueError("candidate and test report expected results are inconsistent")
        return self


def run_iperammortamento_candidate_snapshot(
    candidate_outcome: CandidatePreparationOutcome,
    *,
    expected_candidate_id: str,
    expected_candidate_sha256: str,
    run_id: str,
    executed_at: str,
    executed_by: str,
) -> IperammortamentoRunnerEnvelope:
    """Run one externally anchored PR42 candidate without filesystem access."""
    _validate_explicit_inputs(
        expected_candidate_id=expected_candidate_id,
        expected_candidate_sha256=expected_candidate_sha256,
        run_id=run_id,
        executed_at=executed_at,
        executed_by=executed_by,
    )
    try:
        outcome = validate_iperammortamento_candidate_snapshot_outcome(candidate_outcome)
    except Exception:
        _raise(IperammortamentoRunnerReasonCode.INPUT_OUTCOME_INCOHERENT)
    candidate = outcome.candidate
    if candidate is None:
        _raise(IperammortamentoRunnerReasonCode.INPUT_OUTCOME_INCOHERENT)
    if candidate.candidate_id != expected_candidate_id:
        _raise(IperammortamentoRunnerReasonCode.CANDIDATE_ID_MISMATCH)
    if not hmac.compare_digest(candidate.candidate_sha256, expected_candidate_sha256):
        _raise(IperammortamentoRunnerReasonCode.CANDIDATE_SHA256_MISMATCH)

    try:
        supplied: object = run_candidate_tests(
            candidate,
            run_id=run_id,
            executed_at=executed_at,
            executed_by=executed_by,
        )
    except Exception:
        _raise(IperammortamentoRunnerReasonCode.RUNNER_EXECUTION_FAILED)
    run_outcome = _revalidate_run_outcome(supplied)
    if run_outcome.status is not TestRunOutcomeStatus.COMPLETED:
        _raise(IperammortamentoRunnerReasonCode.RUN_BLOCKED)
    report = run_outcome.test_report
    if report is None:
        _raise(IperammortamentoRunnerReasonCode.RUN_OUTCOME_INCOHERENT)
    if report.status is not TestRunReportStatus.PASSED:
        _raise(IperammortamentoRunnerReasonCode.REPORT_NOT_PASSED)
    if not _golden_report_metrics(report):
        _raise(IperammortamentoRunnerReasonCode.REPORT_GOLDEN_MISMATCH)
    if not _candidate_report_identity_bound(candidate, report):
        _raise(IperammortamentoRunnerReasonCode.CANDIDATE_REPORT_BINDING_MISMATCH)
    if (report.run_id, report.executed_at, report.executed_by) != (
        run_id,
        executed_at,
        executed_by,
    ):
        _raise(IperammortamentoRunnerReasonCode.RUN_METADATA_BINDING_MISMATCH)
    if not _candidate_report_expected_results_bound(candidate, report):
        _raise(IperammortamentoRunnerReasonCode.EXPECTED_RESULT_BINDING_MISMATCH)
    if not hmac.compare_digest(
        execution_vector_sha256(report), EXPECTED_EXECUTION_VECTOR_SHA256
    ):
        _raise(IperammortamentoRunnerReasonCode.EXECUTION_VECTOR_MISMATCH)
    if not hmac.compare_digest(test_report_sha256(report), report.test_report_sha256):
        _raise(IperammortamentoRunnerReasonCode.RUN_OUTCOME_INCOHERENT)
    try:
        envelope = IperammortamentoRunnerEnvelope(candidate=candidate, test_report=report)
        return validate_iperammortamento_runner_envelope(
            envelope,
            expected_run_id=run_id,
            expected_executed_at=executed_at,
            expected_executed_by=executed_by,
        )
    except (TypeError, ValueError, ValidationError):
        _raise(IperammortamentoRunnerReasonCode.CANDIDATE_REPORT_BINDING_MISMATCH)


def validate_iperammortamento_runner_envelope(
    value: object,
    *,
    expected_run_id: object,
    expected_executed_at: object,
    expected_executed_by: object,
) -> IperammortamentoRunnerEnvelope:
    """Strictly revalidate a governed PR43 envelope without executing anything."""
    if (
        type(expected_run_id) is not str
        or IDENTIFIER_RE.fullmatch(expected_run_id) is None
        or type(expected_executed_by) is not str
        or IDENTIFIER_RE.fullmatch(expected_executed_by) is None
    ):
        _raise(IperammortamentoRunnerReasonCode.RUN_METADATA_INVALID)
    try:
        canonical_executed_at = validate_utc_timestamp(expected_executed_at)
    except (TypeError, ValueError):
        _raise(IperammortamentoRunnerReasonCode.RUN_METADATA_INVALID)
    if type(value) is not IperammortamentoRunnerEnvelope:
        _raise(IperammortamentoRunnerReasonCode.RUN_OUTCOME_INCOHERENT)
    try:
        envelope = IperammortamentoRunnerEnvelope.model_validate_json(
            value.model_dump_json(warnings="error")
        )
    except Exception:
        _raise(IperammortamentoRunnerReasonCode.RUN_OUTCOME_INCOHERENT)
    # Schema/serialization stability only. Authoritative digest checks below use
    # hmac.compare_digest and do not rely on this structural model equality.
    if envelope != value:
        _raise(IperammortamentoRunnerReasonCode.RUN_OUTCOME_INCOHERENT)

    candidate = envelope.candidate
    report = envelope.test_report
    rule_cases = sum(
        len(item.test_cases)
        for item in candidate.test_suites
        if item.kind is CandidateSuiteKind.RULE
    )
    aggregate_cases = sum(
        len(item.test_cases)
        for item in candidate.test_suites
        if item.kind is CandidateSuiteKind.AGGREGATE
    )
    artifact_counts = {
        kind: sum(item.artifact_kind is kind for item in candidate.artifacts)
        for kind in CandidateArtifactKind
    }
    if (
        candidate.status is not CandidateBoundaryStatus.READY_FOR_TEST
        or (
            candidate.pack_id,
            candidate.pack_version,
            candidate.measure_id,
            candidate.measure_version,
            candidate.candidate_id,
        )
        != (
            EXPECTED_PACK_ID,
            EXPECTED_PACK_VERSION,
            EXPECTED_MEASURE_ID,
            EXPECTED_MEASURE_VERSION,
            EXPECTED_CANDIDATE_ID,
        )
        or (
            len(candidate.artifacts),
            len(candidate.rules),
            len(candidate.test_suites),
            rule_cases,
            aggregate_cases,
        )
        != (36, 17, 18, 102, 26)
        or artifact_counts
        != {
            CandidateArtifactKind.MANIFEST: 1,
            CandidateArtifactKind.RULE: 17,
            CandidateArtifactKind.RULE_TEST_SUITE: 17,
            CandidateArtifactKind.AGGREGATE_TEST_SUITE: 1,
        }
    ):
        _raise(IperammortamentoRunnerReasonCode.CANDIDATE_GOLDEN_MISMATCH)
    if not hmac.compare_digest(
        candidate.artifact_set_sha256, EXPECTED_ARTIFACT_SET_SHA256
    ):
        _raise(IperammortamentoRunnerReasonCode.ARTIFACT_SET_MISMATCH)
    if not hmac.compare_digest(candidate.candidate_sha256, EXPECTED_CANDIDATE_SHA256):
        _raise(IperammortamentoRunnerReasonCode.CANDIDATE_GOLDEN_MISMATCH)
    if report.status is not TestRunReportStatus.PASSED:
        _raise(IperammortamentoRunnerReasonCode.REPORT_NOT_PASSED)
    if not _golden_report_metrics(report):
        _raise(IperammortamentoRunnerReasonCode.REPORT_GOLDEN_MISMATCH)
    if not _candidate_report_identity_bound(candidate, report):
        _raise(IperammortamentoRunnerReasonCode.CANDIDATE_REPORT_BINDING_MISMATCH)
    if (report.run_id, report.executed_at, report.executed_by) != (
        expected_run_id,
        canonical_executed_at,
        expected_executed_by,
    ):
        _raise(IperammortamentoRunnerReasonCode.RUN_METADATA_BINDING_MISMATCH)
    if not _candidate_report_expected_results_bound(candidate, report):
        _raise(IperammortamentoRunnerReasonCode.EXPECTED_RESULT_BINDING_MISMATCH)
    if not hmac.compare_digest(
        execution_vector_sha256(report), EXPECTED_EXECUTION_VECTOR_SHA256
    ):
        _raise(IperammortamentoRunnerReasonCode.EXECUTION_VECTOR_MISMATCH)
    if not hmac.compare_digest(test_report_sha256(report), report.test_report_sha256):
        _raise(IperammortamentoRunnerReasonCode.TEST_REPORT_SHA256_MISMATCH)
    return envelope


def _validate_explicit_inputs(
    *,
    expected_candidate_id: object,
    expected_candidate_sha256: object,
    run_id: object,
    executed_at: object,
    executed_by: object,
) -> None:
    if (
        type(expected_candidate_id) is not str
        or IDENTIFIER_RE.fullmatch(expected_candidate_id) is None
    ):
        _raise(IperammortamentoRunnerReasonCode.EXPECTED_CANDIDATE_ID_INVALID)
    if (
        type(expected_candidate_sha256) is not str
        or SHA256_RE.fullmatch(expected_candidate_sha256) is None
    ):
        _raise(IperammortamentoRunnerReasonCode.EXPECTED_CANDIDATE_SHA256_INVALID)
    if (
        type(run_id) is not str
        or IDENTIFIER_RE.fullmatch(run_id) is None
        or type(executed_by) is not str
        or IDENTIFIER_RE.fullmatch(executed_by) is None
    ):
        _raise(IperammortamentoRunnerReasonCode.RUN_METADATA_INVALID)
    try:
        validate_utc_timestamp(executed_at)
    except (TypeError, ValueError):
        _raise(IperammortamentoRunnerReasonCode.RUN_METADATA_INVALID)


def _revalidate_run_outcome(value: object) -> TestRunOutcome:
    if type(value) is not TestRunOutcome:
        _raise(IperammortamentoRunnerReasonCode.RUN_OUTCOME_INCOHERENT)
    try:
        rebuilt = TestRunOutcome.model_validate_json(value.model_dump_json(warnings="error"))
    except Exception:
        _raise(IperammortamentoRunnerReasonCode.RUN_OUTCOME_INCOHERENT)
    if rebuilt != value:
        _raise(IperammortamentoRunnerReasonCode.RUN_OUTCOME_INCOHERENT)
    return rebuilt


def _golden_report_metrics(report: TestRunReport) -> bool:
    summary = report.coverage.summary
    return (
        len(report.candidate_rules) == EXPECTED_RULE_COUNT
        and len(report.candidate_suites) == EXPECTED_SUITE_COUNT
        and len(report.rule_case_results) == EXPECTED_RULE_CASE_COUNT
        and len(report.aggregate_case_results) == EXPECTED_AGGREGATE_CASE_COUNT
        and report.total_case_count == EXPECTED_CASE_COUNT
        and report.passed_case_count == EXPECTED_CASE_COUNT
        and report.failed_case_count == 0
        and summary.total_rules == EXPECTED_RULE_COUNT
        and summary.direct_coverage_basis_points == EXPECTED_COVERAGE_BASIS_POINTS
        and summary.execution_coverage_basis_points == EXPECTED_COVERAGE_BASIS_POINTS
    )


def _candidate_catalog(
    candidate: PublicationCandidate,
) -> tuple[tuple[CandidateRuleIdentity, ...], tuple[CandidateSuiteIdentity, ...]]:
    rules = tuple(
        CandidateRuleIdentity(rule_id=item.rule.id, rule_version=item.rule.rule_version)
        for item in candidate.rules
    )
    suites = tuple(
        CandidateSuiteIdentity(
            kind=(
                TestCaseKind.RULE
                if item.kind is CandidateSuiteKind.RULE
                else TestCaseKind.AGGREGATE
            ),
            suite_id=item.suite.suite_id,
            suite_semantic_sha256=item.semantic_sha256,
            test_cases=tuple(
                CandidateTestCaseIdentity(
                    test_case_id=case.test_case_id,
                    semantic_sha256=case.semantic_sha256,
                )
                for case in item.test_cases
            ),
        )
        for item in candidate.test_suites
    )
    return rules, suites


def _candidate_report_identity_bound(
    candidate: PublicationCandidate, report: TestRunReport
) -> bool:
    identity_bound = (
        candidate.candidate_id,
        candidate.pack_id,
        candidate.pack_version,
        candidate.measure_id,
        candidate.measure_version,
    ) == (
        report.candidate_id,
        report.pack_id,
        report.pack_version,
        report.measure_id,
        report.measure_version,
    )
    digest_bound = hmac.compare_digest(
        report.candidate_sha256,
        candidate.candidate_sha256,
    )
    rules, suites = _candidate_catalog(candidate)
    return (
        identity_bound
        and digest_bound
        and report.candidate_rules == rules
        and report.candidate_suites == suites
    )


def _candidate_report_expected_results_bound(
    candidate: PublicationCandidate, report: TestRunReport
) -> bool:
    candidate_expected: dict[tuple[TestCaseKind, str, str], object] = {}
    try:
        for snapshot in candidate.test_suites:
            kind = (
                TestCaseKind.RULE
                if snapshot.kind is CandidateSuiteKind.RULE
                else TestCaseKind.AGGREGATE
            )
            for case in snapshot.suite.cases:
                key = (kind, snapshot.suite.suite_id, case.test_case_id)
                if key in candidate_expected:
                    return False
                candidate_expected[key] = case.expected_result.to_engine()
    except (AttributeError, TypeError, ValueError, ValidationError):
        return False

    report_expected: dict[tuple[TestCaseKind, str, str], object] = {}
    for result in (*report.aggregate_case_results, *report.rule_case_results):
        key = (result.kind, result.suite_id, result.test_case_id)
        if key in report_expected:
            return False
        report_expected[key] = result.expected_result
    return report_expected == candidate_expected


def execution_vector_record_projection(
    *,
    rule_case_results: tuple[RuleTestCaseResult, ...],
    aggregate_case_results: tuple[AggregateTestCaseResult, ...],
) -> dict[str, object]:
    """Project every serialized result field and no report/run metadata."""
    return {
        "rule_case_results": tuple(
            item.model_dump(mode="python")
            for item in sorted(
                rule_case_results,
                key=lambda value: (value.kind.value, value.suite_id, value.test_case_id),
            )
        ),
        "aggregate_case_results": tuple(
            item.model_dump(mode="python")
            for item in sorted(
                aggregate_case_results,
                key=lambda value: (value.kind.value, value.suite_id, value.test_case_id),
            )
        ),
    }


def execution_vector_record_sha256(
    *,
    rule_case_results: tuple[RuleTestCaseResult, ...],
    aggregate_case_results: tuple[AggregateTestCaseResult, ...],
) -> str:
    return domain_sha256(
        artifact_type=EXECUTION_VECTOR_ARTIFACT_TYPE,
        schema_version=EXECUTION_VECTOR_SCHEMA_VERSION,
        payload=execution_vector_record_projection(
            rule_case_results=rule_case_results,
            aggregate_case_results=aggregate_case_results,
        ),
    )


def execution_vector_sha256(report: TestRunReport) -> str:
    return execution_vector_record_sha256(
        rule_case_results=report.rule_case_results,
        aggregate_case_results=report.aggregate_case_results,
    )


def _raise(code: IperammortamentoRunnerReasonCode) -> NoReturn:
    raise IperammortamentoRunnerError(code) from None
