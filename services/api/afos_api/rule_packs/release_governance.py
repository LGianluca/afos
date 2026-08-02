from __future__ import annotations

from afos_api.rule_packs.approval_governance import evaluate_approval_governance
from afos_api.rule_packs.approval_governance_models import (
    ApprovalGovernanceOutcomeStatus,
    ApprovalRecordV1,
    ApprovalRecordV1Status,
)
from afos_api.rule_packs.candidate_models import PublicationCandidate
from afos_api.rule_packs.publication_policy_models import (
    PublicationPolicyEvaluation,
    PublicationPolicyV0,
)
from afos_api.rule_packs.release import _catalog_matches, _promote_rule
from afos_api.rule_packs.release_governance_hashes import (
    executable_rule_pack_v1_record_sha256,
    rule_pack_release_v1_record_sha256,
)
from afos_api.rule_packs.release_governance_models import (
    RELEASE_GOVERNANCE_CONTRACT_VERSION,
    ExecutableRulePackV1,
    PublicationReleaseOutcomeV1,
    RuleLifecycleTransitionV1,
    RulePackReleaseV1,
)
from afos_api.rule_packs.release_hashes import executable_rule_catalog_sha256
from afos_api.rule_packs.release_models import (
    BLOCKING_MESSAGES,
    VIOLATION_MESSAGES,
    PublicationReleaseBlockingFinding,
    PublicationReleaseBlockingReasonCode,
    PublicationReleaseOutcomeStatus,
    PublicationReleaseViolation,
    PublicationReleaseViolationCode,
)
from afos_api.rule_packs.runner_models import TestRunReport
from afos_api.rule_packs.test_models import validate_utc_timestamp


def build_publication_release_v1(
    candidate: PublicationCandidate,
    test_report: TestRunReport,
    policy: PublicationPolicyV0,
    policy_evaluation: PublicationPolicyEvaluation,
    approval_record: ApprovalRecordV1,
    *,
    release_id: str,
    released_at: str,
    released_by: str,
    decision_record_id: str,
) -> PublicationReleaseOutcomeV1:
    """Create governed v1 release artifacts; v0 approval records are rejected."""
    try:
        if (
            type(candidate) is not PublicationCandidate
            or type(test_report) is not TestRunReport
            or type(policy) is not PublicationPolicyV0
            or type(policy_evaluation) is not PublicationPolicyEvaluation
            or type(approval_record) is not ApprovalRecordV1
        ):
            raise TypeError("v1 release requires exact governed chain types")
        candidate_v = PublicationCandidate.model_validate_json(candidate.model_dump_json())
        report_v = TestRunReport.model_validate_json(test_report.model_dump_json())
        policy_v = PublicationPolicyV0.model_validate_json(policy.model_dump_json())
        evaluation_v = PublicationPolicyEvaluation.model_validate_json(
            policy_evaluation.model_dump_json()
        )
        approval_v = ApprovalRecordV1.model_validate_json(approval_record.model_dump_json())
        validate_utc_timestamp(released_at)
        if any(
            not isinstance(item, str) or not item
            for item in (release_id, released_by, decision_record_id)
        ):
            raise ValueError("invalid release metadata")
    except Exception:
        return _blocked(PublicationReleaseBlockingReasonCode.INPUT_APPROVAL_RECORD_INCOHERENT)
    replay = evaluate_approval_governance(
        candidate_v,
        report_v,
        policy_v,
        evaluation_v,
        approval_v.human_attestations,
        approval_v.automated_review_evidence,
        governance_profile=approval_v.governance_profile,
        assurance_level=approval_v.assurance_level,
        approval_record_id=approval_v.approval_record_id,
        recorded_at=approval_v.recorded_at,
        recorded_by=approval_v.recorded_by,
    )
    if (
        replay.status is not ApprovalGovernanceOutcomeStatus.COMPLETED
        or replay.approval_record != approval_v
    ):
        return _blocked(PublicationReleaseBlockingReasonCode.APPROVAL_RECORD_REPLAY_MISMATCH)
    if not _catalog_matches(candidate_v, report_v):
        return _blocked(PublicationReleaseBlockingReasonCode.CANDIDATE_REPORT_CATALOG_MISMATCH)
    if released_at < approval_v.recorded_at:
        return _blocked(PublicationReleaseBlockingReasonCode.RELEASE_TIME_INCOHERENT)
    if approval_v.status is ApprovalRecordV1Status.NOT_APPROVED:
        return PublicationReleaseOutcomeV1(
            status=PublicationReleaseOutcomeStatus.NOT_RELEASED,
            rule_pack_release=None,
            executable_rule_pack=None,
            release_violations=(
                PublicationReleaseViolation(
                    reason_code=PublicationReleaseViolationCode.APPROVAL_RECORD_NOT_APPROVED,
                    message=VIOLATION_MESSAGES[
                        PublicationReleaseViolationCode.APPROVAL_RECORD_NOT_APPROVED
                    ],
                ),
            ),
            blocking_findings=(),
        )
    try:
        entries = tuple(_promote_rule(item) for item in candidate_v.rules)
        catalog = executable_rule_catalog_sha256(entries)
        transitions = tuple(
            RuleLifecycleTransitionV1(
                rule_id=item.rule_id,
                rule_version=item.rule_version,
                release_id=release_id,
                transitioned_at=released_at,
                transitioned_by=released_by,
                decision_record_id=decision_record_id,
                approval_record_sha256=approval_v.approval_record_sha256,
                governance_profile=approval_v.governance_profile,
                assurance_level=approval_v.assurance_level,
            )
            for item in entries
        )
        release_values = {
            "schema_version": "afos.rule-pack-release/v1",
            "release_contract_version": RELEASE_GOVERNANCE_CONTRACT_VERSION,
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
            "governance_profile": approval_v.governance_profile,
            "assurance_level": approval_v.assurance_level,
            "approval_status": approval_v.status,
            "pack_id": candidate_v.pack_id,
            "pack_version": candidate_v.pack_version,
            "measure_id": candidate_v.measure_id,
            "measure_version": candidate_v.measure_version,
            "executable_catalog_sha256": catalog,
            "transitions": transitions,
        }
        release = RulePackReleaseV1(
            **release_values, release_sha256=rule_pack_release_v1_record_sha256(**release_values)
        )
        pack_values = {
            "schema_version": "afos.executable-rule-pack/v1",
            "release_contract_version": RELEASE_GOVERNANCE_CONTRACT_VERSION,
            "release_id": release.release_id,
            "release_sha256": release.release_sha256,
            "governance_profile": release.governance_profile,
            "assurance_level": release.assurance_level,
            "approval_status": release.approval_status,
            "draft_pack_semantic_sha256": release.draft_pack_semantic_sha256,
            "pack_id": release.pack_id,
            "pack_version": release.pack_version,
            "measure_id": release.measure_id,
            "measure_version": release.measure_version,
            "executable_catalog_sha256": catalog,
            "entries": entries,
        }
        pack = ExecutableRulePackV1(
            **pack_values,
            executable_rule_pack_sha256=executable_rule_pack_v1_record_sha256(**pack_values),
        )
        return PublicationReleaseOutcomeV1(
            status=PublicationReleaseOutcomeStatus.RELEASED,
            rule_pack_release=RulePackReleaseV1.model_validate_json(release.model_dump_json()),
            executable_rule_pack=ExecutableRulePackV1.model_validate_json(pack.model_dump_json()),
            release_violations=(),
            blocking_findings=(),
        )
    except Exception:
        return _blocked(PublicationReleaseBlockingReasonCode.RELEASE_BUILD_FAILED)


def _blocked(code: PublicationReleaseBlockingReasonCode) -> PublicationReleaseOutcomeV1:
    return PublicationReleaseOutcomeV1(
        status=PublicationReleaseOutcomeStatus.BLOCKED,
        rule_pack_release=None,
        executable_rule_pack=None,
        release_violations=(),
        blocking_findings=(
            PublicationReleaseBlockingFinding(reason_code=code, message=BLOCKING_MESSAGES[code]),
        ),
    )
