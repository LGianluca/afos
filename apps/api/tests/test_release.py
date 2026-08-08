from __future__ import annotations

import hashlib
import json
from datetime import datetime

import pytest
from rule_pack_builders import (
    completed_approval_record,
    completed_policy_evaluation,
    completed_publication_release,
    completed_test_report,
    prepared_candidate,
    valid_approval_attestation,
    valid_publication_policy,
)

import afos_api.rule_packs.release as release_module
from afos_api.rule_packs import build_publication_release, evaluate_approval_record
from afos_api.rule_packs.approval_hashes import (
    approval_attestation_record_sha256,
    approval_record_record_sha256,
)
from afos_api.rule_packs.approval_models import (
    ApprovalAttestationV0,
    ApprovalDecision,
    ApprovalRecord,
    ApprovalRecordOutcomeStatus,
    ApprovalRole,
)
from afos_api.rule_packs.publication_policy_hashes import (
    publication_policy_evaluation_record_sha256,
)
from afos_api.rule_packs.publication_policy_models import (
    PublicationPolicyDecision,
    PublicationPolicyEvaluation,
    PublicationPolicyOutcomeStatus,
)
from afos_api.rule_packs.release_models import (
    BLOCKING_MESSAGES,
    PublicationReleaseBlockingReasonCode,
    PublicationReleaseOutcomeStatus,
    PublicationReleaseViolationCode,
)
from afos_api.rule_packs.runner_hashes import (
    test_report_record_sha256 as compute_test_report_record_sha256,
)
from afos_api.rule_packs.runner_models import TestRunReport
from afos_api.rules.models import BindingLevel, LifecycleStatus


def _chain(tmp_path, *, second_rule: bool = False, policy_changes=None):
    candidate = prepared_candidate(tmp_path / "pack", second_rule=second_rule)
    report = completed_test_report(candidate)
    policy = valid_publication_policy(**(policy_changes or {}))
    evaluation = completed_policy_evaluation(candidate, report, policy)
    approval = completed_approval_record(candidate, report, policy, evaluation)
    return candidate, report, policy, evaluation, approval


def _build(chain, **metadata):
    candidate, report, policy, evaluation, approval = chain
    values = {
        "release_id": "release-001",
        "released_at": "2026-07-31T15:00:00Z",
        "released_by": "release-manager-id",
        "decision_record_id": "release-decision-001",
    }
    values.update(metadata)
    return build_publication_release(
        candidate, report, policy, evaluation, approval, **values
    )


def _rehash_attestation(payload):
    payload["attestation_sha256"] = approval_attestation_record_sha256(
        **{key: value for key, value in payload.items() if key != "attestation_sha256"}
    )
    return ApprovalAttestationV0.model_validate_json(json.dumps(payload))


def _rebind_approval(
    approval,
    *,
    evaluation=None,
    candidate_sha256=None,
    test_report_sha256=None,
):
    payload = approval.model_dump(mode="json")
    if evaluation is not None:
        payload["policy_evaluation_sha256"] = evaluation.policy_evaluation_sha256
        payload["policy_evaluation_decision"] = evaluation.decision.value
        if evaluation.decision is PublicationPolicyDecision.NOT_SATISFIED:
            payload["decision"] = "NOT_APPROVED"
            payload["violations"] = [
                {
                    "reason_code": "POLICY_EVALUATION_NOT_SATISFIED",
                    "message": "publication policy evaluation is not satisfied",
                    "subject_role": None,
                }
            ]
    if candidate_sha256 is not None:
        payload["candidate_sha256"] = candidate_sha256
    if test_report_sha256 is not None:
        payload["test_report_sha256"] = test_report_sha256
    attestations = []
    for item in payload["attestations"]:
        if evaluation is not None:
            item["policy_evaluation_sha256"] = evaluation.policy_evaluation_sha256
        if candidate_sha256 is not None:
            item["candidate_sha256"] = candidate_sha256
        if test_report_sha256 is not None:
            item["test_report_sha256"] = test_report_sha256
        attestations.append(_rehash_attestation(item).model_dump(mode="json"))
    payload["attestations"] = attestations
    payload["approval_record_sha256"] = approval_record_record_sha256(
        **{key: value for key, value in payload.items() if key != "approval_record_sha256"}
    )
    return ApprovalRecord.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize("second_rule", [False, True])
def test_releases_one_or_more_rules_without_mutating_candidate(tmp_path, second_rule):
    chain = _chain(tmp_path, second_rule=second_rule)
    candidate = chain[0]
    before = candidate.model_dump_json()

    outcome = _build(chain)

    assert outcome.status is PublicationReleaseOutcomeStatus.RELEASED
    assert outcome.rule_pack_release is not None
    assert outcome.executable_rule_pack is not None
    assert (
        candidate.draft_pack_semantic_sha256
        == outcome.rule_pack_release.draft_pack_semantic_sha256
        == outcome.executable_rule_pack.draft_pack_semantic_sha256
    )
    assert len(outcome.executable_rule_pack.entries) == (2 if second_rule else 1)
    assert candidate.model_dump_json() == before
    assert all(
        item.rule.lifecycle_status is LifecycleStatus.APPROVED
        and item.rule.binding_level is BindingLevel.VALIDATED
        and item.rule.is_executable
        for item in outcome.executable_rule_pack.entries
    )
    assert all(
        item.rule.lifecycle_status is LifecycleStatus.DRAFT
        and item.rule.binding_level is BindingLevel.UNVALIDATED
        and not item.rule.is_executable
        for item in candidate.rules
    )


def test_authentic_not_satisfied_policy_is_not_released(tmp_path):
    chain = _chain(tmp_path, policy_changes={"minimum_aggregate_case_count": 1})
    assert chain[3].decision is PublicationPolicyDecision.NOT_SATISFIED

    outcome = _build(chain)

    assert outcome.status is PublicationReleaseOutcomeStatus.NOT_RELEASED
    assert outcome.rule_pack_release is None
    assert outcome.executable_rule_pack is None
    assert tuple(item.reason_code for item in outcome.release_violations) == (
        PublicationReleaseViolationCode.APPROVAL_RECORD_NOT_APPROVED,
        PublicationReleaseViolationCode.POLICY_EVALUATION_NOT_SATISFIED,
    )


def test_authentic_rejected_approval_is_not_released(tmp_path):
    candidate, report, policy, evaluation, _ = _chain(tmp_path)
    owner = valid_approval_attestation(candidate, report, policy, evaluation)
    reviewer = valid_approval_attestation(
        candidate,
        report,
        policy,
        evaluation,
        attestation_id="attestation-reviewer-001",
        role=ApprovalRole.INDEPENDENT_REVIEWER,
        decision=ApprovalDecision.REJECT,
        actor_id="reviewer-id",
        decision_record_id="decision-reviewer-001",
    )
    approval_outcome = evaluate_approval_record(
        candidate,
        report,
        policy,
        evaluation,
        (owner, reviewer),
        approval_record_id="approval-record-rejected",
        recorded_at="2026-07-31T14:00:00Z",
        recorded_by="approval-recorder-id",
    )
    assert approval_outcome.approval_record is not None

    outcome = build_publication_release(
        candidate,
        report,
        policy,
        evaluation,
        approval_outcome.approval_record,
        release_id="release-001",
        released_at="2026-07-31T15:00:00Z",
        released_by="release-manager-id",
        decision_record_id="release-decision-001",
    )

    assert outcome.status is PublicationReleaseOutcomeStatus.NOT_RELEASED
    assert tuple(item.reason_code for item in outcome.release_violations) == (
        PublicationReleaseViolationCode.APPROVAL_RECORD_NOT_APPROVED,
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("release_id", ""),
        ("release_id", "è"),
        ("release_id", "a" * 101),
        ("released_at", "2026-07-31T15:00:00+00:00"),
        ("released_at", "2026-07-31T15:00:00.1Z"),
        ("released_at", "2026-02-30T15:00:00Z"),
        ("released_at", datetime(2026, 7, 31, 15, 0, 0)),
    ],
)
def test_invalid_release_metadata_is_blocked(tmp_path, field, value):
    outcome = _build(_chain(tmp_path), **{field: value})
    assert outcome.status is PublicationReleaseOutcomeStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is (
        PublicationReleaseBlockingReasonCode.RELEASE_METADATA_INVALID
    )


@pytest.mark.parametrize(
    "released_at",
    ["2026-07-31T13:59:59Z", "2026-07-31T13:15:00Z"],
)
def test_release_time_before_record_or_attestation_is_blocked(tmp_path, released_at):
    outcome = _build(_chain(tmp_path), released_at=released_at)
    assert outcome.blocking_findings[0].reason_code is (
        PublicationReleaseBlockingReasonCode.RELEASE_TIME_INCOHERENT
    )


@pytest.mark.parametrize(
    ("index", "code"),
    [
        (0, PublicationReleaseBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT),
        (1, PublicationReleaseBlockingReasonCode.INPUT_TEST_REPORT_INCOHERENT),
        (2, PublicationReleaseBlockingReasonCode.INPUT_POLICY_INCOHERENT),
        (3, PublicationReleaseBlockingReasonCode.INPUT_POLICY_EVALUATION_INCOHERENT),
        (4, PublicationReleaseBlockingReasonCode.INPUT_APPROVAL_RECORD_INCOHERENT),
    ],
)
def test_each_incoherent_input_is_blocked_without_partial_artifacts(tmp_path, index, code):
    chain = list(_chain(tmp_path))
    field_name = next(iter(type(chain[index]).model_fields))
    chain[index] = chain[index].model_copy(update={field_name: None})

    outcome = _build(tuple(chain))

    assert outcome.status is PublicationReleaseOutcomeStatus.BLOCKED
    assert outcome.rule_pack_release is None
    assert outcome.executable_rule_pack is None
    assert outcome.blocking_findings[0].reason_code is code


@pytest.mark.parametrize(
    ("boundary", "hostile_field", "code", "completed_status", "artifact_field"),
    [
        (
            "evaluate_publication_policy",
            "call",
            PublicationReleaseBlockingReasonCode.POLICY_EVALUATION_REPLAY_MISMATCH,
            PublicationPolicyOutcomeStatus.COMPLETED,
            "evaluation",
        ),
        (
            "evaluate_publication_policy",
            "status",
            PublicationReleaseBlockingReasonCode.POLICY_EVALUATION_REPLAY_MISMATCH,
            PublicationPolicyOutcomeStatus.COMPLETED,
            "evaluation",
        ),
        (
            "evaluate_publication_policy",
            "artifact",
            PublicationReleaseBlockingReasonCode.POLICY_EVALUATION_REPLAY_MISMATCH,
            PublicationPolicyOutcomeStatus.COMPLETED,
            "evaluation",
        ),
        (
            "evaluate_approval_record",
            "call",
            PublicationReleaseBlockingReasonCode.APPROVAL_RECORD_REPLAY_MISMATCH,
            ApprovalRecordOutcomeStatus.COMPLETED,
            "approval_record",
        ),
        (
            "evaluate_approval_record",
            "status",
            PublicationReleaseBlockingReasonCode.APPROVAL_RECORD_REPLAY_MISMATCH,
            ApprovalRecordOutcomeStatus.COMPLETED,
            "approval_record",
        ),
        (
            "evaluate_approval_record",
            "artifact",
            PublicationReleaseBlockingReasonCode.APPROVAL_RECORD_REPLAY_MISMATCH,
            ApprovalRecordOutcomeStatus.COMPLETED,
            "approval_record",
        ),
    ],
    ids=(
        "policy-call",
        "policy-status-property",
        "policy-evaluation-property",
        "approval-call",
        "approval-status-property",
        "approval-record-property",
    ),
)
def test_hostile_replay_boundaries_are_sanitized(
    tmp_path,
    monkeypatch,
    boundary,
    hostile_field,
    code,
    completed_status,
    artifact_field,
):
    marker = f"C:/customer/{boundary}-{hostile_field}-secret.yaml"
    accesses = {"status": 0, "artifact": 0}

    class HostileOutcome:
        @property
        def status(self):
            accesses["status"] += 1
            if hostile_field == "status":
                raise RuntimeError(marker)
            return completed_status

        def __getattr__(self, name):
            if name != artifact_field:
                raise AttributeError(name)
            accesses["artifact"] += 1
            raise RuntimeError(marker)

    def hostile_replay(*args, **kwargs):
        if hostile_field == "call":
            raise RuntimeError(marker)
        return HostileOutcome()

    monkeypatch.setattr(release_module, boundary, hostile_replay)
    outcome = _build(_chain(tmp_path))
    assert outcome.status is PublicationReleaseOutcomeStatus.BLOCKED
    assert outcome.rule_pack_release is None
    assert outcome.executable_rule_pack is None
    assert outcome.release_violations == ()
    assert outcome.blocking_findings[0].reason_code is code
    assert outcome.blocking_findings[0].message == BLOCKING_MESSAGES[code]
    assert accesses["status"] == (0 if hostile_field == "call" else 1)
    assert accesses["artifact"] == (1 if hostile_field == "artifact" else 0)
    assert marker not in outcome.model_dump_json()


def test_foreign_object_is_blocked_without_leaking_property_error(tmp_path):
    class Foreign:
        @property
        def model_dump_json(self):
            raise RuntimeError("sensitive-path")

    chain = list(_chain(tmp_path))
    chain[0] = Foreign()
    outcome = _build(tuple(chain))
    assert outcome.blocking_findings[0].reason_code is (
        PublicationReleaseBlockingReasonCode.INPUT_CANDIDATE_INCOHERENT
    )
    assert "sensitive" not in outcome.model_dump_json()


def test_approval_for_another_candidate_is_blocked(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    chain_a = _chain(tmp_path / "a")
    chain_b = _chain(tmp_path / "b", second_rule=True)
    mixed = (*chain_a[:4], chain_b[4])
    outcome = _build(mixed)
    assert outcome.blocking_findings[0].reason_code is (
        PublicationReleaseBlockingReasonCode.ARTIFACT_IDENTITY_MISMATCH
    )


@pytest.mark.parametrize(
    ("symbol", "code"),
    [
        (
            "_promote_rule",
            PublicationReleaseBlockingReasonCode.RULE_PROMOTION_FAILED,
        ),
        (
            "executable_rule_catalog_sha256",
            PublicationReleaseBlockingReasonCode.EXECUTABLE_CATALOG_BUILD_FAILED,
        ),
        (
            "rule_pack_release_record_sha256",
            PublicationReleaseBlockingReasonCode.RELEASE_BUILD_FAILED,
        ),
        (
            "executable_rule_pack_record_sha256",
            PublicationReleaseBlockingReasonCode.EXECUTABLE_RULE_PACK_BUILD_FAILED,
        ),
    ],
)
def test_each_release_build_stage_is_fail_closed_and_sanitized(
    tmp_path, monkeypatch, symbol, code
):
    marker = f"C:/customer/{symbol}-private.yaml"

    def fail(*args, **kwargs):
        raise RuntimeError(marker)

    monkeypatch.setattr(release_module, symbol, fail)
    outcome = _build(_chain(tmp_path))
    assert outcome.status is PublicationReleaseOutcomeStatus.BLOCKED
    assert outcome.rule_pack_release is None
    assert outcome.executable_rule_pack is None
    assert outcome.release_violations == ()
    assert outcome.blocking_findings[0].reason_code is code
    assert marker not in outcome.model_dump_json()


def test_hash_coherent_semantic_policy_evaluation_attack_is_rejected_by_replay(
    tmp_path,
):
    candidate, report, policy, evaluation, approval = _chain(tmp_path)
    payload = evaluation.model_dump(mode="json")
    payload["evidence"]["test_report_status"] = "FAILED"
    payload["decision"] = "NOT_SATISFIED"
    payload["violations"] = [
        {
            "reason_code": "TEST_REPORT_NOT_PASSED",
            "message": "test report is not passed",
            "subject_id": None,
        }
    ]
    payload["policy_evaluation_sha256"] = publication_policy_evaluation_record_sha256(
        **{key: value for key, value in payload.items() if key != "policy_evaluation_sha256"}
    )
    tampered_evaluation = PublicationPolicyEvaluation.model_validate_json(
        json.dumps(payload)
    )
    tampered_approval = _rebind_approval(
        approval, evaluation=tampered_evaluation
    )

    outcome = _build(
        (candidate, report, policy, tampered_evaluation, tampered_approval)
    )
    assert outcome.status is PublicationReleaseOutcomeStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is (
        PublicationReleaseBlockingReasonCode.POLICY_EVALUATION_REPLAY_MISMATCH
    )


def test_hash_coherent_semantic_approval_attack_is_rejected_by_cross_binding(tmp_path):
    candidate, report, policy, evaluation, approval = _chain(tmp_path)
    alternate_candidate_sha256 = hashlib.sha256(b"alternate-candidate").hexdigest()
    tampered_approval = _rebind_approval(
        approval, candidate_sha256=alternate_candidate_sha256
    )
    assert tampered_approval.approval_record_sha256 != approval.approval_record_sha256

    outcome = _build(
        (candidate, report, policy, evaluation, tampered_approval)
    )
    assert outcome.status is PublicationReleaseOutcomeStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is (
        PublicationReleaseBlockingReasonCode.ARTIFACT_IDENTITY_MISMATCH
    )


def test_valid_candidate_and_report_with_different_catalogs_block_before_promotion(
    tmp_path, monkeypatch
):
    (tmp_path / "one").mkdir()
    (tmp_path / "two").mkdir()
    candidate_one, report_one, policy, evaluation_one, approval_one = _chain(
        tmp_path / "one"
    )
    candidate_two = prepared_candidate(tmp_path / "two" / "pack", second_rule=True)
    assert len(report_one.candidate_rules) == 1
    assert len(candidate_two.rules) == 2

    report_payload = report_one.model_dump(mode="json")
    report_payload["candidate_sha256"] = candidate_two.candidate_sha256
    report_payload["test_report_sha256"] = compute_test_report_record_sha256(
        **{key: value for key, value in report_payload.items() if key != "test_report_sha256"}
    )
    report_with_other_catalog = TestRunReport.model_validate_json(
        json.dumps(report_payload)
    )

    evaluation_payload = evaluation_one.model_dump(mode="json")
    evaluation_payload["candidate_sha256"] = candidate_two.candidate_sha256
    evaluation_payload["test_report_sha256"] = (
        report_with_other_catalog.test_report_sha256
    )
    evaluation_payload["evidence"]["candidate_sha256"] = (
        candidate_two.candidate_sha256
    )
    evaluation_payload["evidence"]["test_report_sha256"] = (
        report_with_other_catalog.test_report_sha256
    )
    evaluation_payload["policy_evaluation_sha256"] = (
        publication_policy_evaluation_record_sha256(
            **{
                key: value
                for key, value in evaluation_payload.items()
                if key != "policy_evaluation_sha256"
            }
        )
    )
    evaluation_with_other_catalog = PublicationPolicyEvaluation.model_validate_json(
        json.dumps(evaluation_payload)
    )
    approval_with_other_catalog = _rebind_approval(
        approval_one,
        evaluation=evaluation_with_other_catalog,
        candidate_sha256=candidate_two.candidate_sha256,
        test_report_sha256=report_with_other_catalog.test_report_sha256,
    )
    promotion_calls = 0

    def observe_promotion(*args, **kwargs):
        nonlocal promotion_calls
        promotion_calls += 1
        raise AssertionError("promotion must not run")

    monkeypatch.setattr(release_module, "_promote_rule", observe_promotion)
    outcome = _build(
        (
            candidate_two,
            report_with_other_catalog,
            policy,
            evaluation_with_other_catalog,
            approval_with_other_catalog,
        )
    )
    assert outcome.status is PublicationReleaseOutcomeStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is (
        PublicationReleaseBlockingReasonCode.CANDIDATE_REPORT_CATALOG_MISMATCH
    )
    assert promotion_calls == 0
    assert outcome.rule_pack_release is None
    assert outcome.executable_rule_pack is None


def test_release_boundary_does_not_call_rule_engine_or_runner(tmp_path, monkeypatch):
    import afos_api.rule_packs.runner as runner
    import afos_api.rule_packs.runner_models as runner_models
    import afos_api.rules.engine as engine

    chain = _chain(tmp_path)

    def forbidden(*args, **kwargs):
        raise AssertionError("runtime call is forbidden")

    monkeypatch.setattr(engine, "evaluate_rule", forbidden)
    monkeypatch.setattr(engine, "aggregate_results", forbidden)
    monkeypatch.setattr(runner_models, "aggregate_results", forbidden)
    monkeypatch.setattr(runner, "run_candidate_tests", forbidden)
    outcome = _build(chain)
    assert outcome.status is PublicationReleaseOutcomeStatus.RELEASED


def test_release_output_contains_no_upstream_payloads_or_paths(tmp_path):
    outcome = completed_publication_release(*_chain(tmp_path))
    payload = outcome.model_dump_json()
    for forbidden in ("facts", "observations", "manifest.yaml", "rules/"):
        assert forbidden not in payload
