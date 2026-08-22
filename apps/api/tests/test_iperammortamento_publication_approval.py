from __future__ import annotations

import ast
import codecs
import hashlib
import inspect
import io
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest
from pydantic import ValidationError
from test_iperammortamento_final_review_packet import PACK_ROOT

import app.api.rule_packs.approval_governance as generic_approval_module
import app.api.rule_packs.iperammortamento_final_review_packet as packet_module
import app.api.rule_packs.iperammortamento_publication_approval as approval_module
import app.api.rule_packs.iperammortamento_publication_approval_cli as approval_cli
import app.api.rule_packs.iperammortamento_runner as runner_module
from app.models.approval import ApprovalDecision
from app.models.approval_governance import (
    APPROVAL_GOVERNANCE_CONTRACT_VERSION,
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
from app.models.candidate import CandidatePreparationOutcome
from app.api.rule_packs.approval_governance_hashes import (
    approval_record_v1_record_sha256,
    automated_review_evidence_record_sha256,
    human_approval_attestation_record_sha256,
)
from app.api.rule_packs.candidate import load_declared_candidate_documents
from app.api.rule_packs.candidate_hashes import candidate_record_sha256 as _candidate_record_sha256
from app.api.rule_packs.canonical import canonicalize_semantic_projection
from app.api.rule_packs.iperammortamento_candidate_snapshot import (
    build_iperammortamento_candidate_snapshot,
)
from app.api.rule_packs.iperammortamento_final_review_packet import (
    EXPECTED_ACCOUNTABLE_PUBLISHER_ID,
    EXPECTED_ARTIFACT_SET_SHA256,
    EXPECTED_AUTOMATED_REVIEWER_ID,
    EXPECTED_CANDIDATE_SHA256,
    EXPECTED_EVALUATION_SHA256,
    EXPECTED_EXECUTION_VECTOR_SHA256,
    EXPECTED_PACKET_SHA256,
    EXPECTED_POLICY_SHA256,
    EXPECTED_READINESS_SHA256,
    EXPECTED_TEST_REPORT_SHA256,
    IperammortamentoFinalReviewPacketError,
    IperammortamentoFinalReviewPacketV0,
    IperammortamentoFinalReviewReasonCode,
    build_iperammortamento_final_review_packet,
    validate_iperammortamento_final_review_packet,
)
from app.api.rule_packs.iperammortamento_publication_approval import (
    APPROVAL_ARTIFACT_TYPE,
    APPROVAL_SCHEMA_VERSION,
    IperammortamentoPublicationApprovalError,
    IperammortamentoPublicationApprovalInputV1,
    IperammortamentoPublicationApprovalOutcomeV1,
    IperammortamentoPublicationApprovalReasonCode,
    approval_outcome_projection,
    evaluate_iperammortamento_publication_approval,
)
from app.api.rule_packs.iperammortamento_publication_readiness import (
    build_iperammortamento_publication_readiness,
)
from app.api.rule_packs.iperammortamento_runner import (
    IperammortamentoRunnerEnvelope,
    run_iperammortamento_candidate_snapshot,
)
from app.api.rule_packs.runner_hashes import test_report_record_sha256 as _test_report_record_sha256
from app.api.rule_packs.validator import validate_draft_rule_pack

CANDIDATE_ID = "IT.NAT.IPERAMM2026.CANDIDATE.001"
RUN_ID = "IT.NAT.IPERAMM2026.RUN.001"
ACTOR = EXPECTED_ACCOUNTABLE_PUBLISHER_ID
SYSTEM_ID = "AFOS_TEST_REVIEW_PIPELINE"
MODEL_ID = "synthetic-test-model"
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
REJECT_FINDING_ID = "IT.NAT.IPERAMM2026.FINDING.TEST.REJECT.001"
REJECT_FINDING_SUMMARY = "Synthetic rejection finding for deterministic tests"
PR45_PUBLIC_VALIDATOR_GUARD_MAP = (
    (
        "public_packet_golden",
        "candidate_sha256_golden",
        "candidate",
        "candidate_sha256",
        "EXPECTED_CANDIDATE_SHA256",
    ),
    (
        "public_packet_golden",
        "artifact_set_sha256_golden",
        "artifact_set",
        "artifact_set_sha256",
        "EXPECTED_ARTIFACT_SET_SHA256",
    ),
    (
        "public_packet_golden",
        "test_report_sha256_golden",
        "test_report",
        "test_report_sha256",
        "EXPECTED_TEST_REPORT_SHA256",
    ),
    (
        "public_packet_golden",
        "execution_vector_sha256_golden",
        "execution_vector",
        "execution_vector_sha256",
        "EXPECTED_EXECUTION_VECTOR_SHA256",
    ),
    (
        "public_packet_golden",
        "policy_sha256_golden",
        "policy",
        "policy_sha256",
        "EXPECTED_POLICY_SHA256",
    ),
    (
        "public_packet_golden",
        "policy_evaluation_sha256_golden",
        "policy_evaluation",
        "policy_evaluation_sha256",
        "EXPECTED_EVALUATION_SHA256",
    ),
    (
        "public_packet_golden",
        "readiness_sha256_golden",
        "readiness",
        "readiness_sha256",
        "EXPECTED_READINESS_SHA256",
    ),
    (
        "public_packet_golden",
        "packet_sha256_golden",
        "packet",
        "packet_sha256",
        "EXPECTED_PACKET_SHA256",
    ),
)
PR46_DIGEST_GUARD_MAP = {
    ("packet_binding", "packet_sha256_presented", "packet"): (
        IperammortamentoPublicationApprovalReasonCode.PACKET_FINGERPRINT_MISMATCH,
    ),
    ("upstream_binding", "runner_report_sha256_packet", "test_report"): (
        IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH,
    ),
    ("evidence_artifact_binding", "evidence_candidate_sha256", "candidate"): (
        IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH,
    ),
    ("evidence_artifact_binding", "evidence_report_sha256", "test_report"): (
        IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH,
    ),
    ("evidence_artifact_binding", "evidence_policy_sha256", "policy"): (
        IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH,
    ),
    ("evidence_artifact_binding", "evidence_policy_evaluation_sha256", "policy_evaluation"): (
        IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH,
    ),
    ("human_artifact_binding", "human_candidate_sha256", "candidate"): (
        IperammortamentoPublicationApprovalReasonCode.HUMAN_ATTESTATION_PACKET_MISMATCH,
    ),
    ("human_artifact_binding", "human_report_sha256", "test_report"): (
        IperammortamentoPublicationApprovalReasonCode.HUMAN_ATTESTATION_PACKET_MISMATCH,
    ),
    ("human_artifact_binding", "human_policy_sha256", "policy"): (
        IperammortamentoPublicationApprovalReasonCode.HUMAN_ATTESTATION_PACKET_MISMATCH,
    ),
    ("human_artifact_binding", "human_policy_evaluation_sha256", "policy_evaluation"): (
        IperammortamentoPublicationApprovalReasonCode.HUMAN_ATTESTATION_PACKET_MISMATCH,
    ),
    ("record_artifact_binding", "record_candidate_sha256", "candidate"): (
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_RECORD_INCOHERENT,
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_OUTCOME_BUILD_FAILED,
    ),
    ("record_artifact_binding", "record_report_sha256", "test_report"): (
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_RECORD_INCOHERENT,
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_OUTCOME_BUILD_FAILED,
    ),
    ("record_artifact_binding", "record_policy_sha256", "policy"): (
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_RECORD_INCOHERENT,
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_OUTCOME_BUILD_FAILED,
    ),
    ("record_artifact_binding", "record_policy_evaluation_sha256", "policy_evaluation"): (
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_RECORD_INCOHERENT,
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_OUTCOME_BUILD_FAILED,
    ),
    ("evidence_packet_binding", "evidence_packet_sha256", "packet"): (
        IperammortamentoPublicationApprovalReasonCode.AUTOMATED_EVIDENCE_PACKET_MISMATCH,
    ),
    ("evidence_expected", "evidence_sha256_expected", "evidence"): (
        IperammortamentoPublicationApprovalReasonCode.AUTOMATED_EVIDENCE_FINGERPRINT_MISMATCH,
    ),
    ("human_evidence_binding", "human_evidence_sha256", "evidence"): (
        IperammortamentoPublicationApprovalReasonCode.HUMAN_ATTESTATION_EVIDENCE_MISMATCH,
    ),
    ("human_expected", "human_attestation_sha256_expected", "attestation"): (
        IperammortamentoPublicationApprovalReasonCode.HUMAN_ATTESTATION_FINGERPRINT_MISMATCH,
    ),
    ("record_evidence_binding", "record_evidence_sha256", "evidence"): (
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_RECORD_INCOHERENT,
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_OUTCOME_BUILD_FAILED,
    ),
    ("record_human_binding", "record_human_attestation_sha256", "attestation"): (
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_RECORD_INCOHERENT,
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_OUTCOME_BUILD_FAILED,
    ),
    ("record_packet_binding", "record_packet_sha256", "packet"): (
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_OUTCOME_BUILD_FAILED,
    ),
    ("outcome_integrity", "outcome_sha256", "outcome"): (
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_OUTCOME_BUILD_FAILED,
    ),
}
PR46_GUARD_OPERANDS = {
    "outcome_sha256": ("approval_outcome_sha256(self)", "self.outcome_sha256"),
    "packet_sha256_presented": ("packet.packet_sha256", "presented_packet_sha256"),
    "runner_report_sha256_packet": ("report.test_report_sha256", "packet.test_report_sha256"),
    "evidence_candidate_sha256": ("evidence.candidate_sha256", "expected['candidate_sha256']"),
    "evidence_report_sha256": ("evidence.test_report_sha256", "expected['test_report_sha256']"),
    "evidence_policy_sha256": ("evidence.policy_sha256", "expected['policy_sha256']"),
    "evidence_policy_evaluation_sha256": (
        "evidence.policy_evaluation_sha256",
        "expected['policy_evaluation_sha256']",
    ),
    "human_candidate_sha256": ("human.candidate_sha256", "expected['candidate_sha256']"),
    "human_report_sha256": ("human.test_report_sha256", "expected['test_report_sha256']"),
    "human_policy_sha256": ("human.policy_sha256", "expected['policy_sha256']"),
    "human_policy_evaluation_sha256": (
        "human.policy_evaluation_sha256",
        "expected['policy_evaluation_sha256']",
    ),
    "record_candidate_sha256": ("record.candidate_sha256", "expected['candidate_sha256']"),
    "record_report_sha256": ("record.test_report_sha256", "expected['test_report_sha256']"),
    "record_policy_sha256": ("record.policy_sha256", "expected['policy_sha256']"),
    "record_policy_evaluation_sha256": (
        "record.policy_evaluation_sha256",
        "expected['policy_evaluation_sha256']",
    ),
    "record_evidence_sha256": ("actual.evidence_sha256", "expected.evidence_sha256"),
    "record_human_attestation_sha256": ("actual.attestation_sha256", "expected.attestation_sha256"),
    "evidence_packet_sha256": ("evidence.final_review_packet_sha256", "packet.packet_sha256"),
    "evidence_sha256_expected": ("evidence.evidence_sha256", "expected_sha256"),
    "human_evidence_sha256": ("human.automated_evidence_sha256", "evidence.evidence_sha256"),
    "human_attestation_sha256_expected": ("human.attestation_sha256", "expected_sha256"),
    "record_packet_sha256": ("record.final_review_packet_sha256", "packet.packet_sha256"),
}
RC = IperammortamentoPublicationApprovalReasonCode
PR46_REASON_GUARD_MAP = {
    "input.wrapper": RC.INPUT_WRAPPER_INCOHERENT,
    "packet.validator": RC.PACKET_INCOHERENT,
    "packet.fingerprint": RC.PACKET_FINGERPRINT_MISMATCH,
    "runner.validator": RC.RUNNER_ENVELOPE_INCOHERENT,
    "upstream.binding": RC.UPSTREAM_BINDING_MISMATCH,
    "evidence.identity": RC.AUTOMATED_EVIDENCE_IDENTITY_MISMATCH,
    "evidence.findings": RC.AUTOMATED_EVIDENCE_FINDINGS_INVALID,
    "evidence.packet": RC.AUTOMATED_EVIDENCE_PACKET_MISMATCH,
    "evidence.fingerprint": RC.AUTOMATED_EVIDENCE_FINGERPRINT_MISMATCH,
    "human.actor": RC.HUMAN_ACTOR_MISMATCH,
    "human.packet": RC.HUMAN_ATTESTATION_PACKET_MISMATCH,
    "human.evidence": RC.HUMAN_ATTESTATION_EVIDENCE_MISMATCH,
    "human.fingerprint": RC.HUMAN_ATTESTATION_FINGERPRINT_MISMATCH,
    "decision.compatibility": RC.DECISION_MISMATCH,
    "timestamp.order": RC.TIMESTAMP_ORDER_INVALID,
    "record.metadata": RC.RECORD_METADATA_INVALID,
    "core.blocked": RC.APPROVAL_GOVERNANCE_BLOCKED,
    "record.validation": RC.APPROVAL_RECORD_INCOHERENT,
    "outcome.build": RC.APPROVAL_OUTCOME_BUILD_FAILED,
}
APPROVE_OUTCOME_SHA256 = "6236a979d2eda8910b22e63bb94688fa014e08f8020d90c67a344981b9b00442"
REJECT_APPROVE_EVIDENCE_SHA256 = "9870900fa804dc6bfb9781e9470580e6cdf5cab6ba48b93934cac22079826eb3"
REJECT_REJECT_EVIDENCE_SHA256 = "61a13c7ac5703716600019294d9ef5efd4980f6327e9819df4397dae4e5593f9"


@pytest.fixture(scope="module")
def chain():
    draft = validate_draft_rule_pack(PACK_ROOT)
    documents = load_declared_candidate_documents(PACK_ROOT, draft)
    candidate_outcome: CandidatePreparationOutcome = build_iperammortamento_candidate_snapshot(
        draft,
        documents,
        candidate_id=CANDIDATE_ID,
        created_at="2026-08-17T11:30:00Z",
        created_by=ACTOR,
    )
    runner = run_iperammortamento_candidate_snapshot(
        candidate_outcome,
        expected_candidate_id=CANDIDATE_ID,
        expected_candidate_sha256=EXPECTED_CANDIDATE_SHA256,
        run_id=RUN_ID,
        executed_at="2026-08-17T11:31:00Z",
        executed_by=ACTOR,
    )
    readiness = build_iperammortamento_publication_readiness(
        runner,
        expected_candidate_id=CANDIDATE_ID,
        expected_candidate_sha256=EXPECTED_CANDIDATE_SHA256,
        expected_run_id=RUN_ID,
        expected_test_report_sha256=EXPECTED_TEST_REPORT_SHA256,
        expected_executed_at="2026-08-17T11:31:00Z",
        expected_executed_by=ACTOR,
        evaluation_id="IT.NAT.IPERAMM2026.READINESS.001",
        evaluated_at="2026-08-17T11:32:00Z",
        evaluated_by=ACTOR,
    )
    packet = build_iperammortamento_final_review_packet(
        readiness,
        expected_candidate_sha256=EXPECTED_CANDIDATE_SHA256,
        expected_artifact_set_sha256=EXPECTED_ARTIFACT_SET_SHA256,
        expected_test_report_sha256=EXPECTED_TEST_REPORT_SHA256,
        expected_execution_vector_sha256=EXPECTED_EXECUTION_VECTOR_SHA256,
        expected_policy_sha256=EXPECTED_POLICY_SHA256,
        expected_evaluation_sha256=EXPECTED_EVALUATION_SHA256,
        expected_readiness_sha256=EXPECTED_READINESS_SHA256,
        packet_id="IT.NAT.IPERAMM2026.FINAL-REVIEW-PACKET.001",
        prepared_at="2026-08-17T11:33:00Z",
        prepared_by=ACTOR,
        accountable_publisher_id=ACTOR,
        automated_reviewer_id=EXPECTED_AUTOMATED_REVIEWER_ID,
    )
    return runner, readiness, packet


def _binding(packet) -> dict[str, object]:
    evaluation = packet.readiness_outcome.publication_policy_outcome.evaluation
    assert evaluation is not None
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


def _evidence(packet, *, decision=ApprovalDecision.APPROVE, **changes):
    values = {
        "schema_version": "afos.automated-review-evidence/v0",
        "governance_contract_version": APPROVAL_GOVERNANCE_CONTRACT_VERSION,
        "evidence_id": "IT.NAT.IPERAMM2026.AUTOMATED-EVIDENCE.TEST.001",
        "actor_kind": ActorKind.AUTOMATED_SYSTEM,
        "reviewer_id": EXPECTED_AUTOMATED_REVIEWER_ID,
        "system_id": SYSTEM_ID,
        "model_id": MODEL_ID,
        "decision": decision,
        "generated_at": "2026-08-17T11:34:00Z",
        **_binding(packet),
        "final_review_packet_id": packet.packet_id,
        "final_review_packet_sha256": packet.packet_sha256,
        "findings": (
            (
                AutomatedReviewFinding(
                    finding_id=REJECT_FINDING_ID,
                    summary=REJECT_FINDING_SUMMARY,
                ),
            )
            if decision is ApprovalDecision.REJECT
            else ()
        ),
    }
    values.update(changes)
    return AutomatedReviewEvidenceV0(
        **values,
        evidence_sha256=automated_review_evidence_record_sha256(**values),
    )


def _human(packet, evidence, *, decision=ApprovalDecision.APPROVE, **changes):
    values = {
        "schema_version": "afos.human-approval-attestation/v0",
        "governance_contract_version": APPROVAL_GOVERNANCE_CONTRACT_VERSION,
        "attestation_id": "IT.NAT.IPERAMM2026.HUMAN-ATTESTATION.TEST.001",
        "actor_kind": ActorKind.HUMAN,
        "actor_id": ACTOR,
        "role": GovernanceRole.ACCOUNTABLE_PUBLISHER,
        "decision": decision,
        "attested_at": "2026-08-17T11:35:00Z",
        "decision_record_id": "IT.NAT.IPERAMM2026.DECISION.TEST.001",
        **_binding(packet),
        "automated_evidence_id": evidence.evidence_id,
        "automated_evidence_sha256": evidence.evidence_sha256,
    }
    values.update(changes)
    return HumanApprovalAttestationV0(
        **values,
        attestation_sha256=human_approval_attestation_record_sha256(**values),
    )


def _wrapper(chain, *, evidence_decision=ApprovalDecision.APPROVE, human_decision=None):
    runner, _, packet = chain
    evidence = _evidence(packet, decision=evidence_decision)
    human = _human(
        packet,
        evidence,
        decision=evidence_decision if human_decision is None else human_decision,
    )
    return IperammortamentoPublicationApprovalInputV1(
        packet=packet,
        runner_envelope=runner,
        automated_review_evidence=evidence,
        human_attestation=human,
    )


def _rehash_evidence(value: AutomatedReviewEvidenceV0, **changes) -> AutomatedReviewEvidenceV0:
    values = value.model_dump(mode="python", exclude={"evidence_sha256"})
    values.update(changes)
    return AutomatedReviewEvidenceV0(
        **values,
        evidence_sha256=automated_review_evidence_record_sha256(**values),
    )


def _rehash_human(value: HumanApprovalAttestationV0, **changes) -> HumanApprovalAttestationV0:
    values = value.model_dump(mode="python", exclude={"attestation_sha256"})
    values.update(changes)
    return HumanApprovalAttestationV0(
        **values,
        attestation_sha256=human_approval_attestation_record_sha256(**values),
    )


def _rehash_record(value: ApprovalRecordV1, **changes) -> ApprovalRecordV1:
    values = value.model_dump(mode="python", exclude={"approval_record_sha256"})
    values.update(changes)
    return ApprovalRecordV1(
        **values,
        approval_record_sha256=approval_record_v1_record_sha256(**values),
    )


def _evaluate(wrapper, **changes):
    values = {
        "presented_packet_sha256": EXPECTED_PACKET_SHA256,
        "expected_automated_evidence_sha256": (wrapper.automated_review_evidence.evidence_sha256),
        "expected_human_attestation_sha256": wrapper.human_attestation.attestation_sha256,
        "expected_decision": wrapper.human_attestation.decision,
        "expected_automated_system_id": SYSTEM_ID,
        "expected_model_id": MODEL_ID,
        "approval_record_id": "IT.NAT.IPERAMM2026.APPROVAL.TEST.001",
        "recorded_at": "2026-08-17T11:36:00Z",
        "recorded_by": ACTOR,
    }
    values.update(changes)
    return evaluate_iperammortamento_publication_approval(wrapper, **values)


def test_nominal_approve_is_packet_bound_deterministic_and_hash_coherent(chain) -> None:
    wrapper = _wrapper(chain)
    first = _evaluate(wrapper)
    second = _evaluate(wrapper)
    assert first == second
    record = first.approval_governance_outcome.approval_record
    assert record is not None
    assert first.decision is ApprovalDecision.APPROVE
    assert record.status is ApprovalRecordV1Status.APPROVED
    assert record.final_review_packet_sha256 == EXPECTED_PACKET_SHA256
    assert (
        IperammortamentoPublicationApprovalOutcomeV1.model_validate_json(
            first.model_dump_json(warnings="error")
        )
        == first
    )
    projection = approval_outcome_projection(
        **first.model_dump(mode="python", exclude={"outcome_sha256"})
    )
    oracle = hashlib.sha256(
        canonicalize_semantic_projection(
            {
                "hash_contract": "afos.sha256/v0",
                "artifact_type": APPROVAL_ARTIFACT_TYPE,
                "schema_version": APPROVAL_SCHEMA_VERSION,
                "payload": projection,
            }
        )
    ).hexdigest()
    assert first.outcome_sha256 == oracle
    assert first.outcome_sha256 == APPROVE_OUTCOME_SHA256


@pytest.mark.parametrize("evidence_decision", tuple(ApprovalDecision))
def test_nominal_reject_produces_completed_not_approved_record(chain, evidence_decision) -> None:
    wrapper = _wrapper(
        chain,
        evidence_decision=evidence_decision,
        human_decision=ApprovalDecision.REJECT,
    )
    outcome = _evaluate(wrapper)
    record = outcome.approval_governance_outcome.approval_record
    assert outcome.approval_governance_outcome.status is ApprovalGovernanceOutcomeStatus.COMPLETED
    assert outcome.decision is ApprovalDecision.REJECT
    assert record is not None and record.status is ApprovalRecordV1Status.NOT_APPROVED
    assert (record.final_review_packet_id, record.final_review_packet_sha256) == (None, None)
    assert outcome.packet.packet_sha256 == EXPECTED_PACKET_SHA256
    assert (
        outcome.outcome_sha256
        == {
            ApprovalDecision.APPROVE: REJECT_APPROVE_EVIDENCE_SHA256,
            ApprovalDecision.REJECT: REJECT_REJECT_EVIDENCE_SHA256,
        }[evidence_decision]
    )


def test_negative_evidence_cannot_be_human_approved_and_core_is_not_called(
    chain, monkeypatch
) -> None:
    wrapper = _wrapper(
        chain,
        evidence_decision=ApprovalDecision.REJECT,
        human_decision=ApprovalDecision.APPROVE,
    )
    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise AssertionError

    monkeypatch.setattr(approval_module, "evaluate_approval_governance", forbidden)
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(wrapper)
    assert raised.value.code is IperammortamentoPublicationApprovalReasonCode.DECISION_MISMATCH
    assert calls == 0


def test_reject_evidence_requires_a_finding_before_core(chain, monkeypatch) -> None:
    runner, _, packet = chain
    evidence = _evidence(packet, decision=ApprovalDecision.REJECT, findings=())
    human = _human(packet, evidence, decision=ApprovalDecision.REJECT)
    wrapper = IperammortamentoPublicationApprovalInputV1(
        packet=packet,
        runner_envelope=runner,
        automated_review_evidence=evidence,
        human_attestation=human,
    )
    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise AssertionError

    monkeypatch.setattr(approval_module, "evaluate_approval_governance", forbidden)
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(wrapper)
    assert raised.value.code is (
        IperammortamentoPublicationApprovalReasonCode.AUTOMATED_EVIDENCE_FINDINGS_INVALID
    )
    assert calls == 0


def test_reject_finding_is_required_but_text_is_opaque(chain, monkeypatch) -> None:
    runner, _, packet = chain
    evidence = _evidence(
        packet,
        decision=ApprovalDecision.REJECT,
        findings=(
            AutomatedReviewFinding(
                finding_id=REJECT_FINDING_ID,
                summary="Informational synthetic text with no interpreted polarity",
            ),
        ),
    )
    wrapper = IperammortamentoPublicationApprovalInputV1(
        packet=packet,
        runner_envelope=runner,
        automated_review_evidence=evidence,
        human_attestation=_human(packet, evidence, decision=ApprovalDecision.REJECT),
    )
    real = approval_module.evaluate_approval_governance
    calls = 0

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(approval_module, "evaluate_approval_governance", counted)
    outcome = _evaluate(wrapper)
    assert calls == 1
    assert outcome.approval_governance_outcome.approval_record is not None
    assert outcome.approval_governance_outcome.approval_record.status is (
        ApprovalRecordV1Status.NOT_APPROVED
    )


def test_nominal_reject_finding_reaches_core_once_and_has_authorized_golden(
    chain, monkeypatch
) -> None:
    wrapper = _wrapper(
        chain,
        evidence_decision=ApprovalDecision.REJECT,
        human_decision=ApprovalDecision.REJECT,
    )
    real = approval_module.evaluate_approval_governance
    calls = 0

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(approval_module, "evaluate_approval_governance", counted)
    outcome = _evaluate(wrapper)
    record = outcome.approval_governance_outcome.approval_record
    assert calls == 1
    assert record is not None and record.status is ApprovalRecordV1Status.NOT_APPROVED
    assert outcome.outcome_sha256 == REJECT_REJECT_EVIDENCE_SHA256


def test_generic_core_is_called_once_for_each_valid_decision(chain, monkeypatch) -> None:
    real = approval_module.evaluate_approval_governance
    calls = 0

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(approval_module, "evaluate_approval_governance", counted)
    _evaluate(_wrapper(chain))
    _evaluate(_wrapper(chain, human_decision=ApprovalDecision.REJECT))
    assert calls == 2


def test_pr46_named_digest_guard_map_is_complete_and_mutation_sensitive(chain, monkeypatch) -> None:
    calls: list[dict[str, object]] = []
    real = approval_module._compare_digest_guarded

    def tracked(**kwargs):
        calls.append(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(approval_module, "_compare_digest_guarded", tracked)
    _evaluate(_wrapper(chain))
    observed = Counter(
        (
            call["phase"],
            call["guard"],
            call["digest_kind"],
            call["reason_code"],
        )
        for call in calls
    )
    expected = Counter()
    for key, reason_codes in PR46_DIGEST_GUARD_MAP.items():
        for reason_code in reason_codes:
            if key[0] in {
                "upstream_binding",
                "evidence_packet_binding",
                "evidence_artifact_binding",
                "evidence_expected",
                "human_artifact_binding",
                "human_evidence_binding",
                "human_expected",
            }:
                count = 3
            elif key[0] in {
                "record_artifact_binding",
                "record_evidence_binding",
                "record_human_binding",
            }:
                count = (
                    1
                    if reason_code
                    is IperammortamentoPublicationApprovalReasonCode.APPROVAL_RECORD_INCOHERENT
                    else 2
                )
            elif key[0] in {"record_packet_binding", "outcome_integrity"}:
                count = 2
            else:
                count = 1
            expected[(*key, reason_code)] = count
    assert observed == expected
    for call in calls:
        assert type(call["actual"]) is str
        assert type(call["expected"]) is str

    tree = ast.parse(inspect.getsource(approval_module))
    source_operands = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        if node.func.id != "_compare_digest_guarded":
            continue
        keywords = {item.arg: item.value for item in node.keywords if item.arg is not None}
        guard = ast.literal_eval(keywords["guard"])
        assert guard not in source_operands
        source_operands[guard] = (
            ast.unparse(keywords["actual"]),
            ast.unparse(keywords["expected"]),
        )
    assert source_operands == PR46_GUARD_OPERANDS


def test_pr46_reason_guard_map_has_no_dead_nominal_codes() -> None:
    assert set(PR46_REASON_GUARD_MAP.values()) == set(IperammortamentoPublicationApprovalReasonCode)
    assert "AUTOMATED_EVIDENCE_INCOHERENT" not in {
        item.name for item in IperammortamentoPublicationApprovalReasonCode
    }
    assert "HUMAN_ATTESTATION_INCOHERENT" not in {
        item.name for item in IperammortamentoPublicationApprovalReasonCode
    }


@pytest.mark.parametrize(
    (
        "mutation",
        "phase",
        "guard",
        "digest_kind",
        "actual_operand",
        "expected_operand",
        "code",
    ),
    (
        (
            "packet_presented",
            "packet_binding",
            "packet_sha256_presented",
            "packet",
            "packet.packet_sha256",
            "presented_packet_sha256",
            RC.PACKET_FINGERPRINT_MISMATCH,
        ),
        (
            "runner_report",
            "upstream_binding",
            "runner_report_sha256_packet",
            "test_report",
            "report.test_report_sha256",
            "packet.test_report_sha256",
            RC.UPSTREAM_BINDING_MISMATCH,
        ),
        (
            "evidence_candidate",
            "evidence_artifact_binding",
            "evidence_candidate_sha256",
            "candidate",
            "evidence.candidate_sha256",
            "packet.candidate_sha256",
            RC.UPSTREAM_BINDING_MISMATCH,
        ),
        (
            "evidence_report",
            "evidence_artifact_binding",
            "evidence_report_sha256",
            "test_report",
            "evidence.test_report_sha256",
            "packet.test_report_sha256",
            RC.UPSTREAM_BINDING_MISMATCH,
        ),
        (
            "evidence_policy",
            "evidence_artifact_binding",
            "evidence_policy_sha256",
            "policy",
            "evidence.policy_sha256",
            "packet.policy_sha256",
            RC.UPSTREAM_BINDING_MISMATCH,
        ),
        (
            "evidence_evaluation",
            "evidence_artifact_binding",
            "evidence_policy_evaluation_sha256",
            "policy_evaluation",
            "evidence.policy_evaluation_sha256",
            "packet.policy_evaluation_sha256",
            RC.UPSTREAM_BINDING_MISMATCH,
        ),
        (
            "evidence_packet",
            "evidence_packet_binding",
            "evidence_packet_sha256",
            "packet",
            "evidence.final_review_packet_sha256",
            "packet.packet_sha256",
            RC.AUTOMATED_EVIDENCE_PACKET_MISMATCH,
        ),
        (
            "evidence_expected",
            "evidence_expected",
            "evidence_sha256_expected",
            "evidence",
            "evidence.evidence_sha256",
            "expected_automated_evidence_sha256",
            RC.AUTOMATED_EVIDENCE_FINGERPRINT_MISMATCH,
        ),
        (
            "human_candidate",
            "human_artifact_binding",
            "human_candidate_sha256",
            "candidate",
            "human.candidate_sha256",
            "packet.candidate_sha256",
            RC.HUMAN_ATTESTATION_PACKET_MISMATCH,
        ),
        (
            "human_report",
            "human_artifact_binding",
            "human_report_sha256",
            "test_report",
            "human.test_report_sha256",
            "packet.test_report_sha256",
            RC.HUMAN_ATTESTATION_PACKET_MISMATCH,
        ),
        (
            "human_policy",
            "human_artifact_binding",
            "human_policy_sha256",
            "policy",
            "human.policy_sha256",
            "packet.policy_sha256",
            RC.HUMAN_ATTESTATION_PACKET_MISMATCH,
        ),
        (
            "human_evaluation",
            "human_artifact_binding",
            "human_policy_evaluation_sha256",
            "policy_evaluation",
            "human.policy_evaluation_sha256",
            "packet.policy_evaluation_sha256",
            RC.HUMAN_ATTESTATION_PACKET_MISMATCH,
        ),
        (
            "human_evidence",
            "human_evidence_binding",
            "human_evidence_sha256",
            "evidence",
            "human.automated_evidence_sha256",
            "evidence.evidence_sha256",
            RC.HUMAN_ATTESTATION_EVIDENCE_MISMATCH,
        ),
        (
            "human_expected",
            "human_expected",
            "human_attestation_sha256_expected",
            "attestation",
            "human.attestation_sha256",
            "expected_human_attestation_sha256",
            RC.HUMAN_ATTESTATION_FINGERPRINT_MISMATCH,
        ),
    ),
)
def test_each_pre_core_digest_guard_has_a_valid_data_mutation(
    chain,
    monkeypatch,
    mutation,
    phase,
    guard,
    digest_kind,
    actual_operand,
    expected_operand,
    code,
) -> None:
    runner, _, packet = chain
    evidence = _evidence(packet)
    human = _human(packet, evidence)
    changes = {}

    if mutation == "runner_report":
        report_values = runner.test_report.model_dump(
            mode="python", exclude={"test_report_sha256"}
        )
        report_values["executed_at"] = "2026-08-17T11:31:30Z"
        report = type(runner.test_report)(
            **report_values,
            test_report_sha256=_test_report_record_sha256(**report_values),
        )
        runner = IperammortamentoRunnerEnvelope(candidate=runner.candidate, test_report=report)
    elif mutation.startswith("evidence_") and mutation not in {
        "evidence_expected",
        "evidence_packet",
    }:
        field = {
            "evidence_candidate": "candidate_sha256",
            "evidence_report": "test_report_sha256",
            "evidence_policy": "policy_sha256",
            "evidence_evaluation": "policy_evaluation_sha256",
        }[mutation]
        evidence = _rehash_evidence(evidence, **{field: "6" * 64})
        human = _rehash_human(human, automated_evidence_sha256=evidence.evidence_sha256)
    elif mutation == "evidence_packet":
        evidence = _rehash_evidence(evidence, final_review_packet_sha256="6" * 64)
        human = _rehash_human(human, automated_evidence_sha256=evidence.evidence_sha256)
    elif mutation.startswith("human_") and mutation not in {
        "human_expected",
        "human_evidence",
    }:
        field = {
            "human_candidate": "candidate_sha256",
            "human_report": "test_report_sha256",
            "human_policy": "policy_sha256",
            "human_evaluation": "policy_evaluation_sha256",
        }[mutation]
        human = _rehash_human(human, **{field: "7" * 64})
    elif mutation == "human_evidence":
        human = _rehash_human(human, automated_evidence_sha256="7" * 64)

    wrapper = IperammortamentoPublicationApprovalInputV1(
        packet=packet,
        runner_envelope=runner,
        automated_review_evidence=evidence,
        human_attestation=human,
    )
    if mutation == "packet_presented":
        changes["presented_packet_sha256"] = "8" * 64
    elif mutation == "evidence_expected":
        changes["expected_automated_evidence_sha256"] = "8" * 64
    elif mutation == "human_expected":
        changes["expected_human_attestation_sha256"] = "8" * 64

    operands = {
        "packet.packet_sha256": packet.packet_sha256,
        "presented_packet_sha256": changes.get(
            "presented_packet_sha256", packet.packet_sha256
        ),
        "report.test_report_sha256": runner.test_report.test_report_sha256,
        "packet.test_report_sha256": packet.test_report_sha256,
        "evidence.candidate_sha256": evidence.candidate_sha256,
        "packet.candidate_sha256": packet.candidate_sha256,
        "evidence.test_report_sha256": evidence.test_report_sha256,
        "evidence.policy_sha256": evidence.policy_sha256,
        "packet.policy_sha256": packet.policy_sha256,
        "evidence.policy_evaluation_sha256": evidence.policy_evaluation_sha256,
        "packet.policy_evaluation_sha256": packet.policy_evaluation_sha256,
        "evidence.final_review_packet_sha256": evidence.final_review_packet_sha256,
        "evidence.evidence_sha256": evidence.evidence_sha256,
        "expected_automated_evidence_sha256": changes.get(
            "expected_automated_evidence_sha256", evidence.evidence_sha256
        ),
        "human.candidate_sha256": human.candidate_sha256,
        "human.test_report_sha256": human.test_report_sha256,
        "human.policy_sha256": human.policy_sha256,
        "human.policy_evaluation_sha256": human.policy_evaluation_sha256,
        "human.automated_evidence_sha256": human.automated_evidence_sha256,
        "human.attestation_sha256": human.attestation_sha256,
        "expected_human_attestation_sha256": changes.get(
            "expected_human_attestation_sha256", human.attestation_sha256
        ),
    }
    expected_target = (
        phase,
        guard,
        digest_kind,
        operands[actual_operand],
        operands[expected_operand],
        code,
    )

    real_compare = approval_module._compare_digest_guarded
    observed = []
    core_calls = 0

    def tracked(**kwargs):
        observed.append(
            (
                kwargs["phase"],
                kwargs["guard"],
                kwargs["digest_kind"],
                kwargs["actual"],
                kwargs["expected"],
                kwargs["reason_code"],
            )
        )
        return real_compare(**kwargs)

    def forbidden_core(*args, **kwargs):
        nonlocal core_calls
        core_calls += 1
        raise AssertionError

    monkeypatch.setattr(approval_module, "_compare_digest_guarded", tracked)
    monkeypatch.setattr(approval_module, "evaluate_approval_governance", forbidden_core)
    outcome = None
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        outcome = _evaluate(wrapper, **changes)
    assert raised.value.code is code
    assert expected_target[-1] is raised.value.code
    assert observed[-1] == expected_target
    assert core_calls == 0
    assert outcome is None


def test_evidence_and_human_guard_precedence_isolated(chain) -> None:
    runner, _, packet = chain

    evidence = _evidence(packet, final_review_packet_sha256="0" * 64)
    human = _human(packet, evidence)
    wrapper = IperammortamentoPublicationApprovalInputV1(
        packet=packet,
        runner_envelope=runner,
        automated_review_evidence=evidence,
        human_attestation=human,
    )
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(wrapper)
    assert raised.value.code is (
        IperammortamentoPublicationApprovalReasonCode.AUTOMATED_EVIDENCE_PACKET_MISMATCH
    )

    evidence = _evidence(packet, candidate_sha256="1" * 64)
    human = _human(packet, evidence, candidate_sha256="1" * 64)
    wrapper = IperammortamentoPublicationApprovalInputV1(
        packet=packet,
        runner_envelope=runner,
        automated_review_evidence=evidence,
        human_attestation=human,
    )
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(wrapper)
    assert (
        raised.value.code is IperammortamentoPublicationApprovalReasonCode.UPSTREAM_BINDING_MISMATCH
    )

    evidence = _evidence(packet)
    human = _human(packet, evidence, candidate_sha256="1" * 64)
    wrapper = IperammortamentoPublicationApprovalInputV1(
        packet=packet,
        runner_envelope=runner,
        automated_review_evidence=evidence,
        human_attestation=human,
    )
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(wrapper)
    assert raised.value.code is (
        IperammortamentoPublicationApprovalReasonCode.HUMAN_ATTESTATION_PACKET_MISMATCH
    )

    human = _human(packet, evidence, automated_evidence_id="OTHER.EVIDENCE")
    wrapper = IperammortamentoPublicationApprovalInputV1(
        packet=packet,
        runner_envelope=runner,
        automated_review_evidence=evidence,
        human_attestation=human,
    )
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(wrapper)
    assert raised.value.code is (
        IperammortamentoPublicationApprovalReasonCode.HUMAN_ATTESTATION_EVIDENCE_MISMATCH
    )


def test_packet_runner_metadata_and_outcome_build_reason_guards(chain, monkeypatch) -> None:
    wrapper = _wrapper(chain)

    def invalid_packet(value):
        raise ValueError

    monkeypatch.setattr(
        approval_module, "validate_iperammortamento_final_review_packet", invalid_packet
    )
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(wrapper)
    assert raised.value.code is IperammortamentoPublicationApprovalReasonCode.PACKET_INCOHERENT
    monkeypatch.undo()

    def invalid_runner(*args, **kwargs):
        raise ValueError

    monkeypatch.setattr(
        approval_module, "validate_iperammortamento_runner_envelope", invalid_runner
    )
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(wrapper)
    assert raised.value.code is (
        IperammortamentoPublicationApprovalReasonCode.RUNNER_ENVELOPE_INCOHERENT
    )
    monkeypatch.undo()

    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(wrapper, approval_record_id="")
    assert (
        raised.value.code is IperammortamentoPublicationApprovalReasonCode.RECORD_METADATA_INVALID
    )

    def failed_round_trip(*args, **kwargs):
        raise ValueError

    monkeypatch.setattr(
        approval_module.IperammortamentoPublicationApprovalOutcomeV1,
        "model_validate_json",
        failed_round_trip,
    )
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(wrapper)
    assert raised.value.code is (
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_OUTCOME_BUILD_FAILED
    )


def test_packet_and_runner_incoherent_codes_have_real_data_paths(chain) -> None:
    runner, readiness, packet = chain
    alternate_packet = build_iperammortamento_final_review_packet(
        readiness,
        expected_candidate_sha256=EXPECTED_CANDIDATE_SHA256,
        expected_artifact_set_sha256=EXPECTED_ARTIFACT_SET_SHA256,
        expected_test_report_sha256=EXPECTED_TEST_REPORT_SHA256,
        expected_execution_vector_sha256=EXPECTED_EXECUTION_VECTOR_SHA256,
        expected_policy_sha256=EXPECTED_POLICY_SHA256,
        expected_evaluation_sha256=EXPECTED_EVALUATION_SHA256,
        expected_readiness_sha256=EXPECTED_READINESS_SHA256,
        packet_id=packet.packet_id + ".ALTERNATE",
        prepared_at=packet.prepared_at,
        prepared_by=packet.prepared_by,
        accountable_publisher_id=ACTOR,
        automated_reviewer_id=EXPECTED_AUTOMATED_REVIEWER_ID,
    )
    alternate_evidence = _evidence(alternate_packet)
    alternate_wrapper = IperammortamentoPublicationApprovalInputV1(
        packet=alternate_packet,
        runner_envelope=runner,
        automated_review_evidence=alternate_evidence,
        human_attestation=_human(alternate_packet, alternate_evidence),
    )
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(alternate_wrapper, presented_packet_sha256=alternate_packet.packet_sha256)
    assert raised.value.code is IperammortamentoPublicationApprovalReasonCode.PACKET_INCOHERENT

    candidate_values = runner.candidate.model_dump(
        mode="python", exclude={"candidate_sha256"}
    )
    candidate_values["candidate_id"] = "IT.NAT.IPERAMM2026.CANDIDATE.ALTERNATE"
    candidate_hash_values = {
        key: value for key, value in candidate_values.items() if key != "artifacts"
    }
    candidate_hash_values["artifact_set_sha256_value"] = candidate_hash_values.pop(
        "artifact_set_sha256"
    )
    candidate_hash_values["rules"] = runner.candidate.rules
    candidate_hash_values["test_suites"] = runner.candidate.test_suites
    candidate = type(runner.candidate)(
        **candidate_values,
        candidate_sha256=_candidate_record_sha256(**candidate_hash_values),
    )
    report_values = runner.test_report.model_dump(
        mode="python", exclude={"test_report_sha256"}
    )
    report_values.update(
        candidate_id=candidate.candidate_id,
        candidate_sha256=candidate.candidate_sha256,
    )
    report = type(runner.test_report)(
        **report_values,
        test_report_sha256=_test_report_record_sha256(**report_values),
    )
    alternate_runner = IperammortamentoRunnerEnvelope(
        candidate=candidate,
        test_report=report,
    )
    wrapper = _wrapper(chain)
    alternate_runner_wrapper = IperammortamentoPublicationApprovalInputV1(
        packet=wrapper.packet,
        runner_envelope=alternate_runner,
        automated_review_evidence=wrapper.automated_review_evidence,
        human_attestation=wrapper.human_attestation,
    )
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(alternate_runner_wrapper)
    assert raised.value.code is (
        IperammortamentoPublicationApprovalReasonCode.RUNNER_ENVELOPE_INCOHERENT
    )


def test_core_blocked_is_rejected(chain, monkeypatch) -> None:
    wrapper = _wrapper(chain)
    finding = ApprovalGovernanceBlockingFinding(
        reason_code=ApprovalGovernanceBlockingReasonCode.RECORD_BUILD_FAILED,
        message="approval governance record construction failed",
    )
    blocked = ApprovalGovernanceOutcome(
        status=ApprovalGovernanceOutcomeStatus.BLOCKED,
        approval_record=None,
        blocking_findings=(finding,),
    )
    monkeypatch.setattr(
        approval_module,
        "evaluate_approval_governance",
        lambda *args, **kwargs: blocked,
    )
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(wrapper)
    assert raised.value.code is (
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_GOVERNANCE_BLOCKED
    )


def _hostile_record(record: ApprovalRecordV1, mutation: str) -> ApprovalRecordV1:
    evidence = record.automated_review_evidence[0]
    human = record.human_attestations[0]
    if mutation == "record_metadata":
        return _rehash_record(record, recorded_by="HOSTILE.RECORDER")
    if mutation == "decision_status":
        human = _rehash_human(human, decision=ApprovalDecision.REJECT)
        return _rehash_record(
            record,
            status=ApprovalRecordV1Status.NOT_APPROVED,
            human_attestations=(human,),
        )
    if mutation == "profile_assurance":
        return _rehash_record(
            record,
            governance_profile=GovernanceProfile.AUTOMATED_PROVISIONAL,
            assurance_level=AssuranceLevel.PROVISIONAL,
            status=ApprovalRecordV1Status.PROVISIONAL,
            human_attestations=(),
            human_attestation_count=0,
            human_roles=(),
        )
    if mutation == "actor":
        human = _rehash_human(human, actor_id="HOSTILE.HUMAN")
        return _rehash_record(record, human_attestations=(human,))
    if mutation in {"candidate", "report", "policy", "evaluation"}:
        fields = {
            "candidate": ("candidate_sha256", "1" * 64),
            "report": ("test_report_sha256", "2" * 64),
            "policy": ("policy_sha256", "3" * 64),
            "evaluation": ("policy_evaluation_sha256", "4" * 64),
        }
        field, replacement = fields[mutation]
        evidence = _rehash_evidence(evidence, **{field: replacement})
        human = _rehash_human(
            human,
            **{
                field: replacement,
                "automated_evidence_sha256": evidence.evidence_sha256,
            },
        )
        return _rehash_record(
            record,
            **{
                field: replacement,
                "automated_review_evidence": (evidence,),
                "human_attestations": (human,),
            },
        )
    if mutation == "evidence":
        evidence = _rehash_evidence(evidence, system_id="HOSTILE.SYSTEM")
        human = _rehash_human(human, automated_evidence_sha256=evidence.evidence_sha256)
        return _rehash_record(
            record,
            automated_review_evidence=(evidence,),
            human_attestations=(human,),
        )
    if mutation == "attestation":
        human = _rehash_human(human, decision_record_id="HOSTILE.DECISION")
        return _rehash_record(record, human_attestations=(human,))
    if mutation == "packet_binding":
        evidence = _rehash_evidence(
            evidence,
            final_review_packet_id="HOSTILE.PACKET",
            final_review_packet_sha256="5" * 64,
        )
        human = _rehash_human(human, automated_evidence_sha256=evidence.evidence_sha256)
        return _rehash_record(
            record,
            automated_review_evidence=(evidence,),
            human_attestations=(human,),
            final_review_packet_id="HOSTILE.PACKET",
            final_review_packet_sha256="5" * 64,
        )
    raise AssertionError(f"unknown hostile mutation: {mutation}")


@pytest.mark.parametrize(
    "mutation",
    (
        "record_metadata",
        "decision_status",
        "profile_assurance",
        "actor",
        "candidate",
        "report",
        "policy",
        "evaluation",
        "evidence",
        "attestation",
        "packet_binding",
    ),
)
def test_pydantic_valid_rehashed_hostile_core_records_are_rejected(
    chain, monkeypatch, mutation
) -> None:
    wrapper = _wrapper(chain)
    real = generic_approval_module.evaluate_approval_governance
    calls = 0

    def tampered(*args, **kwargs):
        nonlocal calls
        calls += 1
        outcome = real(*args, **kwargs)
        assert outcome.approval_record is not None
        hostile_record = _hostile_record(outcome.approval_record, mutation)
        return ApprovalGovernanceOutcome(
            status=ApprovalGovernanceOutcomeStatus.COMPLETED,
            approval_record=hostile_record,
            blocking_findings=(),
        )

    monkeypatch.setattr(approval_module, "evaluate_approval_governance", tampered)
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(wrapper)
    assert raised.value.code is (
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_RECORD_INCOHERENT
    )
    assert calls == 1


@pytest.mark.parametrize(
    (
        "mutation",
        "phase",
        "guard",
        "digest_kind",
        "actual_operand",
        "expected_operand",
        "code",
    ),
    (
        (
            "candidate",
            "record_artifact_binding",
            "record_candidate_sha256",
            "candidate",
            "record.candidate_sha256",
            "packet.candidate_sha256",
            RC.APPROVAL_RECORD_INCOHERENT,
        ),
        (
            "report",
            "record_artifact_binding",
            "record_report_sha256",
            "test_report",
            "record.test_report_sha256",
            "packet.test_report_sha256",
            RC.APPROVAL_RECORD_INCOHERENT,
        ),
        (
            "policy",
            "record_artifact_binding",
            "record_policy_sha256",
            "policy",
            "record.policy_sha256",
            "packet.policy_sha256",
            RC.APPROVAL_RECORD_INCOHERENT,
        ),
        (
            "evaluation",
            "record_artifact_binding",
            "record_policy_evaluation_sha256",
            "policy_evaluation",
            "record.policy_evaluation_sha256",
            "packet.policy_evaluation_sha256",
            RC.APPROVAL_RECORD_INCOHERENT,
        ),
        (
            "evidence",
            "record_evidence_binding",
            "record_evidence_sha256",
            "evidence",
            "record.evidence.evidence_sha256",
            "input.evidence.evidence_sha256",
            RC.APPROVAL_RECORD_INCOHERENT,
        ),
        (
            "attestation",
            "record_human_binding",
            "record_human_attestation_sha256",
            "attestation",
            "record.human.attestation_sha256",
            "input.human.attestation_sha256",
            RC.APPROVAL_RECORD_INCOHERENT,
        ),
    ),
)
def test_each_post_core_digest_guard_has_a_valid_data_mutation(
    chain,
    monkeypatch,
    mutation,
    phase,
    guard,
    digest_kind,
    actual_operand,
    expected_operand,
    code,
) -> None:
    wrapper = _wrapper(chain)
    real_core = generic_approval_module.evaluate_approval_governance
    real_compare = approval_module._compare_digest_guarded
    core_calls = 0
    observed = []
    expected_target = None

    def tampered(*args, **kwargs):
        nonlocal core_calls, expected_target
        core_calls += 1
        outcome = real_core(*args, **kwargs)
        assert outcome.approval_record is not None
        hostile = _hostile_record(outcome.approval_record, mutation)
        validated = ApprovalRecordV1.model_validate_json(hostile.model_dump_json())
        assert type(validated) is ApprovalRecordV1
        operands = {
            "record.candidate_sha256": hostile.candidate_sha256,
            "packet.candidate_sha256": wrapper.packet.candidate_sha256,
            "record.test_report_sha256": hostile.test_report_sha256,
            "packet.test_report_sha256": wrapper.packet.test_report_sha256,
            "record.policy_sha256": hostile.policy_sha256,
            "packet.policy_sha256": wrapper.packet.policy_sha256,
            "record.policy_evaluation_sha256": hostile.policy_evaluation_sha256,
            "packet.policy_evaluation_sha256": wrapper.packet.policy_evaluation_sha256,
            "record.evidence.evidence_sha256": hostile.automated_review_evidence[
                0
            ].evidence_sha256,
            "input.evidence.evidence_sha256": wrapper.automated_review_evidence.evidence_sha256,
            "record.human.attestation_sha256": hostile.human_attestations[
                0
            ].attestation_sha256,
            "input.human.attestation_sha256": wrapper.human_attestation.attestation_sha256,
        }
        expected_target = (
            phase,
            guard,
            digest_kind,
            operands[actual_operand],
            operands[expected_operand],
            code,
        )
        return ApprovalGovernanceOutcome(
            status=ApprovalGovernanceOutcomeStatus.COMPLETED,
            approval_record=hostile,
            blocking_findings=(),
        )

    def tracked(**kwargs):
        observed.append(
            (
                kwargs["phase"],
                kwargs["guard"],
                kwargs["digest_kind"],
                kwargs["actual"],
                kwargs["expected"],
                kwargs["reason_code"],
            )
        )
        return real_compare(**kwargs)

    monkeypatch.setattr(approval_module, "evaluate_approval_governance", tampered)
    monkeypatch.setattr(approval_module, "_compare_digest_guarded", tracked)
    result = None
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        result = _evaluate(wrapper)
    assert raised.value.code is code
    assert core_calls == 1
    assert expected_target is not None
    assert expected_target[-1] is raised.value.code
    assert observed[-1] == expected_target
    assert result is None


def test_record_packet_guard_has_a_valid_post_bind_mutation(chain, monkeypatch) -> None:
    wrapper = _wrapper(chain)
    real_core = approval_module.evaluate_approval_governance
    real_compare = approval_module._compare_digest_guarded
    core_calls = 0
    observed = []

    def counted_core(*args, **kwargs):
        nonlocal core_calls
        core_calls += 1
        return real_core(*args, **kwargs)

    def hostile_bind(record, packet):
        evidence = _rehash_evidence(
            record.automated_review_evidence[0],
            final_review_packet_sha256="5" * 64,
        )
        human = _rehash_human(
            record.human_attestations[0],
            automated_evidence_sha256=evidence.evidence_sha256,
        )
        hostile = _rehash_record(
            record,
            automated_review_evidence=(evidence,),
            human_attestations=(human,),
            final_review_packet_id=packet.packet_id,
            final_review_packet_sha256="5" * 64,
        )
        validated = ApprovalRecordV1.model_validate_json(hostile.model_dump_json())
        assert type(validated) is ApprovalRecordV1
        return hostile

    def tracked(**kwargs):
        observed.append(
            (
                kwargs["phase"],
                kwargs["guard"],
                kwargs["digest_kind"],
                kwargs["actual"],
                kwargs["expected"],
                kwargs["reason_code"],
            )
        )
        return real_compare(**kwargs)

    monkeypatch.setattr(approval_module, "evaluate_approval_governance", counted_core)
    monkeypatch.setattr(approval_module, "_bind_approved_record_to_packet", hostile_bind)
    monkeypatch.setattr(approval_module, "_compare_digest_guarded", tracked)
    result = None
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        result = _evaluate(wrapper)
    expected = (
        "record_packet_binding",
        "record_packet_sha256",
        "packet",
        "5" * 64,
        wrapper.packet.packet_sha256,
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_OUTCOME_BUILD_FAILED,
    )
    assert raised.value.code is (
        IperammortamentoPublicationApprovalReasonCode.APPROVAL_OUTCOME_BUILD_FAILED
    )
    assert core_calls == 1
    assert expected[-1] is raised.value.code
    assert observed[-1] == expected
    assert result is None


def test_generic_model_invariants_are_not_pr46_digest_guards(chain) -> None:
    outcome = _evaluate(_wrapper(chain))
    record = outcome.approval_governance_outcome.approval_record
    assert record is not None
    evidence = record.automated_review_evidence[0]
    human = record.human_attestations[0]

    raw_evidence = evidence.model_dump(mode="json")
    raw_evidence["evidence_sha256"] = "0" * 64
    with pytest.raises(ValidationError):
        AutomatedReviewEvidenceV0.model_validate_json(
            json.dumps(raw_evidence, separators=(",", ":"))
        )
    raw_human = human.model_dump(mode="json")
    raw_human["attestation_sha256"] = "0" * 64
    with pytest.raises(ValidationError):
        HumanApprovalAttestationV0.model_validate_json(
            json.dumps(raw_human, separators=(",", ":"))
        )
    raw_record = record.model_dump(mode="json")
    raw_record["approval_record_sha256"] = "0" * 64
    with pytest.raises(ValidationError):
        ApprovalRecordV1.model_validate_json(
            json.dumps(raw_record, separators=(",", ":"))
        )

    divergent_evidence = _rehash_evidence(evidence, candidate_sha256="6" * 64)
    with pytest.raises(ValidationError):
        _rehash_record(record, automated_review_evidence=(divergent_evidence,))

    raw_outcome = outcome.model_dump(mode="json")
    raw_outcome["outcome_sha256"] = "0" * 64
    with pytest.raises(ValidationError):
        IperammortamentoPublicationApprovalOutcomeV1.model_validate_json(
            json.dumps(raw_outcome, separators=(",", ":"))
        )


def test_unrepresentable_hostile_record_mutations_are_classified() -> None:
    assert {
        "status_without_decision": "ApprovalRecordV1 derives status from decisions",
        "governance_contract_version": "literal field",
        "profile_without_assurance": "generic composition couples profile and assurance",
        "assurance_without_profile": "generic composition couples assurance and profile",
        "role_under_single_publisher": "generic composition rejects non-accountable role",
        "artifact_set": "not present in ApprovalRecordV1",
        "execution_vector": "not present in ApprovalRecordV1",
        "record_sha_only": "ApprovalRecordV1 recomputes and verifies its digest",
    }


def test_only_generic_core_replays_policy_and_runner_is_never_called(chain, monkeypatch) -> None:
    wrapper = _wrapper(chain)
    policy_calls = 0
    real_policy = generic_approval_module.evaluate_publication_policy

    def counted_policy(*args, **kwargs):
        nonlocal policy_calls
        policy_calls += 1
        return real_policy(*args, **kwargs)

    def forbidden_runner(*args, **kwargs):
        raise AssertionError("runner must not execute in PR46")

    monkeypatch.setattr(generic_approval_module, "evaluate_publication_policy", counted_policy)
    monkeypatch.setattr(runner_module, "run_candidate_tests", forbidden_runner)
    _evaluate(wrapper)
    assert policy_calls == 1
    source = inspect.getsource(approval_module)
    for forbidden in (
        "build_publication_release",
        "registry_entry",
        "runtime_evaluation",
        "build_pre_eligibility_dossier",
    ):
        assert forbidden not in source


def test_public_pr45_validator_accepts_only_exact_golden_packet(chain) -> None:
    _, readiness, packet = chain
    assert validate_iperammortamento_final_review_packet(packet) == packet
    alternate = build_iperammortamento_final_review_packet(
        readiness,
        expected_candidate_sha256=EXPECTED_CANDIDATE_SHA256,
        expected_artifact_set_sha256=EXPECTED_ARTIFACT_SET_SHA256,
        expected_test_report_sha256=EXPECTED_TEST_REPORT_SHA256,
        expected_execution_vector_sha256=EXPECTED_EXECUTION_VECTOR_SHA256,
        expected_policy_sha256=EXPECTED_POLICY_SHA256,
        expected_evaluation_sha256=EXPECTED_EVALUATION_SHA256,
        expected_readiness_sha256=EXPECTED_READINESS_SHA256,
        packet_id=packet.packet_id + ".ALTERNATE",
        prepared_at=packet.prepared_at,
        prepared_by=packet.prepared_by,
        accountable_publisher_id=ACTOR,
        automated_reviewer_id=EXPECTED_AUTOMATED_REVIEWER_ID,
    )
    with pytest.raises(IperammortamentoFinalReviewPacketError):
        validate_iperammortamento_final_review_packet(alternate)


def test_public_pr45_validator_has_one_parameter_and_calls_pr44_once(chain, monkeypatch) -> None:
    packet = chain[-1]
    calls = 0
    real = packet_module.validate_iperammortamento_publication_readiness_outcome

    def counted(value):
        nonlocal calls
        calls += 1
        return real(value)

    monkeypatch.setattr(
        packet_module,
        "validate_iperammortamento_publication_readiness_outcome",
        counted,
    )
    assert validate_iperammortamento_final_review_packet(packet) == packet
    assert calls == 1
    parameters = inspect.signature(validate_iperammortamento_final_review_packet).parameters
    assert tuple(parameters) == ("value",)
    assert parameters["value"].default is inspect.Parameter.empty


def test_public_pr45_validator_exact_type_and_strict_round_trip(chain) -> None:
    packet = chain[-1]

    class PacketSubclass(IperammortamentoFinalReviewPacketV0):
        pass

    subclass = PacketSubclass.model_validate(packet.model_dump(mode="python"))
    for hostile in (
        subclass,
        IperammortamentoFinalReviewPacketV0.model_construct(
            **{**packet.model_dump(mode="python"), "packet_id": ""}
        ),
        IperammortamentoFinalReviewPacketV0.model_construct(
            **{
                **packet.model_dump(mode="python"),
                "accountable_publisher_id": "HOSTILE.HUMAN",
            }
        ),
        IperammortamentoFinalReviewPacketV0.model_construct(
            **{
                **packet.model_dump(mode="python"),
                "governance_profile": GovernanceProfile.DUAL_HUMAN_REVIEW,
            }
        ),
        IperammortamentoFinalReviewPacketV0.model_construct(
            **{
                **packet.model_dump(mode="python"),
                "automated_reviewer_id": "HOSTILE.REVIEWER",
            }
        ),
        IperammortamentoFinalReviewPacketV0.model_construct(
            **{**packet.model_dump(mode="python"), "packet_sha256": "0" * 64}
        ),
    ):
        with pytest.raises(IperammortamentoFinalReviewPacketError) as raised:
            validate_iperammortamento_final_review_packet(hostile)
        assert raised.value.code is IperammortamentoFinalReviewReasonCode.INPUT_OUTCOME_INCOHERENT


def test_public_pr45_validator_named_digest_guard_map(chain, monkeypatch) -> None:
    packet = chain[-1]
    calls: list[dict[str, object]] = []
    real = packet_module._compare_public_packet_digest_guarded

    def tracked(**kwargs):
        calls.append(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(packet_module, "_compare_public_packet_digest_guarded", tracked)
    assert validate_iperammortamento_final_review_packet(packet) == packet
    public_calls = [call for call in calls if call["phase"] == "public_packet_golden"]
    expected = []
    for phase, guard, kind, actual_field, expected_name in PR45_PUBLIC_VALIDATOR_GUARD_MAP:
        expected.append(
            {
                "phase": phase,
                "guard": guard,
                "digest_kind": kind,
                "actual": getattr(packet, actual_field),
                "expected": getattr(packet_module, expected_name),
                "reason_code": IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH,
            }
        )
    assert public_calls == expected
    assert Counter(call["guard"] for call in public_calls) == Counter(
        guard for _, guard, _, _, _ in PR45_PUBLIC_VALIDATOR_GUARD_MAP
    )


@pytest.mark.parametrize(
    "constant_name",
    tuple(item[4] for item in PR45_PUBLIC_VALIDATOR_GUARD_MAP),
)
def test_public_pr45_validator_each_golden_guard_is_mutation_sensitive(
    chain, monkeypatch, constant_name
) -> None:
    monkeypatch.setattr(packet_module, constant_name, "0" * 64)
    with pytest.raises(IperammortamentoFinalReviewPacketError) as raised:
        validate_iperammortamento_final_review_packet(chain[-1])
    assert raised.value.code is IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH


def test_public_pr45_validator_does_not_replay_or_cross_bound_downstream(chain) -> None:
    source = inspect.getsource(validate_iperammortamento_final_review_packet)
    assert "validate_iperammortamento_publication_readiness_outcome" in source
    for forbidden in (
        "run_candidate_tests",
        "evaluate_publication_policy",
        "evaluate_approval_governance",
        "build_publication_release",
        "registry",
        "dossier",
    ):
        assert forbidden not in source


@pytest.mark.parametrize(
    ("change", "code"),
    (
        (
            {"presented_packet_sha256": "0" * 64},
            IperammortamentoPublicationApprovalReasonCode.PACKET_FINGERPRINT_MISMATCH,
        ),
        (
            {"expected_automated_evidence_sha256": "0" * 64},
            IperammortamentoPublicationApprovalReasonCode.AUTOMATED_EVIDENCE_FINGERPRINT_MISMATCH,
        ),
        (
            {"expected_human_attestation_sha256": "0" * 64},
            IperammortamentoPublicationApprovalReasonCode.HUMAN_ATTESTATION_FINGERPRINT_MISMATCH,
        ),
        (
            {"expected_automated_system_id": "OTHER.SYSTEM"},
            IperammortamentoPublicationApprovalReasonCode.AUTOMATED_EVIDENCE_IDENTITY_MISMATCH,
        ),
        (
            {"expected_model_id": "other-model"},
            IperammortamentoPublicationApprovalReasonCode.AUTOMATED_EVIDENCE_IDENTITY_MISMATCH,
        ),
        (
            {"expected_decision": ApprovalDecision.REJECT},
            IperammortamentoPublicationApprovalReasonCode.DECISION_MISMATCH,
        ),
        (
            {"recorded_at": "2026-08-17T11:34:59Z"},
            IperammortamentoPublicationApprovalReasonCode.TIMESTAMP_ORDER_INVALID,
        ),
    ),
)
def test_expected_metadata_and_timestamp_guards(chain, change, code) -> None:
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(_wrapper(chain), **change)
    assert raised.value.code is code


def test_evidence_and_attestation_identity_and_binding_are_enforced(chain) -> None:
    runner, _, packet = chain
    bad_evidence = _evidence(packet, reviewer_id="OTHER.REVIEWER")
    wrapper = IperammortamentoPublicationApprovalInputV1(
        packet=packet,
        runner_envelope=runner,
        automated_review_evidence=bad_evidence,
        human_attestation=_human(packet, bad_evidence),
    )
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(wrapper)
    assert raised.value.code is (
        IperammortamentoPublicationApprovalReasonCode.AUTOMATED_EVIDENCE_IDENTITY_MISMATCH
    )

    evidence = _evidence(packet)
    bad_human = _human(packet, evidence, actor_id="OTHER.HUMAN")
    wrapper = IperammortamentoPublicationApprovalInputV1(
        packet=packet,
        runner_envelope=runner,
        automated_review_evidence=evidence,
        human_attestation=bad_human,
    )
    with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
        _evaluate(wrapper)
    assert raised.value.code is IperammortamentoPublicationApprovalReasonCode.HUMAN_ACTOR_MISMATCH


def test_wrapper_and_outcome_are_strict_frozen_and_extra_forbid(chain) -> None:
    wrapper = _wrapper(chain)
    raw = json.loads(wrapper.model_dump_json())
    raw["extra"] = True
    with pytest.raises(ValidationError):
        IperammortamentoPublicationApprovalInputV1.model_validate(raw)
    outcome = _evaluate(wrapper)
    with pytest.raises(ValidationError):
        outcome.decision = ApprovalDecision.REJECT  # type: ignore[misc]
    raw_outcome = json.loads(outcome.model_dump_json())
    raw_outcome["outcome_sha256"] = "0" * 64
    with pytest.raises(ValidationError):
        IperammortamentoPublicationApprovalOutcomeV1.model_validate(raw_outcome)


def test_wrapper_rejects_missing_wrong_subclass_and_constructed_artifacts(chain) -> None:
    wrapper = _wrapper(chain)
    raw = wrapper.model_dump(mode="python")
    for hostile in (
        {key: value for key, value in raw.items() if key != "human_attestation"},
        {**raw, "automated_review_evidence": raw["human_attestation"]},
        {**raw, "extra": "artifact"},
    ):
        with pytest.raises(ValidationError):
            IperammortamentoPublicationApprovalInputV1.model_validate(hostile)

    class EvidenceSubclass(AutomatedReviewEvidenceV0):
        pass

    subclass = EvidenceSubclass.model_validate(
        wrapper.automated_review_evidence.model_dump(mode="python")
    )
    artifact_values = {
        "packet": wrapper.packet,
        "runner_envelope": wrapper.runner_envelope,
        "automated_review_evidence": wrapper.automated_review_evidence,
        "human_attestation": wrapper.human_attestation,
    }
    for hostile_wrapper in (
        IperammortamentoPublicationApprovalInputV1.model_construct(
            **{**artifact_values, "automated_review_evidence": subclass}
        ),
        IperammortamentoPublicationApprovalInputV1.model_construct(
            **{
                **artifact_values,
                "human_attestation": HumanApprovalAttestationV0.model_construct(
                    **{
                        **wrapper.human_attestation.model_dump(mode="python"),
                        "actor_id": "HOSTILE.HUMAN",
                    }
                ),
            }
        ),
    ):
        with pytest.raises(IperammortamentoPublicationApprovalError) as raised:
            _evaluate(hostile_wrapper)
        assert raised.value.code is (
            IperammortamentoPublicationApprovalReasonCode.INPUT_WRAPPER_INCOHERENT
        )


def test_record_metadata_is_outcome_hash_sensitive(chain) -> None:
    wrapper = _wrapper(chain)
    first = _evaluate(wrapper)
    second = _evaluate(
        wrapper,
        approval_record_id="IT.NAT.IPERAMM2026.APPROVAL.TEST.002",
    )
    assert first.outcome_sha256 != second.outcome_sha256


class _BinaryStdin:
    def __init__(self, payload: bytes, chunk_size: int | None = None) -> None:
        self.buffer = self
        self._stream = io.BytesIO(payload)
        self._chunk_size = chunk_size

    def read(self, size: int = -1) -> bytes:
        if self._chunk_size is not None:
            size = min(size, self._chunk_size)
        return self._stream.read(size)


class _WriteBuffer:
    def __init__(
        self,
        *,
        short: bool = False,
        error: BaseException | None = None,
        flush_error: BaseException | None = None,
    ) -> None:
        self.short = short
        self.error = error
        self.flush_error = flush_error
        self.calls = 0
        self.flush_calls = 0
        self.payloads: list[bytes] = []

    def write(self, payload: bytes) -> int:
        self.calls += 1
        self.payloads.append(payload)
        if self.error is not None:
            raise self.error
        return len(payload) - 1 if self.short else len(payload)

    def flush(self) -> None:
        self.flush_calls += 1
        if self.flush_error is not None:
            raise self.flush_error


class _BinaryStdout:
    def __init__(self, buffer: _WriteBuffer) -> None:
        self.buffer = buffer


def _cli_args(wrapper, **changes) -> tuple[str, ...]:
    values = {
        "presented_packet_sha256": EXPECTED_PACKET_SHA256,
        "expected_automated_evidence_sha256": wrapper.automated_review_evidence.evidence_sha256,
        "expected_human_attestation_sha256": wrapper.human_attestation.attestation_sha256,
        "expected_decision": wrapper.human_attestation.decision.value,
        "expected_automated_system_id": SYSTEM_ID,
        "expected_model_id": MODEL_ID,
        "approval_record_id": "IT.NAT.IPERAMM2026.APPROVAL.TEST.001",
        "recorded_at": "2026-08-17T11:36:00Z",
        "recorded_by": ACTOR,
    }
    values.update(changes)
    result: list[str] = []
    for key, value in values.items():
        result.extend((f"--{key.replace('_', '-')}", value))
    return tuple(result)


def _stdin(monkeypatch, payload: bytes, chunk_size: int | None = None) -> None:
    monkeypatch.setattr(approval_cli.sys, "stdin", _BinaryStdin(payload, chunk_size))


def test_cli_emits_canonical_completed_approve_and_reject(chain, monkeypatch, capsysbinary) -> None:
    for wrapper in (
        _wrapper(chain),
        _wrapper(chain, human_decision=ApprovalDecision.REJECT),
    ):
        payload = wrapper.model_dump_json(warnings="error").encode()
        assert len(payload) < approval_cli.MAX_STDIN_BYTES
        _stdin(monkeypatch, payload, chunk_size=17)
        assert approval_cli.main(_cli_args(wrapper)) == 0
        captured = capsysbinary.readouterr()
        assert captured.err == b""
        outcome = IperammortamentoPublicationApprovalOutcomeV1.model_validate_json(captured.out)
        assert outcome.decision is wrapper.human_attestation.decision
        assert captured.out == approval_cli._canonical_json(
            outcome.model_dump(mode="json", warnings="error")
        )


def test_nominal_stdout_uses_one_write_and_one_flush(chain, monkeypatch, capsys) -> None:
    wrapper = _wrapper(chain)
    buffer = _WriteBuffer()
    _stdin(monkeypatch, wrapper.model_dump_json().encode(), chunk_size=13)
    monkeypatch.setattr(approval_cli.sys, "stdout", _BinaryStdout(buffer))
    assert approval_cli.main(_cli_args(wrapper)) == 0
    assert buffer.calls == 1
    assert buffer.flush_calls == 1
    assert (
        IperammortamentoPublicationApprovalOutcomeV1.model_validate_json(
            buffer.payloads[0]
        ).decision
        is ApprovalDecision.APPROVE
    )
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    "mutation",
    (
        "record_metadata",
        "decision_status",
        "profile_assurance",
        "actor",
        "candidate",
        "report",
        "policy",
        "evaluation",
        "evidence",
        "attestation",
        "packet_binding",
    ),
)
def test_cli_rejects_each_hostile_post_core_record_without_stdout(
    chain, monkeypatch, capsysbinary, mutation
) -> None:
    wrapper = _wrapper(chain)
    real = generic_approval_module.evaluate_approval_governance
    calls = 0

    def tampered(*args, **kwargs):
        nonlocal calls
        calls += 1
        outcome = real(*args, **kwargs)
        assert outcome.approval_record is not None
        return ApprovalGovernanceOutcome(
            status=ApprovalGovernanceOutcomeStatus.COMPLETED,
            approval_record=_hostile_record(outcome.approval_record, mutation),
            blocking_findings=(),
        )

    monkeypatch.setattr(approval_module, "evaluate_approval_governance", tampered)
    _stdin(monkeypatch, wrapper.model_dump_json(warnings="error").encode())
    assert approval_cli.main(_cli_args(wrapper)) == 1
    captured = capsysbinary.readouterr()
    assert calls == 1
    assert captured.out == b""
    assert captured.err == (approval_cli.STATIC_ERROR + "\n").encode()
    assert b"HOSTILE" not in captured.err
    assert b"Traceback" not in captured.err


def test_cli_decision_block_uses_exit_two_and_zero_core_calls(
    chain, monkeypatch, capsysbinary
) -> None:
    wrapper = _wrapper(
        chain,
        evidence_decision=ApprovalDecision.REJECT,
        human_decision=ApprovalDecision.APPROVE,
    )
    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise AssertionError

    monkeypatch.setattr(approval_module, "evaluate_approval_governance", forbidden)
    _stdin(monkeypatch, wrapper.model_dump_json().encode())
    assert approval_cli.main(_cli_args(wrapper)) == 2
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (approval_cli.STATIC_BLOCKED + "\n").encode()
    assert calls == 0


@pytest.mark.parametrize(
    "payload",
    (
        b"",
        codecs.BOM_UTF8 + b"{}",
        b'{"packet":NaN}',
        b'{"packet":1.0}',
        b'{"packet":1e2}',
        b'{"packet":{},"packet":{}}',
        b"{}{}",
        b'{"value":' + b"9" * (approval_cli.MAX_INTEGER_DIGITS + 1) + b"}",
    ),
)
def test_cli_rejects_hostile_json_with_static_error(monkeypatch, capsysbinary, payload) -> None:
    _stdin(monkeypatch, payload)
    assert approval_cli.main(()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (approval_cli.STATIC_ERROR + "\n").encode()


def test_json_depth_node_and_size_boundaries(monkeypatch) -> None:
    nested: object = 0
    for _ in range(approval_cli.MAX_JSON_DEPTH - 1):
        nested = [nested]
    approval_cli._validate_json_complexity(nested)
    with pytest.raises(ValueError):
        approval_cli._validate_json_complexity([nested])
    approval_cli._validate_json_complexity([0] * (approval_cli.MAX_JSON_NODES - 1))
    with pytest.raises(ValueError):
        approval_cli._validate_json_complexity([0] * approval_cli.MAX_JSON_NODES)
    exact = b"{}" + b" " * (approval_cli.MAX_STDIN_BYTES - 2)
    _stdin(monkeypatch, exact, chunk_size=19)
    assert approval_cli._read_bounded_stdin() == exact
    _stdin(monkeypatch, exact + b"x", chunk_size=19)
    with pytest.raises(ValueError):
        approval_cli._read_bounded_stdin()


def test_integer_digit_boundaries_are_sign_agnostic() -> None:
    assert approval_cli._bounded_integer("9" * 100) == int("9" * 100)
    assert approval_cli._bounded_integer("-" + "9" * 100) == -int("9" * 100)
    for value in ("9" * 101, "-" + "9" * 101):
        with pytest.raises(ValueError):
            approval_cli._bounded_integer(value)


@pytest.mark.parametrize(
    "payload",
    (
        b'{"packet":Infinity}',
        b'{"packet":-Infinity}',
        b"\xff",
        b'{"outer":{"value":1,"value":2}}',
        b"null",
        b"[]",
        b"1",
        b"{} trailing",
    ),
)
def test_additional_hostile_json_is_static(monkeypatch, capsysbinary, payload) -> None:
    _stdin(monkeypatch, payload)
    assert approval_cli.main(()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (approval_cli.STATIC_ERROR + "\n").encode()


def test_trailing_whitespace_is_accepted_by_transport(chain, monkeypatch, capsysbinary) -> None:
    wrapper = _wrapper(chain)
    _stdin(monkeypatch, wrapper.model_dump_json().encode() + b" \r\n\t")
    assert approval_cli.main(_cli_args(wrapper)) == 0
    assert capsysbinary.readouterr().err == b""


@pytest.mark.parametrize("error", (RecursionError(), ValueError("hostile payload")))
def test_parser_recursion_and_value_errors_are_static(monkeypatch, capsysbinary, error) -> None:
    _stdin(monkeypatch, b"{}")

    def failed(*args, **kwargs):
        raise error

    monkeypatch.setattr(approval_cli.json, "loads", failed)
    assert approval_cli.main(()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (approval_cli.STATIC_ERROR + "\n").encode()
    assert b"hostile payload" not in captured.err


def test_stdout_exact_limit_and_plus_one(monkeypatch) -> None:
    def exact(*args, **kwargs):
        return "x" * (approval_cli.MAX_STDOUT_BYTES - 1)

    monkeypatch.setattr(approval_cli.json, "dumps", exact)
    assert len(approval_cli._canonical_json({})) == approval_cli.MAX_STDOUT_BYTES

    def over(*args, **kwargs):
        return "x" * approval_cli.MAX_STDOUT_BYTES

    monkeypatch.setattr(approval_cli.json, "dumps", over)
    with pytest.raises(ValueError):
        approval_cli._canonical_json({})


@pytest.mark.parametrize(
    "buffer",
    (
        _WriteBuffer(short=True),
        _WriteBuffer(error=OSError()),
        _WriteBuffer(flush_error=OSError()),
    ),
)
def test_stdout_short_write_or_error_has_no_retry(chain, monkeypatch, capsys, buffer) -> None:
    wrapper = _wrapper(chain)
    _stdin(monkeypatch, wrapper.model_dump_json().encode())
    monkeypatch.setattr(approval_cli.sys, "stdout", _BinaryStdout(buffer))
    assert approval_cli.main(_cli_args(wrapper)) == 1
    assert buffer.calls == 1
    assert capsys.readouterr().err == approval_cli.STATIC_ERROR + "\n"


def test_unavailable_stderr_does_not_leak_or_raise(chain, monkeypatch) -> None:
    class BrokenStderr:
        def write(self, payload):
            raise OSError("stderr unavailable")

    wrapper = _wrapper(chain)
    buffer = _WriteBuffer(short=True)
    _stdin(monkeypatch, wrapper.model_dump_json().encode())
    monkeypatch.setattr(approval_cli.sys, "stdout", _BinaryStdout(buffer))
    monkeypatch.setattr(approval_cli.sys, "stderr", BrokenStderr())
    assert approval_cli.main(_cli_args(wrapper)) == 1
    assert buffer.calls == 1


@pytest.mark.parametrize("error", (KeyboardInterrupt(), SystemExit(7)))
def test_process_control_exceptions_propagate(chain, monkeypatch, error) -> None:
    wrapper = _wrapper(chain)

    def interrupted(*args, **kwargs):
        raise error

    monkeypatch.setattr(
        approval_cli,
        "evaluate_iperammortamento_publication_approval",
        interrupted,
    )
    _stdin(monkeypatch, wrapper.model_dump_json().encode())
    with pytest.raises(type(error)):
        approval_cli.main(_cli_args(wrapper))


@pytest.mark.parametrize("error_type", (KeyboardInterrupt, SystemExit))
@pytest.mark.parametrize("stage", ("write", "flush"))
def test_stdout_process_control_exceptions_propagate_without_stderr(
    chain, monkeypatch, capsys, error_type, stage
) -> None:
    wrapper = _wrapper(chain)
    error = error_type(7) if error_type is SystemExit else error_type()
    buffer = _WriteBuffer(
        error=error if stage == "write" else None,
        flush_error=error if stage == "flush" else None,
    )
    _stdin(monkeypatch, wrapper.model_dump_json(warnings="error").encode())
    monkeypatch.setattr(approval_cli.sys, "stdout", _BinaryStdout(buffer))
    with pytest.raises(error_type) as raised:
        approval_cli.main(_cli_args(wrapper))
    assert raised.value is error
    assert buffer.calls == 1
    assert buffer.flush_calls == (1 if stage == "flush" else 0)
    assert capsys.readouterr().err == ""


def test_nominal_wrapper_complexity_and_size_have_margin(chain) -> None:
    raw = json.loads(_wrapper(chain).model_dump_json())
    nodes = 0
    maximum_depth = 0
    stack = [(raw, 1)]
    while stack:
        current, depth = stack.pop()
        nodes += 1
        maximum_depth = max(maximum_depth, depth)
        if type(current) is dict:
            stack.extend((item, depth + 1) for item in current.values())
        elif type(current) is list:
            stack.extend((item, depth + 1) for item in current)
    assert maximum_depth < approval_cli.MAX_JSON_DEPTH
    assert nodes < approval_cli.MAX_JSON_NODES
    assert len(json.dumps(raw, separators=(",", ":")).encode()) < approval_cli.MAX_STDIN_BYTES


def test_boundary_does_not_persist_in_temporary_working_directory(
    chain, tmp_path, monkeypatch
) -> None:
    marker = tmp_path / "existing-marker.txt"
    marker.write_bytes(b"unchanged\n")

    def inventory() -> dict[str, str]:
        return {
            path.relative_to(tmp_path).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(item for item in tmp_path.rglob("*") if item.is_file())
        }

    before = inventory()
    monkeypatch.chdir(tmp_path)
    _evaluate(_wrapper(chain))
    assert inventory() == before


def _file_inventory(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(item for item in root.rglob("*") if item.is_file())
    }


def test_real_subprocess_pipe_pr42_through_pr46_approve_and_reject(
    tmp_path: Path,
) -> None:
    controlled_root = tmp_path / "controlled"
    controlled_api = controlled_root / "apps" / "api"
    controlled_pack = (
        controlled_root / "rule-packs" / "it" / "national" / "iperammortamento-2026-2028"
    )
    pr46_cwd = controlled_root / "run" / "pr46"
    shutil.copytree(
        REPOSITORY_ROOT / "apps" / "api" / "app",
        controlled_api / "app",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copytree(
        PACK_ROOT,
        controlled_pack,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    pr46_cwd.mkdir(parents=True)
    assert not (pr46_cwd / "rule-packs").exists()
    before = _file_inventory(controlled_root)
    env = {
        **os.environ,
        "PYTHONPATH": str(controlled_api),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    commands = (
        (
            sys.executable,
            "-m",
            "app.api.rule_packs.iperammortamento_candidate_snapshot_cli",
            "--pack-root",
            str(controlled_pack),
            "--candidate-id",
            CANDIDATE_ID,
            "--created-at",
            "2026-08-17T11:30:00Z",
            "--created-by",
            ACTOR,
        ),
        (
            sys.executable,
            "-m",
            "app.api.rule_packs.iperammortamento_runner_cli",
            "--expected-candidate-id",
            CANDIDATE_ID,
            "--expected-candidate-sha256",
            EXPECTED_CANDIDATE_SHA256,
            "--run-id",
            RUN_ID,
            "--executed-at",
            "2026-08-17T11:31:00Z",
            "--executed-by",
            ACTOR,
        ),
        (
            sys.executable,
            "-m",
            "app.api.rule_packs.iperammortamento_publication_readiness_cli",
            "--expected-candidate-id",
            CANDIDATE_ID,
            "--expected-candidate-sha256",
            EXPECTED_CANDIDATE_SHA256,
            "--expected-run-id",
            RUN_ID,
            "--expected-test-report-sha256",
            EXPECTED_TEST_REPORT_SHA256,
            "--expected-executed-at",
            "2026-08-17T11:31:00Z",
            "--expected-executed-by",
            ACTOR,
            "--evaluation-id",
            "IT.NAT.IPERAMM2026.READINESS.001",
            "--evaluated-at",
            "2026-08-17T11:32:00Z",
            "--evaluated-by",
            ACTOR,
        ),
        (
            sys.executable,
            "-m",
            "app.api.rule_packs.iperammortamento_final_review_packet_cli",
            "--expected-candidate-sha256",
            EXPECTED_CANDIDATE_SHA256,
            "--expected-artifact-set-sha256",
            EXPECTED_ARTIFACT_SET_SHA256,
            "--expected-test-report-sha256",
            EXPECTED_TEST_REPORT_SHA256,
            "--expected-execution-vector-sha256",
            EXPECTED_EXECUTION_VECTOR_SHA256,
            "--expected-policy-sha256",
            EXPECTED_POLICY_SHA256,
            "--expected-evaluation-sha256",
            EXPECTED_EVALUATION_SHA256,
            "--expected-readiness-sha256",
            EXPECTED_READINESS_SHA256,
            "--packet-id",
            "IT.NAT.IPERAMM2026.FINAL-REVIEW-PACKET.001",
            "--prepared-at",
            "2026-08-17T11:33:00Z",
            "--prepared-by",
            ACTOR,
            "--accountable-publisher-id",
            ACTOR,
            "--automated-reviewer-id",
            EXPECTED_AUTOMATED_REVIEWER_ID,
        ),
    )
    payload: bytes | None = None
    processes: list[subprocess.CompletedProcess[bytes]] = []
    for index, command in enumerate(commands):
        process = subprocess.run(
            command,
            cwd=controlled_api if index < 3 else pr46_cwd,
            env=env,
            input=payload,
            capture_output=True,
            check=False,
        )
        processes.append(process)
        payload = process.stdout
    for process in processes:
        assert process.returncode == 0
        assert process.stderr == b""
        json.loads(process.stdout.decode("utf-8", errors="strict"))
    packet_bytes = processes[3].stdout
    packet = IperammortamentoFinalReviewPacketV0.model_validate_json(packet_bytes)
    runner = IperammortamentoRunnerEnvelope.model_validate_json(processes[1].stdout)
    assert packet.packet_sha256 == EXPECTED_PACKET_SHA256

    outcomes: dict[
        tuple[ApprovalDecision, ApprovalDecision],
        IperammortamentoPublicationApprovalOutcomeV1,
    ] = {}
    truth_table = (
        (ApprovalDecision.APPROVE, ApprovalDecision.APPROVE, 0),
        (ApprovalDecision.APPROVE, ApprovalDecision.REJECT, 0),
        (ApprovalDecision.REJECT, ApprovalDecision.REJECT, 0),
        (ApprovalDecision.REJECT, ApprovalDecision.APPROVE, 2),
    )
    for evidence_decision, human_decision, expected_exit in truth_table:
        evidence = _evidence(packet, decision=evidence_decision)
        human = _human(packet, evidence, decision=human_decision)
        wrapper = IperammortamentoPublicationApprovalInputV1(
            packet=IperammortamentoFinalReviewPacketV0.model_validate_json(packet_bytes),
            runner_envelope=runner,
            automated_review_evidence=evidence,
            human_attestation=human,
        )
        wrapper_bytes = wrapper.model_dump_json(warnings="error").encode("utf-8")
        process = subprocess.run(
            (
                sys.executable,
                "-m",
                "app.api.rule_packs.iperammortamento_publication_approval_cli",
                *_cli_args(wrapper),
            ),
            cwd=pr46_cwd,
            env=env,
            input=wrapper_bytes,
            capture_output=True,
            check=False,
        )
        assert process.returncode == expected_exit
        if expected_exit == 2:
            assert process.stdout == b""
            assert process.stderr == (approval_cli.STATIC_BLOCKED + os.linesep).encode()
            continue
        assert process.stderr == b""
        raw = json.loads(process.stdout.decode("utf-8", errors="strict"))
        assert type(raw) is dict
        outcome = IperammortamentoPublicationApprovalOutcomeV1.model_validate_json(process.stdout)
        assert outcome.packet.model_dump_json(warnings="error") == packet.model_dump_json(
            warnings="error"
        )
        outcomes[(evidence_decision, human_decision)] = outcome
    approve = outcomes[(ApprovalDecision.APPROVE, ApprovalDecision.APPROVE)]
    reject_after_approve = outcomes[(ApprovalDecision.APPROVE, ApprovalDecision.REJECT)]
    reject_after_reject = outcomes[(ApprovalDecision.REJECT, ApprovalDecision.REJECT)]
    approve_record = approve.approval_governance_outcome.approval_record
    reject_approve_record = reject_after_approve.approval_governance_outcome.approval_record
    reject_reject_record = reject_after_reject.approval_governance_outcome.approval_record
    assert approve_record is not None and approve_record.status is ApprovalRecordV1Status.APPROVED
    assert approve_record.final_review_packet_sha256 == EXPECTED_PACKET_SHA256
    assert reject_approve_record is not None
    assert reject_approve_record.status is ApprovalRecordV1Status.NOT_APPROVED
    assert reject_reject_record is not None
    assert reject_reject_record.status is ApprovalRecordV1Status.NOT_APPROVED
    assert approve.outcome_sha256 == APPROVE_OUTCOME_SHA256
    assert reject_after_approve.outcome_sha256 == REJECT_APPROVE_EVIDENCE_SHA256
    assert reject_after_reject.outcome_sha256 == REJECT_REJECT_EVIDENCE_SHA256
    assert before == _file_inventory(controlled_root)
    assert list(pr46_cwd.iterdir()) == []
    shutil.rmtree(controlled_root)
    assert not controlled_root.exists()
