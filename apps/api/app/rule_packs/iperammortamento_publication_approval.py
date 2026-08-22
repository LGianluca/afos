from __future__ import annotations

import hmac
import re
from enum import StrEnum
from typing import Literal, NoReturn

from pydantic import Field, model_validator

from app.models.approval import ApprovalDecision
from app.models.approval_governance import (
    ActorKind,
    ApprovalGovernanceOutcome,
    ApprovalGovernanceOutcomeStatus,
    ApprovalRecordV1,
    ApprovalRecordV1Status,
    AssuranceLevel,
    AutomatedReviewEvidenceV0,
    GovernanceModel,
    GovernanceProfile,
    GovernanceRole,
    HumanApprovalAttestationV0,
)
from app.models.publication_policy import PublicationPolicyDecision
from app.models.rule_pack_test import validate_utc_timestamp
from app.rule_packs.approval_governance import evaluate_approval_governance
from app.rule_packs.approval_governance_hashes import approval_record_v1_record_sha256
from app.rule_packs.candidate_hashes import domain_sha256
from app.rule_packs.iperammortamento_final_review_packet import (
    EXPECTED_ACCOUNTABLE_PUBLISHER_ID,
    EXPECTED_AUTOMATED_REVIEWER_ID,
    IperammortamentoFinalReviewPacketV0,
    validate_iperammortamento_final_review_packet,
)
from app.rule_packs.iperammortamento_runner import (
    IperammortamentoRunnerEnvelope,
    validate_iperammortamento_runner_envelope,
)

APPROVAL_SCHEMA_VERSION = "afos.iperammortamento-publication-approval-outcome/v1"
APPROVAL_CONTRACT_VERSION = "afos.iperammortamento-publication-approval/v1"
APPROVAL_ARTIFACT_TYPE = "iperammortamento-publication-approval-outcome"
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _compare_digest_guarded(
    *,
    phase: str,
    guard: str,
    digest_kind: str,
    actual: str,
    expected: str,
    reason_code: object = None,
) -> bool:
    del phase, guard, digest_kind, reason_code
    return hmac.compare_digest(actual, expected)


class IperammortamentoPublicationApprovalReasonCode(StrEnum):
    INPUT_WRAPPER_INCOHERENT = "INPUT_WRAPPER_INCOHERENT"
    PACKET_INCOHERENT = "PACKET_INCOHERENT"
    PACKET_FINGERPRINT_MISMATCH = "PACKET_FINGERPRINT_MISMATCH"
    RUNNER_ENVELOPE_INCOHERENT = "RUNNER_ENVELOPE_INCOHERENT"
    UPSTREAM_BINDING_MISMATCH = "UPSTREAM_BINDING_MISMATCH"
    AUTOMATED_EVIDENCE_IDENTITY_MISMATCH = "AUTOMATED_EVIDENCE_IDENTITY_MISMATCH"
    AUTOMATED_EVIDENCE_FINDINGS_INVALID = "AUTOMATED_EVIDENCE_FINDINGS_INVALID"
    AUTOMATED_EVIDENCE_PACKET_MISMATCH = "AUTOMATED_EVIDENCE_PACKET_MISMATCH"
    AUTOMATED_EVIDENCE_FINGERPRINT_MISMATCH = "AUTOMATED_EVIDENCE_FINGERPRINT_MISMATCH"
    HUMAN_ACTOR_MISMATCH = "HUMAN_ACTOR_MISMATCH"
    HUMAN_ATTESTATION_PACKET_MISMATCH = "HUMAN_ATTESTATION_PACKET_MISMATCH"
    HUMAN_ATTESTATION_EVIDENCE_MISMATCH = "HUMAN_ATTESTATION_EVIDENCE_MISMATCH"
    HUMAN_ATTESTATION_FINGERPRINT_MISMATCH = "HUMAN_ATTESTATION_FINGERPRINT_MISMATCH"
    DECISION_MISMATCH = "DECISION_MISMATCH"
    TIMESTAMP_ORDER_INVALID = "TIMESTAMP_ORDER_INVALID"
    RECORD_METADATA_INVALID = "RECORD_METADATA_INVALID"
    APPROVAL_GOVERNANCE_BLOCKED = "APPROVAL_GOVERNANCE_BLOCKED"
    APPROVAL_RECORD_INCOHERENT = "APPROVAL_RECORD_INCOHERENT"
    APPROVAL_OUTCOME_BUILD_FAILED = "APPROVAL_OUTCOME_BUILD_FAILED"


class IperammortamentoPublicationApprovalError(ValueError):
    def __init__(self, code: IperammortamentoPublicationApprovalReasonCode) -> None:
        self.code = code
        self.safe_message = code.value.lower().replace("_", " ")
        super().__init__(self.safe_message)


class IperammortamentoPublicationApprovalInputV1(GovernanceModel):
    packet: IperammortamentoFinalReviewPacketV0
    runner_envelope: IperammortamentoRunnerEnvelope
    automated_review_evidence: AutomatedReviewEvidenceV0
    human_attestation: HumanApprovalAttestationV0

    @model_validator(mode="after")
    def validate_exact_artifact_types(self) -> IperammortamentoPublicationApprovalInputV1:
        if (
            type(self.packet) is not IperammortamentoFinalReviewPacketV0
            or type(self.runner_envelope) is not IperammortamentoRunnerEnvelope
            or type(self.automated_review_evidence) is not AutomatedReviewEvidenceV0
            or type(self.human_attestation) is not HumanApprovalAttestationV0
        ):
            raise ValueError("approval input artifact types are invalid")
        return self


class IperammortamentoPublicationApprovalOutcomeV1(GovernanceModel):
    schema_version: Literal[APPROVAL_SCHEMA_VERSION] = APPROVAL_SCHEMA_VERSION
    contract_version: Literal[APPROVAL_CONTRACT_VERSION] = APPROVAL_CONTRACT_VERSION
    packet: IperammortamentoFinalReviewPacketV0
    runner_envelope: IperammortamentoRunnerEnvelope
    automated_review_evidence: AutomatedReviewEvidenceV0
    human_attestation: HumanApprovalAttestationV0
    decision: ApprovalDecision
    approval_governance_outcome: ApprovalGovernanceOutcome
    outcome_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_outcome(self) -> IperammortamentoPublicationApprovalOutcomeV1:
        try:
            packet = validate_iperammortamento_final_review_packet(self.packet)
            runner = validate_iperammortamento_runner_envelope(
                self.runner_envelope,
                expected_run_id=packet.readiness_outcome.run_id,
                expected_executed_at=self.runner_envelope.test_report.executed_at,
                expected_executed_by=self.runner_envelope.test_report.executed_by,
            )
            _validate_upstream_binding(packet, runner)
            if self.automated_review_evidence.model_id is None:
                raise ValueError
            _validate_evidence(
                packet,
                self.automated_review_evidence,
                expected_sha256=self.automated_review_evidence.evidence_sha256,
                expected_system_id=self.automated_review_evidence.system_id,
                expected_model_id=self.automated_review_evidence.model_id,
            )
            _validate_human(
                packet,
                self.automated_review_evidence,
                self.human_attestation,
                expected_sha256=self.human_attestation.attestation_sha256,
            )
        except Exception:
            raise ValueError("approval outcome upstream binding is invalid") from None
        generic = self.approval_governance_outcome
        record = generic.approval_record
        if (
            generic.status is not ApprovalGovernanceOutcomeStatus.COMPLETED
            or generic.blocking_findings
            or record is None
            or self.decision is not self.human_attestation.decision
        ):
            raise ValueError("approval outcome composition is invalid")
        expected_status = (
            ApprovalRecordV1Status.APPROVED
            if self.decision is ApprovalDecision.APPROVE
            else ApprovalRecordV1Status.NOT_APPROVED
        )
        if record.status is not expected_status:
            raise ValueError("approval outcome decision is invalid")
        try:
            _validate_record(
                record,
                packet=self.packet,
                evidence=self.automated_review_evidence,
                human=self.human_attestation,
                decision=self.decision,
                approval_record_id=record.approval_record_id,
                recorded_at=record.recorded_at,
                recorded_by=record.recorded_by,
                packet_bound=self.decision is ApprovalDecision.APPROVE,
                reason_code=IperammortamentoPublicationApprovalReasonCode.APPROVAL_OUTCOME_BUILD_FAILED,
            )
        except IperammortamentoPublicationApprovalError:
            raise ValueError("approval outcome record binding is invalid") from None
        if not (
            self.packet.readiness_outcome.evaluated_at
            <= self.packet.prepared_at
            <= self.automated_review_evidence.generated_at
            <= self.human_attestation.attested_at
            <= record.recorded_at
        ):
            raise ValueError("approval outcome timestamp order is invalid")
        if not _compare_digest_guarded(
            phase="outcome_integrity",
            guard="outcome_sha256",
            digest_kind="outcome",
            actual=approval_outcome_sha256(self),
            expected=self.outcome_sha256,
            reason_code=IperammortamentoPublicationApprovalReasonCode.APPROVAL_OUTCOME_BUILD_FAILED,
        ):
            raise ValueError("approval outcome hash mismatch")
        return self


def approval_outcome_projection(**values: object) -> dict[str, object]:
    return {
        key: values[key]
        for key in (
            "schema_version",
            "contract_version",
            "packet",
            "runner_envelope",
            "automated_review_evidence",
            "human_attestation",
            "decision",
            "approval_governance_outcome",
        )
    }


def approval_outcome_record_sha256(**values: object) -> str:
    return domain_sha256(
        artifact_type=APPROVAL_ARTIFACT_TYPE,
        schema_version=APPROVAL_SCHEMA_VERSION,
        payload=approval_outcome_projection(**values),
    )


def approval_outcome_sha256(
    value: IperammortamentoPublicationApprovalOutcomeV1,
) -> str:
    return approval_outcome_record_sha256(
        **value.model_dump(mode="python", exclude={"outcome_sha256"}, warnings="error")
    )


def evaluate_iperammortamento_publication_approval(
    value: IperammortamentoPublicationApprovalInputV1,
    *,
    presented_packet_sha256: str,
    expected_automated_evidence_sha256: str,
    expected_human_attestation_sha256: str,
    expected_decision: ApprovalDecision,
    expected_automated_system_id: str,
    expected_model_id: str,
    approval_record_id: str,
    recorded_at: str,
    recorded_by: str,
) -> IperammortamentoPublicationApprovalOutcomeV1:
    """Record one externally reviewed PR45 packet; never publish or persist."""
    wrapper = _round_trip(
        IperammortamentoPublicationApprovalInputV1,
        value,
        IperammortamentoPublicationApprovalReasonCode.INPUT_WRAPPER_INCOHERENT,
    )
    _validate_expected_inputs(
        presented_packet_sha256=presented_packet_sha256,
        expected_automated_evidence_sha256=expected_automated_evidence_sha256,
        expected_human_attestation_sha256=expected_human_attestation_sha256,
        expected_decision=expected_decision,
        expected_automated_system_id=expected_automated_system_id,
        expected_model_id=expected_model_id,
        approval_record_id=approval_record_id,
        recorded_at=recorded_at,
        recorded_by=recorded_by,
    )
    try:
        packet = validate_iperammortamento_final_review_packet(wrapper.packet)
    except Exception:
        _raise(IperammortamentoPublicationApprovalReasonCode.PACKET_INCOHERENT)
    if not _compare_digest_guarded(
        phase="packet_binding",
        guard="packet_sha256_presented",
        digest_kind="packet",
        actual=packet.packet_sha256,
        expected=presented_packet_sha256,
        reason_code=IperammortamentoPublicationApprovalReasonCode.PACKET_FINGERPRINT_MISMATCH,
    ):
        _raise(IperammortamentoPublicationApprovalReasonCode.PACKET_FINGERPRINT_MISMATCH)
    supplied_runner = wrapper.runner_envelope
    try:
        runner = validate_iperammortamento_runner_envelope(
            supplied_runner,
            expected_run_id=packet.readiness_outcome.run_id,
            expected_executed_at=supplied_runner.test_report.executed_at,
            expected_executed_by=supplied_runner.test_report.executed_by,
        )
    except Exception:
        _raise(IperammortamentoPublicationApprovalReasonCode.RUNNER_ENVELOPE_INCOHERENT)
    _validate_upstream_binding(packet, runner)

    evidence = wrapper.automated_review_evidence
    _validate_evidence(
        packet,
        evidence,
        expected_sha256=expected_automated_evidence_sha256,
        expected_system_id=expected_automated_system_id,
        expected_model_id=expected_model_id,
    )
    human = wrapper.human_attestation
    _validate_human(
        packet,
        evidence,
        human,
        expected_sha256=expected_human_attestation_sha256,
    )
    if human.decision is not expected_decision:
        _raise(IperammortamentoPublicationApprovalReasonCode.DECISION_MISMATCH)
    if evidence.decision is ApprovalDecision.REJECT and human.decision is ApprovalDecision.APPROVE:
        _raise(IperammortamentoPublicationApprovalReasonCode.DECISION_MISMATCH)
    if not (
        packet.readiness_outcome.evaluated_at
        <= packet.prepared_at
        <= evidence.generated_at
        <= human.attested_at
        <= recorded_at
    ):
        _raise(IperammortamentoPublicationApprovalReasonCode.TIMESTAMP_ORDER_INVALID)

    evaluation = packet.readiness_outcome.publication_policy_outcome.evaluation
    if evaluation is None:
        _raise(IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH)
    try:
        supplied_outcome: object = evaluate_approval_governance(
            runner.candidate,
            runner.test_report,
            evaluation.policy,
            evaluation,
            (human,),
            (evidence,),
            governance_profile=GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
            assurance_level=AssuranceLevel.HUMAN_CONFIRMED,
            approval_record_id=approval_record_id,
            recorded_at=recorded_at,
            recorded_by=recorded_by,
        )
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception:
        _raise(IperammortamentoPublicationApprovalReasonCode.APPROVAL_GOVERNANCE_BLOCKED)
    generic = _round_trip(
        ApprovalGovernanceOutcome,
        supplied_outcome,
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_RECORD_INCOHERENT,
    )
    if (
        generic.status is not ApprovalGovernanceOutcomeStatus.COMPLETED
        or generic.approval_record is None
    ):
        _raise(IperammortamentoPublicationApprovalReasonCode.APPROVAL_GOVERNANCE_BLOCKED)
    record = _validate_record(
        generic.approval_record,
        packet=packet,
        evidence=evidence,
        human=human,
        decision=expected_decision,
        approval_record_id=approval_record_id,
        recorded_at=recorded_at,
        recorded_by=recorded_by,
    )
    if expected_decision is ApprovalDecision.APPROVE:
        record = _bind_approved_record_to_packet(record, packet)
    governed = ApprovalGovernanceOutcome(
        status=ApprovalGovernanceOutcomeStatus.COMPLETED,
        approval_record=record,
        blocking_findings=(),
    )
    values = {
        "schema_version": APPROVAL_SCHEMA_VERSION,
        "contract_version": APPROVAL_CONTRACT_VERSION,
        "packet": packet,
        "runner_envelope": runner,
        "automated_review_evidence": evidence,
        "human_attestation": human,
        "decision": expected_decision,
        "approval_governance_outcome": governed,
    }
    try:
        outcome = IperammortamentoPublicationApprovalOutcomeV1(
            **values,
            outcome_sha256=approval_outcome_record_sha256(**values),
        )
        rebuilt = IperammortamentoPublicationApprovalOutcomeV1.model_validate_json(
            outcome.model_dump_json(warnings="error")
        )
        return rebuilt
    except Exception:
        _raise(IperammortamentoPublicationApprovalReasonCode.APPROVAL_OUTCOME_BUILD_FAILED)


def _validate_expected_inputs(**values: object) -> None:
    for key in (
        "presented_packet_sha256",
        "expected_automated_evidence_sha256",
        "expected_human_attestation_sha256",
    ):
        value = values[key]
        if type(value) is not str or SHA256_RE.fullmatch(value) is None:
            _raise(IperammortamentoPublicationApprovalReasonCode.RECORD_METADATA_INVALID)
    if type(values["expected_decision"]) is not ApprovalDecision:
        _raise(IperammortamentoPublicationApprovalReasonCode.DECISION_MISMATCH)
    for key in (
        "expected_automated_system_id",
        "expected_model_id",
        "approval_record_id",
        "recorded_by",
    ):
        value = values[key]
        if type(value) is not str or IDENTIFIER_RE.fullmatch(value) is None:
            _raise(IperammortamentoPublicationApprovalReasonCode.RECORD_METADATA_INVALID)
    try:
        validate_utc_timestamp(values["recorded_at"])
    except (TypeError, ValueError):
        _raise(IperammortamentoPublicationApprovalReasonCode.RECORD_METADATA_INVALID)
    if values["recorded_by"] != EXPECTED_ACCOUNTABLE_PUBLISHER_ID:
        _raise(IperammortamentoPublicationApprovalReasonCode.RECORD_METADATA_INVALID)


def _validate_upstream_binding(
    packet: IperammortamentoFinalReviewPacketV0,
    runner: IperammortamentoRunnerEnvelope,
) -> None:
    candidate = runner.candidate
    report = runner.test_report
    readiness = packet.readiness_outcome
    if (
        candidate.candidate_id,
        report.run_id,
        candidate.pack_id,
        candidate.pack_version,
        candidate.measure_id,
        candidate.measure_version,
    ) != (
        readiness.candidate_id,
        readiness.run_id,
        packet.pack_id,
        packet.pack_version,
        packet.measure_id,
        packet.measure_version,
    ):
        _raise(IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH)
    if not _compare_digest_guarded(
        phase="upstream_binding",
        guard="runner_report_sha256_packet",
        digest_kind="test_report",
        actual=report.test_report_sha256,
        expected=packet.test_report_sha256,
        reason_code=IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH,
    ):
        _raise(IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH)


def _approval_binding(packet: IperammortamentoFinalReviewPacketV0) -> dict[str, str]:
    evaluation = packet.readiness_outcome.publication_policy_outcome.evaluation
    if evaluation is None:
        _raise(IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH)
    return {
        "candidate_id": packet.readiness_outcome.candidate_id,
        "candidate_sha256": packet.candidate_sha256,
        "test_run_id": packet.readiness_outcome.run_id,
        "test_report_sha256": packet.test_report_sha256,
        "policy_id": evaluation.policy.policy_id,
        "policy_version": evaluation.policy.policy_version,
        "policy_sha256": packet.policy_sha256,
        "policy_evaluation_id": evaluation.evaluation_id,
        "policy_evaluation_sha256": packet.policy_evaluation_sha256,
    }


def _ordinary_artifact_binding_matches(item: object, expected: dict[str, str]) -> bool:
    return (
        item.candidate_id == expected["candidate_id"]
        and item.test_run_id == expected["test_run_id"]
        and item.policy_id == expected["policy_id"]
        and item.policy_version == expected["policy_version"]
        and item.policy_evaluation_id == expected["policy_evaluation_id"]
    )


def _validate_evidence_artifact_binding(
    evidence: AutomatedReviewEvidenceV0,
    expected: dict[str, str],
) -> None:
    if not _ordinary_artifact_binding_matches(evidence, expected):
        _raise(IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH)
    if not _compare_digest_guarded(
        phase="evidence_artifact_binding",
        guard="evidence_candidate_sha256",
        digest_kind="candidate",
        actual=evidence.candidate_sha256,
        expected=expected["candidate_sha256"],
        reason_code=IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH,
    ):
        _raise(IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH)
    if not _compare_digest_guarded(
        phase="evidence_artifact_binding",
        guard="evidence_report_sha256",
        digest_kind="test_report",
        actual=evidence.test_report_sha256,
        expected=expected["test_report_sha256"],
        reason_code=IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH,
    ):
        _raise(IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH)
    if not _compare_digest_guarded(
        phase="evidence_artifact_binding",
        guard="evidence_policy_sha256",
        digest_kind="policy",
        actual=evidence.policy_sha256,
        expected=expected["policy_sha256"],
        reason_code=IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH,
    ):
        _raise(IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH)
    if not _compare_digest_guarded(
        phase="evidence_artifact_binding",
        guard="evidence_policy_evaluation_sha256",
        digest_kind="policy_evaluation",
        actual=evidence.policy_evaluation_sha256,
        expected=expected["policy_evaluation_sha256"],
        reason_code=IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH,
    ):
        _raise(IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH)


def _validate_human_artifact_binding(
    human: HumanApprovalAttestationV0,
    expected: dict[str, str],
    *,
    reason_code: IperammortamentoPublicationApprovalReasonCode,
) -> None:
    if not _ordinary_artifact_binding_matches(human, expected):
        _raise(reason_code)
    if not _compare_digest_guarded(
        phase="human_artifact_binding",
        guard="human_candidate_sha256",
        digest_kind="candidate",
        actual=human.candidate_sha256,
        expected=expected["candidate_sha256"],
        reason_code=reason_code,
    ):
        _raise(reason_code)
    if not _compare_digest_guarded(
        phase="human_artifact_binding",
        guard="human_report_sha256",
        digest_kind="test_report",
        actual=human.test_report_sha256,
        expected=expected["test_report_sha256"],
        reason_code=reason_code,
    ):
        _raise(reason_code)
    if not _compare_digest_guarded(
        phase="human_artifact_binding",
        guard="human_policy_sha256",
        digest_kind="policy",
        actual=human.policy_sha256,
        expected=expected["policy_sha256"],
        reason_code=reason_code,
    ):
        _raise(reason_code)
    if not _compare_digest_guarded(
        phase="human_artifact_binding",
        guard="human_policy_evaluation_sha256",
        digest_kind="policy_evaluation",
        actual=human.policy_evaluation_sha256,
        expected=expected["policy_evaluation_sha256"],
        reason_code=reason_code,
    ):
        _raise(reason_code)


def _validate_record_artifact_binding(
    record: ApprovalRecordV1,
    expected: dict[str, str],
    *,
    reason_code: IperammortamentoPublicationApprovalReasonCode,
) -> None:
    if not _ordinary_artifact_binding_matches(record, expected):
        _raise(reason_code)
    if not _compare_digest_guarded(
        phase="record_artifact_binding",
        guard="record_candidate_sha256",
        digest_kind="candidate",
        actual=record.candidate_sha256,
        expected=expected["candidate_sha256"],
        reason_code=reason_code,
    ):
        _raise(reason_code)
    if not _compare_digest_guarded(
        phase="record_artifact_binding",
        guard="record_report_sha256",
        digest_kind="test_report",
        actual=record.test_report_sha256,
        expected=expected["test_report_sha256"],
        reason_code=reason_code,
    ):
        _raise(reason_code)
    if not _compare_digest_guarded(
        phase="record_artifact_binding",
        guard="record_policy_sha256",
        digest_kind="policy",
        actual=record.policy_sha256,
        expected=expected["policy_sha256"],
        reason_code=reason_code,
    ):
        _raise(reason_code)
    if not _compare_digest_guarded(
        phase="record_artifact_binding",
        guard="record_policy_evaluation_sha256",
        digest_kind="policy_evaluation",
        actual=record.policy_evaluation_sha256,
        expected=expected["policy_evaluation_sha256"],
        reason_code=reason_code,
    ):
        _raise(reason_code)


def _validate_record_evidence(
    actual: AutomatedReviewEvidenceV0,
    expected: AutomatedReviewEvidenceV0,
    reason_code: IperammortamentoPublicationApprovalReasonCode,
) -> None:
    if actual.evidence_id != expected.evidence_id:
        _raise(reason_code)
    if not _compare_digest_guarded(
        phase="record_evidence_binding",
        guard="record_evidence_sha256",
        digest_kind="evidence",
        actual=actual.evidence_sha256,
        expected=expected.evidence_sha256,
        reason_code=reason_code,
    ):
        _raise(reason_code)


def _validate_record_human(
    actual: HumanApprovalAttestationV0,
    expected: HumanApprovalAttestationV0,
    reason_code: IperammortamentoPublicationApprovalReasonCode,
) -> None:
    if actual.attestation_id != expected.attestation_id:
        _raise(reason_code)
    if not _compare_digest_guarded(
        phase="record_human_binding",
        guard="record_human_attestation_sha256",
        digest_kind="attestation",
        actual=actual.attestation_sha256,
        expected=expected.attestation_sha256,
        reason_code=reason_code,
    ):
        _raise(reason_code)


def _validate_evidence(
    packet: IperammortamentoFinalReviewPacketV0,
    evidence: AutomatedReviewEvidenceV0,
    *,
    expected_sha256: str,
    expected_system_id: str,
    expected_model_id: str,
) -> None:
    if (
        evidence.actor_kind is not ActorKind.AUTOMATED_SYSTEM
        or evidence.reviewer_id != EXPECTED_AUTOMATED_REVIEWER_ID
        or evidence.system_id != expected_system_id
        or evidence.model_id is None
        or evidence.model_id != expected_model_id
    ):
        _raise(IperammortamentoPublicationApprovalReasonCode.AUTOMATED_EVIDENCE_IDENTITY_MISMATCH)
    if evidence.decision is ApprovalDecision.REJECT and not evidence.findings:
        _raise(IperammortamentoPublicationApprovalReasonCode.AUTOMATED_EVIDENCE_FINDINGS_INVALID)
    if evidence.final_review_packet_id != packet.packet_id or (
        evidence.final_review_packet_sha256 is None
        or not _compare_digest_guarded(
            phase="evidence_packet_binding",
            guard="evidence_packet_sha256",
            digest_kind="packet",
            actual=evidence.final_review_packet_sha256,
            expected=packet.packet_sha256,
            reason_code=IperammortamentoPublicationApprovalReasonCode.AUTOMATED_EVIDENCE_PACKET_MISMATCH,
        )
    ):
        _raise(IperammortamentoPublicationApprovalReasonCode.AUTOMATED_EVIDENCE_PACKET_MISMATCH)
    _validate_evidence_artifact_binding(evidence, _approval_binding(packet))
    if not _compare_digest_guarded(
        phase="evidence_expected",
        guard="evidence_sha256_expected",
        digest_kind="evidence",
        actual=evidence.evidence_sha256,
        expected=expected_sha256,
        reason_code=IperammortamentoPublicationApprovalReasonCode.AUTOMATED_EVIDENCE_FINGERPRINT_MISMATCH,
    ):
        _raise(
            IperammortamentoPublicationApprovalReasonCode.AUTOMATED_EVIDENCE_FINGERPRINT_MISMATCH
        )


def _validate_human(
    packet: IperammortamentoFinalReviewPacketV0,
    evidence: AutomatedReviewEvidenceV0,
    human: HumanApprovalAttestationV0,
    *,
    expected_sha256: str,
) -> None:
    if (
        human.actor_kind is not ActorKind.HUMAN
        or human.actor_id != EXPECTED_ACCOUNTABLE_PUBLISHER_ID
        or human.role is not GovernanceRole.ACCOUNTABLE_PUBLISHER
    ):
        _raise(IperammortamentoPublicationApprovalReasonCode.HUMAN_ACTOR_MISMATCH)
    _validate_human_artifact_binding(
        human,
        _approval_binding(packet),
        reason_code=(
            IperammortamentoPublicationApprovalReasonCode.HUMAN_ATTESTATION_PACKET_MISMATCH
        ),
    )
    if human.automated_evidence_id != evidence.evidence_id or (
        human.automated_evidence_sha256 is None
        or not _compare_digest_guarded(
            phase="human_evidence_binding",
            guard="human_evidence_sha256",
            digest_kind="evidence",
            actual=human.automated_evidence_sha256,
            expected=evidence.evidence_sha256,
            reason_code=IperammortamentoPublicationApprovalReasonCode.HUMAN_ATTESTATION_EVIDENCE_MISMATCH,
        )
    ):
        _raise(IperammortamentoPublicationApprovalReasonCode.HUMAN_ATTESTATION_EVIDENCE_MISMATCH)
    if not _compare_digest_guarded(
        phase="human_expected",
        guard="human_attestation_sha256_expected",
        digest_kind="attestation",
        actual=human.attestation_sha256,
        expected=expected_sha256,
        reason_code=IperammortamentoPublicationApprovalReasonCode.HUMAN_ATTESTATION_FINGERPRINT_MISMATCH,
    ):
        _raise(IperammortamentoPublicationApprovalReasonCode.HUMAN_ATTESTATION_FINGERPRINT_MISMATCH)


def _validate_record(
    record: ApprovalRecordV1,
    *,
    packet: IperammortamentoFinalReviewPacketV0,
    evidence: AutomatedReviewEvidenceV0,
    human: HumanApprovalAttestationV0,
    decision: ApprovalDecision,
    approval_record_id: str,
    recorded_at: str,
    recorded_by: str,
    packet_bound: bool = False,
    reason_code: IperammortamentoPublicationApprovalReasonCode = (
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_RECORD_INCOHERENT
    ),
) -> ApprovalRecordV1:
    record = _round_trip(
        ApprovalRecordV1,
        record,
        reason_code,
    )
    expected_status = (
        ApprovalRecordV1Status.APPROVED
        if decision is ApprovalDecision.APPROVE
        else ApprovalRecordV1Status.NOT_APPROVED
    )
    evaluation = packet.readiness_outcome.publication_policy_outcome.evaluation
    expected_packet_id = packet.packet_id if packet_bound else None
    if (
        evaluation is None
        or record.approval_record_id != approval_record_id
        or record.recorded_at != recorded_at
        or record.recorded_by != recorded_by
        or record.governance_profile is not GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER
        or record.assurance_level is not AssuranceLevel.HUMAN_CONFIRMED
        or record.status is not expected_status
        or record.policy_evaluation_decision is not PublicationPolicyDecision.SATISFIED
        or record.human_attestation_count != 1
        or record.automated_review_evidence_count != 1
        or len(record.human_attestations) != 1
        or len(record.automated_review_evidence) != 1
        or record.human_roles != (GovernanceRole.ACCOUNTABLE_PUBLISHER,)
        or record.final_review_packet_id != expected_packet_id
        or (record.final_review_packet_sha256 is None) is packet_bound
    ):
        _raise(reason_code)
    _validate_record_artifact_binding(
        record,
        _approval_binding(packet),
        reason_code=reason_code,
    )
    if packet_bound and not _compare_digest_guarded(
        phase="record_packet_binding",
        guard="record_packet_sha256",
        digest_kind="packet",
        actual=record.final_review_packet_sha256,
        expected=packet.packet_sha256,
        reason_code=reason_code,
    ):
        _raise(reason_code)
    _validate_record_evidence(record.automated_review_evidence[0], evidence, reason_code)
    _validate_record_human(record.human_attestations[0], human, reason_code)
    return record


def _bind_approved_record_to_packet(
    record: ApprovalRecordV1,
    packet: IperammortamentoFinalReviewPacketV0,
) -> ApprovalRecordV1:
    values = record.model_dump(mode="python", exclude={"approval_record_sha256"}, warnings="error")
    values.update(
        final_review_packet_id=packet.packet_id,
        final_review_packet_sha256=packet.packet_sha256,
    )
    try:
        governed = ApprovalRecordV1(
            **values,
            approval_record_sha256=approval_record_v1_record_sha256(**values),
        )
        return ApprovalRecordV1.model_validate_json(governed.model_dump_json(warnings="error"))
    except Exception:
        _raise(IperammortamentoPublicationApprovalReasonCode.APPROVAL_RECORD_INCOHERENT)


def _round_trip(model_type, value, code):
    if type(value) is not model_type:
        _raise(code)
    if model_type is IperammortamentoPublicationApprovalInputV1:
        try:
            value.validate_exact_artifact_types()
        except Exception:
            _raise(code)
    try:
        rebuilt = model_type.model_validate_json(value.model_dump_json(warnings="error"))
    except Exception:
        _raise(code)
    return rebuilt


def _raise(code: IperammortamentoPublicationApprovalReasonCode) -> NoReturn:
    raise IperammortamentoPublicationApprovalError(code) from None
