from __future__ import annotations

import re

from afos_api.rule_packs.approval import evaluate_approval_record
from afos_api.rule_packs.approval_models import (
    APPROVAL_CONTRACT_VERSION,
    ApprovalRecord,
    ApprovalRecordDecision,
    ApprovalRecordOutcomeStatus,
)
from afos_api.rule_packs.candidate_models import CandidateSuiteKind, PublicationCandidate
from afos_api.rule_packs.publication_policy import evaluate_publication_policy
from afos_api.rule_packs.publication_policy_models import (
    CANDIDATE_CONTRACT_VERSION,
    EVALUATOR_CONTRACT_VERSION,
    RULE_ENGINE_CONTRACT_VERSION,
    RUNNER_CONTRACT_VERSION,
    PublicationPolicyDecision,
    PublicationPolicyEvaluation,
    PublicationPolicyOutcomeStatus,
    PublicationPolicyV0,
)
from afos_api.rule_packs.release_hashes import (
    executable_rule_catalog_sha256,
    executable_rule_pack_record_sha256,
    executable_rule_record_sha256,
    rule_pack_release_record_sha256,
)
from afos_api.rule_packs.release_models import (
    BLOCKING_MESSAGES,
    RELEASE_CONTRACT_VERSION,
    VIOLATION_MESSAGES,
    ExecutableRuleEntry,
    ExecutableRulePack,
    PublicationReleaseBlockingFinding,
    PublicationReleaseBlockingReasonCode,
    PublicationReleaseOutcome,
    PublicationReleaseOutcomeStatus,
    PublicationReleaseViolation,
    PublicationReleaseViolationCode,
    RuleLifecycleTransition,
    RulePackRelease,
    blocking_finding_sort_key,
    violation_sort_key,
)
from afos_api.rule_packs.runner_models import (
    CandidateRuleIdentity,
    CandidateSuiteIdentity,
    CandidateTestCaseIdentity,
    TestCaseKind,
    TestRunReport,
)
from afos_api.rule_packs.test_models import validate_utc_timestamp
from afos_api.rules.models import BindingLevel, LifecycleStatus, Rule

IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")


def build_publication_release(
    candidate: PublicationCandidate,
    test_report: TestRunReport,
    policy: PublicationPolicyV0,
    policy_evaluation: PublicationPolicyEvaluation,
    approval_record: ApprovalRecord,
    *,
    release_id: str,
    released_at: str,
    released_by: str,
    decision_record_id: str,
) -> PublicationReleaseOutcome:
    """Promote a fully replayed publication chain into immutable in-memory artifacts."""
    if not _metadata_valid(release_id, released_at, released_by, decision_record_id):
        return _blocked(PublicationReleaseBlockingReasonCode.RELEASE_METADATA_INVALID)

    try:
        candidate_v = PublicationCandidate.model_validate_json(candidate.model_dump_json())
    except Exception:  # noqa: BLE001 - untrusted boundary is sanitized
        return _blocked(PublicationReleaseBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT)
    try:
        report_v = TestRunReport.model_validate_json(test_report.model_dump_json())
    except Exception:  # noqa: BLE001 - untrusted boundary is sanitized
        return _blocked(PublicationReleaseBlockingReasonCode.INPUT_TEST_REPORT_INCOHERENT)
    try:
        policy_v = PublicationPolicyV0.model_validate_json(policy.model_dump_json())
    except Exception:  # noqa: BLE001 - untrusted boundary is sanitized
        return _blocked(PublicationReleaseBlockingReasonCode.INPUT_POLICY_INCOHERENT)
    try:
        evaluation_v = PublicationPolicyEvaluation.model_validate_json(
            policy_evaluation.model_dump_json()
        )
    except Exception:  # noqa: BLE001 - untrusted boundary is sanitized
        return _blocked(
            PublicationReleaseBlockingReasonCode.INPUT_POLICY_EVALUATION_INCOHERENT
        )
    try:
        approval_v = ApprovalRecord.model_validate_json(approval_record.model_dump_json())
    except Exception:  # noqa: BLE001 - untrusted boundary is sanitized
        return _blocked(
            PublicationReleaseBlockingReasonCode.INPUT_APPROVAL_RECORD_INCOHERENT
        )

    if not _contracts_supported(candidate_v, report_v, policy_v, evaluation_v, approval_v):
        return _blocked(PublicationReleaseBlockingReasonCode.CONTRACT_VERSION_UNSUPPORTED)
    if not _artifact_identity_matches(
        candidate_v, report_v, policy_v, evaluation_v, approval_v
    ):
        return _blocked(PublicationReleaseBlockingReasonCode.ARTIFACT_IDENTITY_MISMATCH)
    if not _catalog_matches(candidate_v, report_v):
        return _blocked(
            PublicationReleaseBlockingReasonCode.CANDIDATE_REPORT_CATALOG_MISMATCH
        )

    try:
        replay = evaluate_publication_policy(
            candidate_v,
            report_v,
            policy_v,
            evaluation_id=evaluation_v.evaluation_id,
            evaluated_at=evaluation_v.evaluated_at,
            evaluated_by=evaluation_v.evaluated_by,
        )
        policy_replay_matches = (
            replay.status is PublicationPolicyOutcomeStatus.COMPLETED
            and replay.evaluation is not None
            and replay.evaluation == evaluation_v
        )
    except Exception:  # noqa: BLE001 - hostile replay is sanitized
        policy_replay_matches = False
    if not policy_replay_matches:
        return _blocked(
            PublicationReleaseBlockingReasonCode.POLICY_EVALUATION_REPLAY_MISMATCH
        )

    try:
        approval_replay = evaluate_approval_record(
            candidate_v,
            report_v,
            policy_v,
            evaluation_v,
            approval_v.attestations,
            approval_record_id=approval_v.approval_record_id,
            recorded_at=approval_v.recorded_at,
            recorded_by=approval_v.recorded_by,
        )
        approval_replay_matches = (
            approval_replay.status is ApprovalRecordOutcomeStatus.COMPLETED
            and approval_replay.approval_record is not None
            and approval_replay.approval_record == approval_v
        )
    except Exception:  # noqa: BLE001 - hostile replay is sanitized
        approval_replay_matches = False
    if not approval_replay_matches:
        return _blocked(
            PublicationReleaseBlockingReasonCode.APPROVAL_RECORD_REPLAY_MISMATCH
        )

    if released_at < approval_v.recorded_at or any(
        released_at < item.attested_at for item in approval_v.attestations
    ):
        return _blocked(PublicationReleaseBlockingReasonCode.RELEASE_TIME_INCOHERENT)

    violations = _release_violations(evaluation_v, approval_v)
    if violations:
        return PublicationReleaseOutcome(
            status=PublicationReleaseOutcomeStatus.NOT_RELEASED,
            rule_pack_release=None,
            executable_rule_pack=None,
            release_violations=violations,
            blocking_findings=(),
        )

    try:
        entries = tuple(_promote_rule(item) for item in candidate_v.rules)
    except Exception:  # noqa: BLE001 - no promotion detail crosses the boundary
        return _blocked(PublicationReleaseBlockingReasonCode.RULE_PROMOTION_FAILED)

    try:
        catalog_sha256 = executable_rule_catalog_sha256(entries)
        transitions = tuple(
            RuleLifecycleTransition(
                rule_id=item.rule_id,
                rule_version=item.rule_version,
                release_id=release_id,
                transitioned_at=released_at,
                transitioned_by=released_by,
                decision_record_id=decision_record_id,
                approval_record_sha256=approval_v.approval_record_sha256,
            )
            for item in entries
        )
    except Exception:  # noqa: BLE001 - no catalog detail crosses the boundary
        return _blocked(
            PublicationReleaseBlockingReasonCode.EXECUTABLE_CATALOG_BUILD_FAILED
        )

    release_values = {
        "schema_version": "afos.rule-pack-release/v0",
        "release_contract_version": RELEASE_CONTRACT_VERSION,
        "release_id": release_id,
        "released_at": released_at,
        "released_by": released_by,
        "decision_record_id": decision_record_id,
        "candidate_id": candidate_v.candidate_id,
        "candidate_sha256": candidate_v.candidate_sha256,
        "draft_pack_semantic_sha256": candidate_v.draft_pack_semantic_sha256,
        "test_run_id": report_v.run_id,
        "test_report_sha256": report_v.test_report_sha256,
        "policy_id": policy_v.policy_id,
        "policy_version": policy_v.policy_version,
        "policy_sha256": policy_v.policy_sha256,
        "policy_evaluation_id": evaluation_v.evaluation_id,
        "policy_evaluation_sha256": evaluation_v.policy_evaluation_sha256,
        "approval_record_id": approval_v.approval_record_id,
        "approval_record_sha256": approval_v.approval_record_sha256,
        "pack_id": candidate_v.pack_id,
        "pack_version": candidate_v.pack_version,
        "measure_id": candidate_v.measure_id,
        "measure_version": candidate_v.measure_version,
        "executable_catalog_sha256": catalog_sha256,
        "transitions": transitions,
    }
    try:
        release_digest = rule_pack_release_record_sha256(**release_values)
        release = RulePackRelease(**release_values, release_sha256=release_digest)
        release = RulePackRelease.model_validate_json(release.model_dump_json())
    except Exception:  # noqa: BLE001 - no release detail crosses the boundary
        return _blocked(PublicationReleaseBlockingReasonCode.RELEASE_BUILD_FAILED)

    pack_values = {
        "schema_version": "afos.executable-rule-pack/v0",
        "release_contract_version": RELEASE_CONTRACT_VERSION,
        "release_id": release.release_id,
        "release_sha256": release.release_sha256,
        "draft_pack_semantic_sha256": release.draft_pack_semantic_sha256,
        "pack_id": release.pack_id,
        "pack_version": release.pack_version,
        "measure_id": release.measure_id,
        "measure_version": release.measure_version,
        "executable_catalog_sha256": release.executable_catalog_sha256,
        "entries": entries,
    }
    try:
        pack_digest = executable_rule_pack_record_sha256(**pack_values)
        executable_pack = ExecutableRulePack(
            **pack_values, executable_rule_pack_sha256=pack_digest
        )
        executable_pack = ExecutableRulePack.model_validate_json(
            executable_pack.model_dump_json()
        )
        return PublicationReleaseOutcome(
            status=PublicationReleaseOutcomeStatus.RELEASED,
            rule_pack_release=release,
            executable_rule_pack=executable_pack,
            release_violations=(),
            blocking_findings=(),
        )
    except Exception:  # noqa: BLE001 - no executable pack detail crosses the boundary
        return _blocked(
            PublicationReleaseBlockingReasonCode.EXECUTABLE_RULE_PACK_BUILD_FAILED
        )


def _metadata_valid(*values: object) -> bool:
    release_id, released_at, released_by, decision_record_id = values
    if any(
        not isinstance(item, str) or IDENTIFIER_RE.fullmatch(item) is None
        for item in (release_id, released_by, decision_record_id)
    ):
        return False
    try:
        validate_utc_timestamp(released_at)
    except (TypeError, ValueError):
        return False
    return True


def _contracts_supported(candidate, report, policy, evaluation, approval) -> bool:
    return (
        candidate.candidate_contract_version == CANDIDATE_CONTRACT_VERSION
        and report.runner_contract_version == RUNNER_CONTRACT_VERSION
        and report.rule_engine_contract_version == RULE_ENGINE_CONTRACT_VERSION
        and policy.candidate_contract_version == CANDIDATE_CONTRACT_VERSION
        and policy.runner_contract_version == RUNNER_CONTRACT_VERSION
        and policy.rule_engine_contract_version == RULE_ENGINE_CONTRACT_VERSION
        and evaluation.evaluator_contract_version == EVALUATOR_CONTRACT_VERSION
        and evaluation.candidate_contract_version == CANDIDATE_CONTRACT_VERSION
        and evaluation.runner_contract_version == RUNNER_CONTRACT_VERSION
        and evaluation.rule_engine_contract_version == RULE_ENGINE_CONTRACT_VERSION
        and approval.approval_contract_version == APPROVAL_CONTRACT_VERSION
    )


def _artifact_identity_matches(candidate, report, policy, evaluation, approval) -> bool:
    base = (
        candidate.candidate_id,
        candidate.candidate_sha256,
        report.run_id,
        report.test_report_sha256,
        policy.policy_id,
        policy.policy_version,
        policy.policy_sha256,
        evaluation.evaluation_id,
        evaluation.policy_evaluation_sha256,
    )
    return (
        (report.candidate_id, report.candidate_sha256) == base[:2]
        and (
            report.pack_id,
            report.pack_version,
            report.measure_id,
            report.measure_version,
        )
        == (
            candidate.pack_id,
            candidate.pack_version,
            candidate.measure_id,
            candidate.measure_version,
        )
        and (
            evaluation.candidate_id,
            evaluation.candidate_sha256,
            evaluation.test_run_id,
            evaluation.test_report_sha256,
            evaluation.pack_id,
            evaluation.pack_version,
            evaluation.measure_id,
            evaluation.measure_version,
            evaluation.policy.policy_id,
            evaluation.policy.policy_version,
            evaluation.policy_sha256,
            evaluation.evaluation_id,
            evaluation.policy_evaluation_sha256,
        )
        == (
            *base[:4],
            candidate.pack_id,
            candidate.pack_version,
            candidate.measure_id,
            candidate.measure_version,
            *base[4:],
        )
        and evaluation.policy == policy
        and (
            approval.candidate_id,
            approval.candidate_sha256,
            approval.test_run_id,
            approval.test_report_sha256,
            approval.policy_id,
            approval.policy_version,
            approval.policy_sha256,
            approval.policy_evaluation_id,
            approval.policy_evaluation_sha256,
        )
        == base
        and approval.policy_evaluation_decision is evaluation.decision
    )


def _catalog_matches(candidate: PublicationCandidate, report: TestRunReport) -> bool:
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
    return report.candidate_rules == rules and report.candidate_suites == suites


def _release_violations(
    evaluation: PublicationPolicyEvaluation, approval: ApprovalRecord
) -> tuple[PublicationReleaseViolation, ...]:
    codes: set[PublicationReleaseViolationCode] = set()
    if evaluation.decision is not PublicationPolicyDecision.SATISFIED:
        codes.add(PublicationReleaseViolationCode.POLICY_EVALUATION_NOT_SATISFIED)
    if approval.decision is not ApprovalRecordDecision.APPROVED:
        codes.add(PublicationReleaseViolationCode.APPROVAL_RECORD_NOT_APPROVED)
    return tuple(
        sorted(
            (
                PublicationReleaseViolation(
                    reason_code=code, message=VIOLATION_MESSAGES[code]
                )
                for code in codes
            ),
            key=violation_sort_key,
        )
    )


def _promote_rule(snapshot) -> ExecutableRuleEntry:
    source = snapshot.rule
    if (
        source.lifecycle_status is not LifecycleStatus.DRAFT
        or source.binding_level is not BindingLevel.UNVALIDATED
        or source.is_executable
    ):
        raise ValueError("source rule is not promotable")
    promoted = Rule(
        id=source.id,
        rule_version=source.rule_version,
        lifecycle_status=LifecycleStatus.APPROVED,
        binding_level=BindingLevel.VALIDATED,
        title=source.title,
        fact_path=source.fact_path,
        operator=source.operator,
        expected=source.expected,
        severity=source.severity,
        applicability=source.applicability,
        messages=source.messages,
        normative_references=source.normative_references,
        effective_from=source.effective_from,
        effective_to=source.effective_to,
    )
    promoted = Rule.model_validate_json(promoted.model_dump_json())
    unchanged = (
        source.id,
        source.rule_version,
        source.title,
        source.fact_path,
        source.operator,
        source.expected,
        source.severity,
        source.applicability,
        source.messages,
        source.normative_references,
        source.effective_from,
        source.effective_to,
    ) == (
        promoted.id,
        promoted.rule_version,
        promoted.title,
        promoted.fact_path,
        promoted.operator,
        promoted.expected,
        promoted.severity,
        promoted.applicability,
        promoted.messages,
        promoted.normative_references,
        promoted.effective_from,
        promoted.effective_to,
    )
    if not unchanged or not promoted.is_executable:
        raise ValueError("promoted rule invariants are not satisfied")
    values = {
        "rule": promoted,
        "rule_id": promoted.id,
        "rule_version": promoted.rule_version,
        "source_sha256": snapshot.source_sha256,
        "draft_rule_semantic_sha256": snapshot.semantic_sha256,
        "interpretation_id": snapshot.interpretation_id,
        "interpretation_version": snapshot.interpretation_version,
    }
    digest = executable_rule_record_sha256(**values)
    entry = ExecutableRuleEntry(**values, executable_rule_sha256=digest)
    return ExecutableRuleEntry.model_validate_json(entry.model_dump_json())


def _blocked(code: PublicationReleaseBlockingReasonCode) -> PublicationReleaseOutcome:
    finding = PublicationReleaseBlockingFinding(
        reason_code=code, message=BLOCKING_MESSAGES[code]
    )
    return PublicationReleaseOutcome(
        status=PublicationReleaseOutcomeStatus.BLOCKED,
        rule_pack_release=None,
        executable_rule_pack=None,
        release_violations=(),
        blocking_findings=tuple(
            sorted({finding}, key=blocking_finding_sort_key)
        ),
    )
