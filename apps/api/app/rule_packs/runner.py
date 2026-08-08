from __future__ import annotations

import json
import re

from pydantic import ValidationError

from afos_api.rule_packs.candidate_models import (
    CandidateBoundaryStatus,
    CandidateSuiteKind,
    PublicationCandidate,
)
from afos_api.rule_packs.runner_hashes import test_report_record_sha256
from afos_api.rule_packs.runner_models import (
    BLOCKING_MESSAGES,
    MAX_RUNNER_RULES,
    AggregateTestCaseResult,
    CandidateRuleIdentity,
    CandidateSuiteIdentity,
    CandidateTestCaseIdentity,
    RuleTestCaseResult,
    TestCaseKind,
    TestCaseStatus,
    TestRunBlockingReasonCode,
    TestRunFinding,
    TestRunOutcome,
    TestRunOutcomeStatus,
    TestRunReport,
    TestRunReportStatus,
    aggregate_result_mismatches,
    build_coverage,
    finding_sort_key,
    rule_result_mismatches,
)
from afos_api.rule_packs.test_models import (
    EditorialAggregateTestSuiteV0,
    EditorialRuleTestSuiteV0,
    validate_utc_timestamp,
)
from afos_api.rules.engine import aggregate_results, evaluate_rule
from afos_api.rules.models import (
    BindingLevel,
    LifecycleStatus,
    PredicateApplicability,
    Rule,
)

IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")


def run_candidate_tests(
    candidate: PublicationCandidate,
    *,
    run_id: str,
    executed_at: str,
    executed_by: str,
) -> TestRunOutcome:
    """Execute a candidate test snapshot without side effects or implicit metadata."""
    if not _metadata_valid(run_id, executed_at, executed_by):
        return _blocked(TestRunBlockingReasonCode.RUN_METADATA_INVALID)

    try:
        supplied_status = candidate.status
    except Exception:  # noqa: BLE001 - candidate input is an untrusted public boundary
        return _blocked(TestRunBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT)
    try:
        ready = supplied_status in (
            CandidateBoundaryStatus.READY_FOR_TEST,
            CandidateBoundaryStatus.READY_FOR_TEST.value,
        )
    except Exception:  # noqa: BLE001 - hostile equality must not escape the boundary
        return _blocked(TestRunBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT)
    if not ready:
        return _blocked(TestRunBlockingReasonCode.CANDIDATE_NOT_READY)
    try:
        validated = PublicationCandidate.model_validate_json(candidate.model_dump_json())
    except Exception:  # noqa: BLE001 - serialization of untrusted input is sanitized
        return _blocked(TestRunBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT)

    if len(validated.rules) > MAX_RUNNER_RULES:
        return _blocked(TestRunBlockingReasonCode.CANDIDATE_RULE_LIMIT_EXCEEDED)

    for snapshot in validated.rules:
        applicability = snapshot.rule.applicability
        if (
            isinstance(applicability, PredicateApplicability)
            and applicability.fact_path == snapshot.rule.fact_path
        ):
            return _blocked(
                TestRunBlockingReasonCode.SAME_PATH_APPLICABILITY_UNSUPPORTED,
                snapshot.rule.id,
            )

    temporary_rules: dict[tuple[str, str], Rule] = {}
    try:
        for snapshot in sorted(
            validated.rules, key=lambda item: (item.rule.id, item.rule.rule_version)
        ):
            temporary = _temporary_executable_rule(snapshot.rule)
            temporary_rules[(temporary.id, temporary.rule_version)] = temporary
    except (AttributeError, TypeError, ValueError, ValidationError):
        return _blocked(TestRunBlockingReasonCode.TEMPORARY_RULE_CONVERSION_FAILED)

    rule_case_results: list[RuleTestCaseResult] = []
    aggregate_case_results: list[AggregateTestCaseResult] = []
    try:
        for snapshot in sorted(
            validated.test_suites,
            key=lambda item: (item.kind.value, item.suite.suite_id, item.source_file),
        ):
            case_hashes = {item.test_case_id: item.semantic_sha256 for item in snapshot.test_cases}
            if isinstance(snapshot.suite, EditorialRuleTestSuiteV0):
                _run_rule_suite(
                    snapshot.suite,
                    snapshot.semantic_sha256,
                    case_hashes,
                    temporary_rules,
                    rule_case_results,
                )
            elif isinstance(snapshot.suite, EditorialAggregateTestSuiteV0):
                _run_aggregate_suite(
                    snapshot.suite,
                    snapshot.semantic_sha256,
                    case_hashes,
                    temporary_rules,
                    aggregate_case_results,
                )
            else:
                raise TypeError("unsupported validated suite")
    except Exception:  # noqa: BLE001 - the public boundary sanitizes every execution failure
        return _blocked(TestRunBlockingReasonCode.TEST_EXECUTION_ERROR)

    try:
        return _completed(
            validated,
            rule_case_results,
            aggregate_case_results,
            run_id=run_id,
            executed_at=executed_at,
            executed_by=executed_by,
        )
    except Exception:  # noqa: BLE001 - report failures are a sanitized boundary outcome
        return _blocked(TestRunBlockingReasonCode.TEST_REPORT_BUILD_FAILED)


def _completed(
    candidate: PublicationCandidate,
    rule_results: list[RuleTestCaseResult],
    aggregate_results_: list[AggregateTestCaseResult],
    *,
    run_id: str,
    executed_at: str,
    executed_by: str,
) -> TestRunOutcome:
    ordered_rule_results = tuple(
        sorted(rule_results, key=lambda item: (item.suite_id, item.test_case_id))
    )
    ordered_aggregate_results = tuple(
        sorted(aggregate_results_, key=lambda item: (item.suite_id, item.test_case_id))
    )
    identities = tuple(
        CandidateRuleIdentity(rule_id=item.rule.id, rule_version=item.rule.rule_version)
        for item in candidate.rules
    )
    suite_identities = tuple(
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
    coverage = build_coverage(identities, ordered_rule_results, ordered_aggregate_results)
    all_results = (*ordered_rule_results, *ordered_aggregate_results)
    failed_count = sum(item.status is TestCaseStatus.FAILED for item in all_results)
    report_values = {
        "schema_version": "afos.test-run-report/v0",
        "runner_contract_version": "afos.deterministic-test-runner/v0",
        "rule_engine_contract_version": "afos.rule-engine/v0",
        "status": (TestRunReportStatus.PASSED if failed_count == 0 else TestRunReportStatus.FAILED),
        "run_id": run_id,
        "executed_at": executed_at,
        "executed_by": executed_by,
        "candidate_id": candidate.candidate_id,
        "candidate_sha256": candidate.candidate_sha256,
        "pack_id": candidate.pack_id,
        "pack_version": candidate.pack_version,
        "measure_id": candidate.measure_id,
        "measure_version": candidate.measure_version,
        "candidate_rules": identities,
        "candidate_suites": suite_identities,
        "total_case_count": len(all_results),
        "passed_case_count": len(all_results) - failed_count,
        "failed_case_count": failed_count,
        "rule_case_results": ordered_rule_results,
        "aggregate_case_results": ordered_aggregate_results,
        "coverage": coverage,
    }
    digest = test_report_record_sha256(**report_values)
    report = TestRunReport(**report_values, test_report_sha256=digest)
    report = TestRunReport.model_validate_json(report.model_dump_json())
    return TestRunOutcome(
        status=TestRunOutcomeStatus.COMPLETED,
        test_report=report,
        blocking_findings=(),
    )


def _metadata_valid(run_id: object, executed_at: object, executed_by: object) -> bool:
    if not isinstance(run_id, str) or IDENTIFIER_RE.fullmatch(run_id) is None:
        return False
    if not isinstance(executed_by, str) or IDENTIFIER_RE.fullmatch(executed_by) is None:
        return False
    try:
        validate_utc_timestamp(executed_at)
    except (TypeError, ValueError):
        return False
    return True


def _temporary_executable_rule(source: Rule) -> Rule:
    original = source.model_dump(mode="json")
    payload = dict(original)
    payload["lifecycle_status"] = LifecycleStatus.APPROVED.value
    payload["binding_level"] = BindingLevel.VALIDATED.value
    temporary = Rule.model_validate_json(json.dumps(payload, ensure_ascii=False))
    restored = temporary.model_dump(mode="json")
    restored["lifecycle_status"] = original["lifecycle_status"]
    restored["binding_level"] = original["binding_level"]
    if (
        restored != original
        or temporary.id != source.id
        or temporary.rule_version != source.rule_version
        or not temporary.is_executable
        or source.lifecycle_status is not LifecycleStatus.DRAFT
        or source.binding_level is not BindingLevel.UNVALIDATED
    ):
        raise ValueError("temporary rule conversion invariant failed")
    return temporary


def _run_rule_suite(
    suite: EditorialRuleTestSuiteV0,
    suite_hash: str,
    case_hashes: dict[str, str],
    rules: dict[tuple[str, str], Rule],
    output: list[RuleTestCaseResult],
) -> None:
    for case in sorted(suite.cases, key=lambda item: item.test_case_id):
        context = case.evaluation_context.to_engine()
        facts = case.facts.to_engine()
        expected = case.expected_result.to_engine()
        actual = evaluate_rule(rules[(case.rule_id, case.rule_version)], facts, context)
        mismatches = rule_result_mismatches(actual, expected)
        output.append(
            RuleTestCaseResult(
                suite_id=suite.suite_id,
                test_case_id=case.test_case_id,
                test_case_semantic_sha256=case_hashes[case.test_case_id],
                suite_semantic_sha256=suite_hash,
                status=(TestCaseStatus.PASSED if not mismatches else TestCaseStatus.FAILED),
                rule_id=case.rule_id,
                rule_version=case.rule_version,
                actual_result=actual,
                expected_result=expected,
                mismatch_fields=mismatches,
            )
        )


def _run_aggregate_suite(
    suite: EditorialAggregateTestSuiteV0,
    suite_hash: str,
    case_hashes: dict[str, str],
    rules: dict[tuple[str, str], Rule],
    output: list[AggregateTestCaseResult],
) -> None:
    ordered_rules = tuple(item for _, item in sorted(rules.items()))
    for case in sorted(suite.cases, key=lambda item: item.test_case_id):
        context = case.evaluation_context.to_engine()
        facts = case.facts.to_engine()
        results = tuple(evaluate_rule(rule, facts, context) for rule in ordered_rules)
        actual = aggregate_results(results, context)
        expected = case.expected_result.to_engine()
        mismatches = aggregate_result_mismatches(actual, expected)
        output.append(
            AggregateTestCaseResult(
                suite_id=suite.suite_id,
                test_case_id=case.test_case_id,
                test_case_semantic_sha256=case_hashes[case.test_case_id],
                suite_semantic_sha256=suite_hash,
                status=(TestCaseStatus.PASSED if not mismatches else TestCaseStatus.FAILED),
                actual_result=actual,
                expected_result=expected,
                rule_results=results,
                mismatch_fields=mismatches,
            )
        )


def _blocked(code: TestRunBlockingReasonCode, subject_id: str | None = None) -> TestRunOutcome:
    safe_subject = (
        subject_id
        if isinstance(subject_id, str) and IDENTIFIER_RE.fullmatch(subject_id) is not None
        else None
    )
    findings = (
        TestRunFinding(
            reason_code=code,
            message=BLOCKING_MESSAGES[code],
            subject_id=safe_subject,
        ),
    )
    return TestRunOutcome(
        status=TestRunOutcomeStatus.BLOCKED,
        test_report=None,
        blocking_findings=tuple(sorted(set(findings), key=finding_sort_key)),
    )
