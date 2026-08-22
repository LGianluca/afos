from __future__ import annotations

import re

from app.models.approval import (
    APPROVAL_CONTRACT_VERSION,
    BLOCKING_MESSAGES,
    MAX_ATTESTATIONS,
    ApprovalAttestationV0,
    ApprovalRecord,
    ApprovalRecordBlockingFinding,
    ApprovalRecordBlockingReasonCode,
    ApprovalRecordDecision,
    ApprovalRecordOutcome,
    ApprovalRecordOutcomeStatus,
    blocking_finding_sort_key,
    evaluate_approval_violations,
)
from app.models.candidate import PublicationCandidate
from app.models.publication_policy import (
    CANDIDATE_CONTRACT_VERSION,
    EVALUATOR_CONTRACT_VERSION,
    RULE_ENGINE_CONTRACT_VERSION,
    RUNNER_CONTRACT_VERSION,
    PublicationPolicyEvaluation,
    PublicationPolicyOutcomeStatus,
    PublicationPolicyV0,
)
from app.models.rule_pack_test import validate_utc_timestamp
from app.models.runner import TestRunReport
from app.rule_packs.approval_hashes import approval_record_record_sha256
from app.rule_packs.publication_policy import evaluate_publication_policy

IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")


def evaluate_approval_record(
    candidate: PublicationCandidate,
    test_report: TestRunReport,
    policy: PublicationPolicyV0,
    policy_evaluation: PublicationPolicyEvaluation,
    attestations: tuple[ApprovalAttestationV0, ...],
    *,
    approval_record_id: str,
    recorded_at: str,
    recorded_by: str,
) -> ApprovalRecordOutcome:
    """Build a non-executable human approval record from hash-bound artifacts."""
    if not _metadata_valid(approval_record_id, recorded_at, recorded_by):
        return _blocked(ApprovalRecordBlockingReasonCode.APPROVAL_RECORD_METADATA_INVALID)

    try:
        validated_candidate = PublicationCandidate.model_validate_json(candidate.model_dump_json())
    except Exception:  # noqa: BLE001 - untrusted public boundary is sanitized
        return _blocked(ApprovalRecordBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT)
    try:
        validated_report = TestRunReport.model_validate_json(test_report.model_dump_json())
    except Exception:  # noqa: BLE001 - untrusted public boundary is sanitized
        return _blocked(ApprovalRecordBlockingReasonCode.INPUT_TEST_REPORT_INCOHERENT)
    try:
        validated_policy = PublicationPolicyV0.model_validate_json(policy.model_dump_json())
    except Exception:  # noqa: BLE001 - untrusted public boundary is sanitized
        return _blocked(ApprovalRecordBlockingReasonCode.INPUT_POLICY_INCOHERENT)
    try:
        validated_evaluation = PublicationPolicyEvaluation.model_validate_json(
            policy_evaluation.model_dump_json()
        )
    except Exception:  # noqa: BLE001 - untrusted public boundary is sanitized
        return _blocked(ApprovalRecordBlockingReasonCode.INPUT_POLICY_EVALUATION_INCOHERENT)
    if type(attestations) is not tuple or len(attestations) > MAX_ATTESTATIONS:
        return _blocked(ApprovalRecordBlockingReasonCode.ATTESTATION_SET_INCOHERENT)
    validated_attestations: list[ApprovalAttestationV0] = []
    for attestation in attestations:
        try:
            validated_attestations.append(
                ApprovalAttestationV0.model_validate_json(attestation.model_dump_json())
            )
        except Exception:  # noqa: BLE001 - untrusted public boundary is sanitized
            return _blocked(ApprovalRecordBlockingReasonCode.INPUT_ATTESTATION_INCOHERENT)

    candidate_v = validated_candidate
    report_v = validated_report
    policy_v = validated_policy
    evaluation_v = validated_evaluation
    attestations_v = tuple(validated_attestations)
    if not _contracts_supported(candidate_v, report_v, policy_v, evaluation_v, attestations_v):
        return _blocked(ApprovalRecordBlockingReasonCode.CONTRACT_VERSION_UNSUPPORTED)
    if not _artifact_identity_matches(candidate_v, report_v, policy_v, evaluation_v):
        return _blocked(ApprovalRecordBlockingReasonCode.ARTIFACT_IDENTITY_MISMATCH)

    try:
        replay = evaluate_publication_policy(
            candidate_v,
            report_v,
            policy_v,
            evaluation_id=evaluation_v.evaluation_id,
            evaluated_at=evaluation_v.evaluated_at,
            evaluated_by=evaluation_v.evaluated_by,
        )
        replay_matches = (
            replay.status is PublicationPolicyOutcomeStatus.COMPLETED
            and replay.evaluation is not None
            and replay.evaluation == evaluation_v
        )
    except Exception:  # noqa: BLE001 - replay boundary is fail-closed and sanitized
        replay_matches = False
    if not replay_matches:
        return _blocked(ApprovalRecordBlockingReasonCode.POLICY_EVALUATION_REPLAY_MISMATCH)

    ids = tuple(item.attestation_id for item in attestations_v)
    roles = tuple(item.role for item in attestations_v)
    if len(set(ids)) != len(ids) or len(set(roles)) != len(roles):
        return _blocked(ApprovalRecordBlockingReasonCode.ATTESTATION_SET_INCOHERENT)
    if not _attestations_bound(candidate_v, report_v, policy_v, evaluation_v, attestations_v):
        return _blocked(ApprovalRecordBlockingReasonCode.ATTESTATION_BINDING_MISMATCH)
    if any(item.attested_at > recorded_at for item in attestations_v):
        return _blocked(ApprovalRecordBlockingReasonCode.ATTESTATION_TIME_INCOHERENT)

    ordered = tuple(sorted(attestations_v, key=lambda item: (item.role.value, item.attestation_id)))
    try:
        violations = evaluate_approval_violations(evaluation_v.decision, ordered)
        decision = (
            ApprovalRecordDecision.APPROVED
            if not violations
            else ApprovalRecordDecision.NOT_APPROVED
        )
        values = {
            "schema_version": "afos.approval-record/v0",
            "approval_contract_version": APPROVAL_CONTRACT_VERSION,
            "decision": decision,
            "approval_record_id": approval_record_id,
            "recorded_at": recorded_at,
            "recorded_by": recorded_by,
            "candidate_id": candidate_v.candidate_id,
            "candidate_sha256": candidate_v.candidate_sha256,
            "test_run_id": report_v.run_id,
            "test_report_sha256": report_v.test_report_sha256,
            "policy_id": policy_v.policy_id,
            "policy_version": policy_v.policy_version,
            "policy_sha256": policy_v.policy_sha256,
            "policy_evaluation_id": evaluation_v.evaluation_id,
            "policy_evaluation_sha256": evaluation_v.policy_evaluation_sha256,
            "policy_evaluation_decision": evaluation_v.decision,
            "attestations": ordered,
            "violations": violations,
        }
        digest = approval_record_record_sha256(**values)
        record = ApprovalRecord(**values, approval_record_sha256=digest)  # type: ignore[arg-type]
        record = ApprovalRecord.model_validate_json(record.model_dump_json())
        return ApprovalRecordOutcome(
            status=ApprovalRecordOutcomeStatus.COMPLETED,
            approval_record=record,
            blocking_findings=(),
        )
    except Exception:  # noqa: BLE001 - no construction detail crosses the boundary
        return _blocked(ApprovalRecordBlockingReasonCode.APPROVAL_RECORD_BUILD_FAILED)


def _metadata_valid(record_id: object, recorded_at: object, recorded_by: object) -> bool:
    if not isinstance(record_id, str) or IDENTIFIER_RE.fullmatch(record_id) is None:
        return False
    if not isinstance(recorded_by, str) or IDENTIFIER_RE.fullmatch(recorded_by) is None:
        return False
    try:
        validate_utc_timestamp(recorded_at)
    except (TypeError, ValueError):
        return False
    return True


def _contracts_supported(candidate, report, policy, evaluation, attestations) -> bool:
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
        and all(
            item.approval_contract_version == APPROVAL_CONTRACT_VERSION for item in attestations
        )
    )


def _artifact_identity_matches(candidate, report, policy, evaluation) -> bool:
    return (
        (
            candidate.candidate_id,
            candidate.candidate_sha256,
            candidate.pack_id,
            candidate.pack_version,
            candidate.measure_id,
            candidate.measure_version,
        )
        == (
            report.candidate_id,
            report.candidate_sha256,
            report.pack_id,
            report.pack_version,
            report.measure_id,
            report.measure_version,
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
        )
        == (
            candidate.candidate_id,
            candidate.candidate_sha256,
            report.run_id,
            report.test_report_sha256,
            candidate.pack_id,
            candidate.pack_version,
            candidate.measure_id,
            candidate.measure_version,
            policy.policy_id,
            policy.policy_version,
            policy.policy_sha256,
        )
        and evaluation.policy == policy
    )


def _attestations_bound(candidate, report, policy, evaluation, attestations) -> bool:
    expected = (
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
    return all(
        (
            item.candidate_id,
            item.candidate_sha256,
            item.test_run_id,
            item.test_report_sha256,
            item.policy_id,
            item.policy_version,
            item.policy_sha256,
            item.policy_evaluation_id,
            item.policy_evaluation_sha256,
        )
        == expected
        for item in attestations
    )


def _blocked(code: ApprovalRecordBlockingReasonCode) -> ApprovalRecordOutcome:
    finding = ApprovalRecordBlockingFinding(reason_code=code, message=BLOCKING_MESSAGES[code])
    return ApprovalRecordOutcome(
        status=ApprovalRecordOutcomeStatus.BLOCKED,
        approval_record=None,
        blocking_findings=tuple(sorted({finding}, key=blocking_finding_sort_key)),
    )
