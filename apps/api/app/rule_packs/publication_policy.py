from __future__ import annotations

import re

from afos_api.rule_packs.candidate_models import CandidateSuiteKind, PublicationCandidate
from afos_api.rule_packs.publication_policy_hashes import (
    publication_policy_evaluation_record_sha256,
)
from afos_api.rule_packs.publication_policy_models import (
    BLOCKING_MESSAGES,
    CANDIDATE_CONTRACT_VERSION,
    EVALUATOR_CONTRACT_VERSION,
    RULE_ENGINE_CONTRACT_VERSION,
    RUNNER_CONTRACT_VERSION,
    PublicationPolicyBlockingFinding,
    PublicationPolicyBlockingReasonCode,
    PublicationPolicyDecision,
    PublicationPolicyEvaluation,
    PublicationPolicyEvidenceSnapshot,
    PublicationPolicyOutcome,
    PublicationPolicyOutcomeStatus,
    PublicationPolicyRuleEvidence,
    PublicationPolicyV0,
    blocking_finding_sort_key,
    evaluate_policy_violations,
)
from afos_api.rule_packs.runner_models import (
    CandidateRuleIdentity,
    CandidateSuiteIdentity,
    CandidateTestCaseIdentity,
    TestCaseKind,
    TestRunReport,
)
from afos_api.rule_packs.test_models import validate_utc_timestamp

IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")


def evaluate_publication_policy(
    candidate: PublicationCandidate,
    test_report: TestRunReport,
    policy: PublicationPolicyV0,
    *,
    evaluation_id: str,
    evaluated_at: str,
    evaluated_by: str,
) -> PublicationPolicyOutcome:
    """Evaluate publication conditions without publishing or changing lifecycle."""
    if not _metadata_valid(evaluation_id, evaluated_at, evaluated_by):
        return _blocked(PublicationPolicyBlockingReasonCode.EVALUATION_METADATA_INVALID)

    try:
        validated_candidate = PublicationCandidate.model_validate_json(
            candidate.model_dump_json()
        )
    except Exception:  # noqa: BLE001 - untrusted public boundary is sanitized
        return _blocked(PublicationPolicyBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT)
    try:
        validated_report = TestRunReport.model_validate_json(test_report.model_dump_json())
    except Exception:  # noqa: BLE001 - untrusted public boundary is sanitized
        return _blocked(PublicationPolicyBlockingReasonCode.INPUT_TEST_REPORT_INCOHERENT)
    try:
        validated_policy = PublicationPolicyV0.model_validate_json(policy.model_dump_json())
    except Exception:  # noqa: BLE001 - untrusted public boundary is sanitized
        return _blocked(PublicationPolicyBlockingReasonCode.INPUT_POLICY_INCOHERENT)

    if not _contracts_supported(validated_candidate, validated_report, validated_policy):
        return _blocked(PublicationPolicyBlockingReasonCode.CONTRACT_VERSION_UNSUPPORTED)
    if not _identity_matches(validated_candidate, validated_report):
        return _blocked(PublicationPolicyBlockingReasonCode.CANDIDATE_REPORT_IDENTITY_MISMATCH)
    if not _catalog_matches(validated_candidate, validated_report):
        return _blocked(PublicationPolicyBlockingReasonCode.CANDIDATE_REPORT_CATALOG_MISMATCH)
    if not _scope_matches(validated_candidate, validated_policy):
        return _blocked(PublicationPolicyBlockingReasonCode.POLICY_SCOPE_MISMATCH)

    try:
        evidence = _build_evidence(validated_report)
        violations = evaluate_policy_violations(validated_policy, evidence)
        decision = (
            PublicationPolicyDecision.SATISFIED
            if not violations
            else PublicationPolicyDecision.NOT_SATISFIED
        )
        values = {
            "schema_version": "afos.publication-policy-evaluation/v0",
            "evaluator_contract_version": EVALUATOR_CONTRACT_VERSION,
            "candidate_contract_version": CANDIDATE_CONTRACT_VERSION,
            "runner_contract_version": RUNNER_CONTRACT_VERSION,
            "rule_engine_contract_version": RULE_ENGINE_CONTRACT_VERSION,
            "decision": decision,
            "evaluation_id": evaluation_id,
            "evaluated_at": evaluated_at,
            "evaluated_by": evaluated_by,
            "candidate_id": validated_candidate.candidate_id,
            "candidate_sha256": validated_candidate.candidate_sha256,
            "test_run_id": validated_report.run_id,
            "test_report_sha256": validated_report.test_report_sha256,
            "pack_id": validated_candidate.pack_id,
            "pack_version": validated_candidate.pack_version,
            "measure_id": validated_candidate.measure_id,
            "measure_version": validated_candidate.measure_version,
            "policy": validated_policy,
            "policy_sha256": validated_policy.policy_sha256,
            "evidence": evidence,
            "violations": violations,
        }
        digest = publication_policy_evaluation_record_sha256(**values)
        evaluation = PublicationPolicyEvaluation(
            **values, policy_evaluation_sha256=digest  # type: ignore[arg-type]
        )
        evaluation = PublicationPolicyEvaluation.model_validate_json(
            evaluation.model_dump_json()
        )
        return PublicationPolicyOutcome(
            status=PublicationPolicyOutcomeStatus.COMPLETED,
            evaluation=evaluation,
            blocking_findings=(),
        )
    except Exception:  # noqa: BLE001 - no construction detail crosses the boundary
        return _blocked(PublicationPolicyBlockingReasonCode.POLICY_EVALUATION_BUILD_FAILED)


def _metadata_valid(
    evaluation_id: object, evaluated_at: object, evaluated_by: object
) -> bool:
    if not isinstance(evaluation_id, str) or IDENTIFIER_RE.fullmatch(evaluation_id) is None:
        return False
    if not isinstance(evaluated_by, str) or IDENTIFIER_RE.fullmatch(evaluated_by) is None:
        return False
    try:
        validate_utc_timestamp(evaluated_at)
    except (TypeError, ValueError):
        return False
    return True


def _contracts_supported(
    candidate: PublicationCandidate,
    report: TestRunReport,
    policy: PublicationPolicyV0,
) -> bool:
    return (
        candidate.candidate_contract_version == CANDIDATE_CONTRACT_VERSION
        and report.runner_contract_version == RUNNER_CONTRACT_VERSION
        and report.rule_engine_contract_version == RULE_ENGINE_CONTRACT_VERSION
        and policy.candidate_contract_version == CANDIDATE_CONTRACT_VERSION
        and policy.runner_contract_version == RUNNER_CONTRACT_VERSION
        and policy.rule_engine_contract_version == RULE_ENGINE_CONTRACT_VERSION
    )


def _identity_matches(candidate: PublicationCandidate, report: TestRunReport) -> bool:
    return (
        candidate.candidate_id,
        candidate.candidate_sha256,
        candidate.pack_id,
        candidate.pack_version,
        candidate.measure_id,
        candidate.measure_version,
    ) == (
        report.candidate_id,
        report.candidate_sha256,
        report.pack_id,
        report.pack_version,
        report.measure_id,
        report.measure_version,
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


def _catalog_matches(candidate: PublicationCandidate, report: TestRunReport) -> bool:
    expected_rules, expected_suites = _candidate_catalog(candidate)
    return report.candidate_rules == expected_rules and report.candidate_suites == expected_suites


def _scope_matches(candidate: PublicationCandidate, policy: PublicationPolicyV0) -> bool:
    scope_pairs = (
        (policy.target_pack_id, candidate.pack_id),
        (policy.target_pack_version, candidate.pack_version),
        (policy.target_measure_id, candidate.measure_id),
        (policy.target_measure_version, candidate.measure_version),
    )
    return all(target is None or target == actual for target, actual in scope_pairs)


def _build_evidence(report: TestRunReport) -> PublicationPolicyEvidenceSnapshot:
    per_rule: list[PublicationPolicyRuleEvidence] = []
    for identity in report.candidate_rules:
        direct = tuple(
            item
            for item in report.rule_case_results
            if (item.rule_id, item.rule_version)
            == (identity.rule_id, identity.rule_version)
        )
        per_rule.append(
            PublicationPolicyRuleEvidence(
                rule_id=identity.rule_id,
                rule_version=identity.rule_version,
                direct_case_count=len(direct),
                direct_rule_states=tuple(
                    sorted(
                        {item.actual_result.state for item in direct},
                        key=lambda item: item.value,
                    )
                ),
                direct_reason_codes=tuple(
                    sorted(
                        {item.actual_result.reason_code for item in direct},
                        key=lambda item: item.value,
                    )
                ),
            )
        )
    summary = report.coverage.summary
    return PublicationPolicyEvidenceSnapshot(
        candidate_id=report.candidate_id,
        candidate_sha256=report.candidate_sha256,
        test_run_id=report.run_id,
        test_report_sha256=report.test_report_sha256,
        pack_id=report.pack_id,
        pack_version=report.pack_version,
        measure_id=report.measure_id,
        measure_version=report.measure_version,
        test_report_status=report.status,
        direct_coverage_basis_points=summary.direct_coverage_basis_points,
        execution_coverage_basis_points=summary.execution_coverage_basis_points,
        aggregate_case_count=len(report.aggregate_case_results),
        per_rule=tuple(per_rule),
        aggregate_states=tuple(
            sorted(
                {item.actual_result.aggregate_state for item in report.aggregate_case_results},
                key=lambda item: item.value,
            )
        ),
        aggregate_reason_codes=tuple(
            sorted(
                {
                    item.actual_result.aggregate_reason_code
                    for item in report.aggregate_case_results
                },
                key=lambda item: item.value,
            )
        ),
    )


def _blocked(code: PublicationPolicyBlockingReasonCode) -> PublicationPolicyOutcome:
    findings = (
        PublicationPolicyBlockingFinding(
            reason_code=code,
            message=BLOCKING_MESSAGES[code],
        ),
    )
    return PublicationPolicyOutcome(
        status=PublicationPolicyOutcomeStatus.BLOCKED,
        evaluation=None,
        blocking_findings=tuple(sorted(set(findings), key=blocking_finding_sort_key)),
    )
