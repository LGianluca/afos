from __future__ import annotations

from afos_api.rule_packs.approval_governance import evaluate_approval_governance
from afos_api.rule_packs.approval_governance_hashes import (
    approval_record_v1_record_sha256,
    automated_review_evidence_record_sha256,
    human_approval_attestation_record_sha256,
)
from afos_api.rule_packs.approval_governance_models import (
    APPROVAL_GOVERNANCE_CONTRACT_VERSION,
    BLOCKING_MESSAGES,
    ActorKind,
    ApprovalGovernanceBlockingFinding,
    ApprovalGovernanceBlockingReasonCode,
    ApprovalGovernanceOutcome,
    ApprovalGovernanceOutcomeStatus,
    ApprovalRecordV1,
    ApprovalRecordV1Status,
    AssuranceLevel,
    AutomatedReviewEvidenceV0,
    AutomatedReviewFinding,
    GovernanceProfile,
    GovernanceRole,
    HumanApprovalAttestationV0,
)
from afos_api.rule_packs.approval_models import ApprovalDecision
from afos_api.rule_packs.candidate_models import PublicationCandidate
from afos_api.rule_packs.piemonte_publication_approval_hashes import (
    final_review_packet_record_sha256,
)
from afos_api.rule_packs.piemonte_publication_approval_models import (
    EXPECTED_PACK_ID,
    EXPECTED_PACK_VERSION,
    EXPECTED_PUBLISHER_ID,
    EXPECTED_REVIEWER_ID,
    PIEMONTE_APPROVAL_CONTRACT_VERSION,
    EditorialDecisionReference,
    FinalReviewPacketV0,
    ReviewPacketNotice,
    RuleVersionReference,
)
from afos_api.rule_packs.publication_policy_models import (
    PublicationPolicyDecision,
    PublicationPolicyEvaluation,
    PublicationPolicyV0,
)
from afos_api.rule_packs.publication_readiness_models import (
    PublicationReadinessBundleV0,
    PublicationReadinessStatus,
)
from afos_api.rule_packs.runner_models import TestRunReport, TestRunReportStatus
from afos_api.rule_packs.test_models import validate_utc_timestamp

MAX_RENDERED_MARKDOWN_BYTES = 64 * 1024

class PublicationApprovalInputError(ValueError):
    pass


def build_piemonte_final_review_packet(
    readiness: PublicationReadinessBundleV0,
    candidate: PublicationCandidate,
    test_report: TestRunReport,
    policy: PublicationPolicyV0,
    policy_evaluation: PublicationPolicyEvaluation,
    *,
    packet_id: str,
    prepared_at: str,
    prepared_by: str,
) -> FinalReviewPacketV0:
    """Build the review packet from replayable upstream artifacts; never approve."""
    readiness_v = _round_trip(PublicationReadinessBundleV0, readiness)
    candidate_v = _round_trip(PublicationCandidate, candidate)
    report_v = _round_trip(TestRunReport, test_report)
    policy_v = _round_trip(PublicationPolicyV0, policy)
    evaluation_v = _round_trip(PublicationPolicyEvaluation, policy_evaluation)
    if None in (readiness_v, candidate_v, report_v, policy_v, evaluation_v):
        raise PublicationApprovalInputError("publication approval input is incoherent")
    assert readiness_v is not None
    assert candidate_v is not None
    assert report_v is not None
    assert policy_v is not None
    assert evaluation_v is not None
    identity = (
        candidate_v.candidate_id,
        candidate_v.candidate_sha256,
        candidate_v.pack_id,
        candidate_v.pack_version,
        candidate_v.measure_id,
        candidate_v.measure_version,
    )
    if identity != (
        report_v.candidate_id,
        report_v.candidate_sha256,
        report_v.pack_id,
        report_v.pack_version,
        report_v.measure_id,
        report_v.measure_version,
    ) or (
        evaluation_v.candidate_id,
        evaluation_v.candidate_sha256,
        evaluation_v.test_run_id,
        evaluation_v.test_report_sha256,
        evaluation_v.policy,
        evaluation_v.policy_sha256,
    ) != (
        candidate_v.candidate_id,
        candidate_v.candidate_sha256,
        report_v.run_id,
        report_v.test_report_sha256,
        policy_v,
        policy_v.policy_sha256,
    ):
        raise PublicationApprovalInputError("publication approval binding does not match")
    if (
        readiness_v.pack_id,
        readiness_v.pack_version,
        readiness_v.measure_id,
        readiness_v.measure_version,
        readiness_v.draft_pack_semantic_sha256,
        readiness_v.candidate_sha256,
        readiness_v.test_report_sha256,
        readiness_v.policy_sha256,
        readiness_v.policy_evaluation_sha256,
    ) != (
        candidate_v.pack_id,
        candidate_v.pack_version,
        candidate_v.measure_id,
        candidate_v.measure_version,
        candidate_v.draft_pack_semantic_sha256,
        candidate_v.candidate_sha256,
        report_v.test_report_sha256,
        policy_v.policy_sha256,
        evaluation_v.policy_evaluation_sha256,
    ):
        raise PublicationApprovalInputError("readiness binding does not match")
    if (
        candidate_v.pack_id,
        candidate_v.pack_version,
        readiness_v.status,
        report_v.status,
        evaluation_v.decision,
    ) != (
        EXPECTED_PACK_ID,
        EXPECTED_PACK_VERSION,
        PublicationReadinessStatus.READY_FOR_HUMAN_REVIEW,
        TestRunReportStatus.PASSED,
        PublicationPolicyDecision.SATISFIED,
    ):
        raise PublicationApprovalInputError("Piemonte readiness is not reviewable")

    findings = tuple(
        sorted(
            (
                ReviewPacketNotice(
                    source="READINESS",
                    code=item.reason_code.value,
                    message=item.message,
                )
                for item in readiness_v.findings
            ),
            key=lambda item: (item.source, item.code, item.message),
        )
    )
    warnings = tuple(
        sorted(
            (
                ReviewPacketNotice(
                    source="DRAFT",
                    code=item.warning_code.value,
                    message=(
                        f"{item.warning_code.value.replace('_', ' ').lower()} "
                        f"(count: {item.count})"
                    ),
                )
                for item in readiness_v.warning_summary
            ),
            key=lambda item: (item.source, item.code, item.message),
        )
    )
    editorial = tuple(
        EditorialDecisionReference(
            interpretation_id=item.interpretation_id,
            interpretation_version=item.interpretation_version,
            lifecycle_status=item.lifecycle_status,
            authored_by=item.authored_by,
            reviewed_by=_required(item.reviewed_by),
            decision_record_id=_required(item.decision_record_id),
        )
        for item in readiness_v.interpretation_review_catalog
    )
    values = {
        "schema_version": "afos.final-review-packet/v0",
        "contract_version": PIEMONTE_APPROVAL_CONTRACT_VERSION,
        "packet_id": packet_id,
        "prepared_at": prepared_at,
        "prepared_by": prepared_by,
        "pack_id": candidate_v.pack_id,
        "pack_version": candidate_v.pack_version,
        "measure_id": candidate_v.measure_id,
        "measure_version": candidate_v.measure_version,
        "pack_semantic_sha256": candidate_v.draft_pack_semantic_sha256,
        "candidate_id": candidate_v.candidate_id,
        "candidate_sha256": candidate_v.candidate_sha256,
        "candidate_created_at": candidate_v.created_at,
        "candidate_created_by": candidate_v.created_by,
        "test_run_id": report_v.run_id,
        "test_report_sha256": report_v.test_report_sha256,
        "test_executed_at": report_v.executed_at,
        "test_executed_by": report_v.executed_by,
        "policy_id": policy_v.policy_id,
        "policy_version": policy_v.policy_version,
        "policy_sha256": policy_v.policy_sha256,
        "policy_evaluation_id": evaluation_v.evaluation_id,
        "policy_evaluation_sha256": evaluation_v.policy_evaluation_sha256,
        "policy_evaluated_at": evaluation_v.evaluated_at,
        "policy_evaluated_by": evaluation_v.evaluated_by,
        "readiness_bundle_id": None,
        "readiness_bundle_sha256": readiness_v.readiness_bundle_sha256,
        "readiness_status": readiness_v.status,
        "rules": tuple(
            RuleVersionReference(rule_id=item.rule_id, rule_version=item.rule_version)
            for item in report_v.candidate_rules
        ),
        "declared_rule_count": readiness_v.declared_rule_count,
        "declared_case_count": readiness_v.declared_case_count,
        "completed_case_count": _required(readiness_v.official_completed_case_count),
        "passed_case_count": _required(readiness_v.official_passed_case_count),
        "failed_case_count": _required(readiness_v.official_failed_case_count),
        "blocked_case_count": _required(readiness_v.official_blocked_case_count),
        "test_report_status": report_v.status,
        "direct_coverage_basis_points": _required(
            readiness_v.official_direct_coverage_basis_points
        ),
        "execution_coverage_basis_points": _required(
            readiness_v.official_execution_coverage_basis_points
        ),
        "findings": findings,
        "warnings": warnings,
        "governance_profile": GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
        "required_assurance": AssuranceLevel.HUMAN_CONFIRMED,
        "automated_reviewer_id": EXPECTED_REVIEWER_ID,
        "automated_actor_kind": ActorKind.AUTOMATED_SYSTEM,
        "accountable_publisher_id": EXPECTED_PUBLISHER_ID,
        "accountable_publisher_actor_kind": ActorKind.HUMAN,
        "accountable_publisher_role": GovernanceRole.ACCOUNTABLE_PUBLISHER,
        "editorial_decision_references": editorial,
    }
    try:
        packet = FinalReviewPacketV0(
            **values, packet_sha256=final_review_packet_record_sha256(**values)
        )
        return FinalReviewPacketV0.model_validate_json(
            packet.model_dump_json(warnings="error")
        )
    except Exception:
        raise PublicationApprovalInputError("final review packet build failed") from None


def build_piemonte_automated_review_evidence(
    packet: FinalReviewPacketV0,
    findings: tuple[AutomatedReviewFinding, ...],
    *,
    evidence_id: str,
    reviewer_id: str,
    actor_kind: ActorKind,
    system_id: str,
    model_id: str | None,
    assessment: ApprovalDecision,
    generated_at: str,
) -> AutomatedReviewEvidenceV0:
    packet_v = _round_trip(FinalReviewPacketV0, packet)
    findings_v = _round_trip_tuple(AutomatedReviewFinding, findings, 20)
    if packet_v is None or findings_v is None:
        raise PublicationApprovalInputError("automated review input is incoherent")
    if (
        reviewer_id != EXPECTED_REVIEWER_ID
        or actor_kind is not ActorKind.AUTOMATED_SYSTEM
        or type(assessment) is not ApprovalDecision
    ):
        raise PublicationApprovalInputError("automated reviewer identity is invalid")
    try:
        generated_at_v = validate_utc_timestamp(generated_at)
    except (TypeError, ValueError):
        raise PublicationApprovalInputError("automated review timestamp is invalid") from None
    if generated_at_v < packet_v.prepared_at:
        raise PublicationApprovalInputError("automated review timestamp is invalid")
    values = {
        "schema_version": "afos.automated-review-evidence/v0",
        "governance_contract_version": APPROVAL_GOVERNANCE_CONTRACT_VERSION,
        "evidence_id": evidence_id,
        "actor_kind": actor_kind,
        "reviewer_id": reviewer_id,
        "system_id": system_id,
        "model_id": model_id,
        "decision": assessment,
        "generated_at": generated_at_v,
        **_packet_binding(packet_v),
        "final_review_packet_id": packet_v.packet_id,
        "final_review_packet_sha256": packet_v.packet_sha256,
        "findings": findings_v,
    }
    try:
        result = AutomatedReviewEvidenceV0(
            **values,
            evidence_sha256=automated_review_evidence_record_sha256(**values),
        )
        return AutomatedReviewEvidenceV0.model_validate_json(
            result.model_dump_json(warnings="error")
        )
    except Exception:
        raise PublicationApprovalInputError("automated review input is incoherent") from None


def build_piemonte_human_approval_attestation(
    packet: FinalReviewPacketV0,
    evidence: AutomatedReviewEvidenceV0,
    *,
    attestation_id: str,
    actor_id: str,
    actor_kind: ActorKind,
    role: GovernanceRole,
    decision: ApprovalDecision,
    attested_at: str,
    decision_record_id: str,
) -> HumanApprovalAttestationV0:
    packet_v = _round_trip(FinalReviewPacketV0, packet)
    evidence_v = _round_trip(AutomatedReviewEvidenceV0, evidence)
    if packet_v is None or evidence_v is None or not _evidence_matches(packet_v, evidence_v):
        raise PublicationApprovalInputError("human confirmation input is incoherent")
    if (
        actor_id != EXPECTED_PUBLISHER_ID
        or actor_kind is not ActorKind.HUMAN
        or role is not GovernanceRole.ACCOUNTABLE_PUBLISHER
        or type(decision) is not ApprovalDecision
    ):
        raise PublicationApprovalInputError("accountable publisher identity is invalid")
    if decision is ApprovalDecision.APPROVE and evidence_v.decision is not ApprovalDecision.APPROVE:
        raise PublicationApprovalInputError("negative automated assessment cannot be approved")
    try:
        attested_at_v = validate_utc_timestamp(attested_at)
    except (TypeError, ValueError):
        raise PublicationApprovalInputError("human attestation timestamp is invalid") from None
    if attested_at_v < max(
        packet_v.prepared_at,
        packet_v.policy_evaluated_at,
        evidence_v.generated_at,
    ):
        raise PublicationApprovalInputError("human attestation timestamp is invalid")
    values = {
        "schema_version": "afos.human-approval-attestation/v0",
        "governance_contract_version": APPROVAL_GOVERNANCE_CONTRACT_VERSION,
        "attestation_id": attestation_id,
        "actor_kind": actor_kind,
        "actor_id": actor_id,
        "role": role,
        "decision": decision,
        "attested_at": attested_at_v,
        "decision_record_id": decision_record_id,
        **_packet_binding(packet_v),
        "automated_evidence_id": evidence_v.evidence_id,
        "automated_evidence_sha256": evidence_v.evidence_sha256,
    }
    try:
        result = HumanApprovalAttestationV0(
            **values,
            attestation_sha256=human_approval_attestation_record_sha256(**values),
        )
        return HumanApprovalAttestationV0.model_validate_json(
            result.model_dump_json(warnings="error")
        )
    except Exception:
        raise PublicationApprovalInputError("human confirmation input is incoherent") from None


def evaluate_piemonte_publication_approval(
    candidate: PublicationCandidate,
    test_report: TestRunReport,
    policy: PublicationPolicyV0,
    policy_evaluation: PublicationPolicyEvaluation,
    readiness: PublicationReadinessBundleV0,
    packet: FinalReviewPacketV0,
    evidence: AutomatedReviewEvidenceV0 | None,
    human_attestation: HumanApprovalAttestationV0 | None,
    *,
    approval_record_id: str,
    recorded_at: str,
    recorded_by: str,
) -> ApprovalGovernanceOutcome:
    packet_v = _round_trip(FinalReviewPacketV0, packet)
    evidence_v = _round_trip(AutomatedReviewEvidenceV0, evidence)
    human_v = _round_trip(HumanApprovalAttestationV0, human_attestation)
    if packet_v is None or evidence_v is None or human_v is None:
        return _blocked(ApprovalGovernanceBlockingReasonCode.INPUT_HUMAN_ATTESTATION_INCOHERENT)
    try:
        rebuilt_packet = build_piemonte_final_review_packet(
            readiness,
            candidate,
            test_report,
            policy,
            policy_evaluation,
            packet_id=packet_v.packet_id,
            prepared_at=packet_v.prepared_at,
            prepared_by=packet_v.prepared_by,
        )
    except Exception:
        return _blocked(ApprovalGovernanceBlockingReasonCode.ARTIFACT_BINDING_MISMATCH)
    if rebuilt_packet != packet_v:
        return _blocked(ApprovalGovernanceBlockingReasonCode.ARTIFACT_BINDING_MISMATCH)
    if not _evidence_matches(packet_v, evidence_v) or (
        human_v.actor_id != EXPECTED_PUBLISHER_ID
        or human_v.actor_kind is not ActorKind.HUMAN
        or human_v.role is not GovernanceRole.ACCOUNTABLE_PUBLISHER
        or human_v.decision is not ApprovalDecision.APPROVE
        or evidence_v.decision is not ApprovalDecision.APPROVE
        or human_v.automated_evidence_id != evidence_v.evidence_id
        or human_v.automated_evidence_sha256 != evidence_v.evidence_sha256
        or any(getattr(human_v, key) != value for key, value in _packet_binding(packet_v).items())
    ):
        return _blocked(ApprovalGovernanceBlockingReasonCode.GOVERNANCE_PROFILE_MISMATCH)
    try:
        outcome = evaluate_approval_governance(
            candidate,
            test_report,
            policy,
            policy_evaluation,
            (human_v,),
            (evidence_v,),
            governance_profile=GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
            assurance_level=AssuranceLevel.HUMAN_CONFIRMED,
            approval_record_id=approval_record_id,
            recorded_at=recorded_at,
            recorded_by=recorded_by,
        )
    except Exception:
        return _blocked(ApprovalGovernanceBlockingReasonCode.RECORD_BUILD_FAILED)
    if (
        outcome.status is not ApprovalGovernanceOutcomeStatus.COMPLETED
        or outcome.approval_record is None
        or outcome.approval_record.status is not ApprovalRecordV1Status.APPROVED
    ):
        return ApprovalGovernanceOutcome(
            status=ApprovalGovernanceOutcomeStatus.BLOCKED,
            approval_record=None,
            blocking_findings=outcome.blocking_findings
            or (_finding(ApprovalGovernanceBlockingReasonCode.GOVERNANCE_PROFILE_MISMATCH),),
        )
    record = outcome.approval_record
    values = record.model_dump(mode="python", exclude={"approval_record_sha256"})
    values.update(
        final_review_packet_id=packet_v.packet_id,
        final_review_packet_sha256=packet_v.packet_sha256,
    )
    try:
        governed_record = ApprovalRecordV1(
            **values,
            approval_record_sha256=approval_record_v1_record_sha256(**values),
        )
        governed_record = ApprovalRecordV1.model_validate_json(
            governed_record.model_dump_json(warnings="error")
        )
    except Exception:
        return _blocked(ApprovalGovernanceBlockingReasonCode.RECORD_BUILD_FAILED)
    return ApprovalGovernanceOutcome(
        status=ApprovalGovernanceOutcomeStatus.COMPLETED,
        approval_record=governed_record,
        blocking_findings=(),
    )


def render_piemonte_human_verification_markdown(
    packet: FinalReviewPacketV0,
    evidence: AutomatedReviewEvidenceV0,
) -> str:
    packet_v = _round_trip(FinalReviewPacketV0, packet)
    evidence_v = _round_trip(AutomatedReviewEvidenceV0, evidence)
    if packet_v is None or evidence_v is None or not _evidence_matches(packet_v, evidence_v):
        raise PublicationApprovalInputError("verification rendering input is incoherent")
    esc = _markdown_escape
    findings = "None" if not evidence_v.findings else "; ".join(
        f"{esc(item.finding_id)}: {esc(item.summary)}" for item in evidence_v.findings
    )
    warnings = "None" if not packet_v.warnings else "; ".join(
        f"{esc(item.code)}: {esc(item.message)}" for item in packet_v.warnings
    )
    divergence = (
        "None detected in artifact binding."
        if evidence_v.decision is ApprovalDecision.APPROVE
        else "The automated reviewer did not recommend approval; the approval path is blocked."
    )
    rules = ", ".join(f"{esc(item.rule_id)}@{esc(item.rule_version)}" for item in packet_v.rules)
    rendered = "\n".join(
        (
            "# Piemonte publication verification",
            "",
            f"- Pack: {esc(packet_v.pack_id)} {esc(packet_v.pack_version)}",
            f"- Measure: {esc(packet_v.measure_id)} {esc(packet_v.measure_version)}",
            f"- Readiness: {esc(packet_v.readiness_status.value)}",
            f"- Governance profile: {esc(packet_v.governance_profile.value)}",
            f"- Required assurance: {esc(packet_v.required_assurance.value)}",
            f"- Automated reviewer: {esc(packet_v.automated_reviewer_id)}",
            f"- Responsible human: {esc(packet_v.accountable_publisher_id)} "
            f"({esc(packet_v.accountable_publisher_role.value)})",
            f"- Rules: {rules}",
            f"- Tests: {packet_v.passed_case_count}/{packet_v.declared_case_count} passed; "
            f"{packet_v.failed_case_count} failed; {packet_v.blocked_case_count} blocked",
            f"- Coverage: direct {packet_v.direct_coverage_basis_points / 100:.2f}%; "
            f"execution {packet_v.execution_coverage_basis_points / 100:.2f}%",
            f"- Warnings: {warnings}",
            f"- Automated assessment: {esc(evidence_v.decision.value)}",
            f"- Automated findings: {findings}",
            f"- Divergences: {esc(divergence)}",
            f"- Pack semantic SHA-256: {packet_v.pack_semantic_sha256}",
            f"- Candidate SHA-256: {packet_v.candidate_sha256}",
            f"- Test report SHA-256: {packet_v.test_report_sha256}",
            f"- Policy evaluation SHA-256: {packet_v.policy_evaluation_sha256}",
            f"- Packet SHA-256: {packet_v.packet_sha256}",
            f"- Automated evidence SHA-256: {evidence_v.evidence_sha256}",
            "",
            "An explicit decision confirms the bound candidate, test report, policy evaluation, "
            "review packet, and reviewed automated evidence. No human confirmation is recorded "
            "by this rendering.",
            "",
        )
    )
    if len(rendered.encode("utf-8", errors="strict")) > MAX_RENDERED_MARKDOWN_BYTES:
        raise PublicationApprovalInputError("verification rendering exceeds the byte limit")
    return rendered


def _packet_binding(packet: FinalReviewPacketV0) -> dict[str, object]:
    return {
        "candidate_id": packet.candidate_id,
        "candidate_sha256": packet.candidate_sha256,
        "test_run_id": packet.test_run_id,
        "test_report_sha256": packet.test_report_sha256,
        "policy_id": packet.policy_id,
        "policy_version": packet.policy_version,
        "policy_sha256": packet.policy_sha256,
        "policy_evaluation_id": packet.policy_evaluation_id,
        "policy_evaluation_sha256": packet.policy_evaluation_sha256,
    }


def _evidence_matches(packet: FinalReviewPacketV0, evidence: AutomatedReviewEvidenceV0) -> bool:
    return (
        evidence.reviewer_id == EXPECTED_REVIEWER_ID
        and evidence.actor_kind is ActorKind.AUTOMATED_SYSTEM
        and evidence.final_review_packet_id == packet.packet_id
        and evidence.final_review_packet_sha256 == packet.packet_sha256
        and all(getattr(evidence, key) == value for key, value in _packet_binding(packet).items())
    )


def _round_trip(model_type, value):
    try:
        if type(value) is not model_type:
            raise TypeError
        return model_type.model_validate_json(value.model_dump_json(warnings="error"))
    except Exception:
        return None


def _round_trip_tuple(model_type, values, maximum):
    try:
        if type(values) is not tuple or len(values) > maximum:
            raise TypeError
        result = tuple(_round_trip(model_type, item) for item in values)
        if any(item is None for item in result):
            raise TypeError
        return result
    except Exception:
        return None


def _required(value):
    if value is None:
        raise PublicationApprovalInputError("required readiness value is absent")
    return value


def _finding(code: ApprovalGovernanceBlockingReasonCode) -> ApprovalGovernanceBlockingFinding:
    return ApprovalGovernanceBlockingFinding(reason_code=code, message=BLOCKING_MESSAGES[code])


def _blocked(code: ApprovalGovernanceBlockingReasonCode) -> ApprovalGovernanceOutcome:
    return ApprovalGovernanceOutcome(
        status=ApprovalGovernanceOutcomeStatus.BLOCKED,
        approval_record=None,
        blocking_findings=(_finding(code),),
    )


def _markdown_escape(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("<", "&lt;").replace(">", "&gt;")
    for character in "`*_{}[]()#+-.!|":
        escaped = escaped.replace(character, f"\\{character}")
    return escaped
