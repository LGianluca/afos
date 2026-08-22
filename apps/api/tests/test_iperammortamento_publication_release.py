from __future__ import annotations

import codecs
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
import test_iperammortamento_publication_approval as approval_tests
from test_iperammortamento_publication_approval import (
    APPROVE_OUTCOME_SHA256,
    _evaluate,
    _wrapper,
)

import app.api.rule_packs.iperammortamento_publication_release as release_module
import app.api.rule_packs.iperammortamento_publication_release_cli as release_cli
from app.models.approval import ApprovalDecision
from app.models.approval_governance import (
    ApprovalRecordV1Status,
    AssuranceLevel,
    GovernanceProfile,
)
from app.models.release import (
    BLOCKING_MESSAGES,
    VIOLATION_MESSAGES,
    ExecutableRuleEntry,
    PublicationReleaseBlockingFinding,
    PublicationReleaseBlockingReasonCode,
    PublicationReleaseOutcomeStatus,
    PublicationReleaseViolation,
    PublicationReleaseViolationCode,
)
from app.models.release_governance import (
    ExecutableRulePackV1,
    PublicationReleaseOutcomeV1,
    RuleLifecycleTransitionV1,
    RulePackReleaseV1,
)
from app.models.rules import BindingLevel, LifecycleStatus
from app.api.rule_packs.iperammortamento_final_review_packet import (
    EXPECTED_ARTIFACT_SET_SHA256,
    EXPECTED_AUTOMATED_REVIEWER_ID,
    EXPECTED_CANDIDATE_SHA256,
    EXPECTED_EVALUATION_SHA256,
    EXPECTED_EXECUTION_VECTOR_SHA256,
    EXPECTED_POLICY_SHA256,
    EXPECTED_READINESS_SHA256,
    EXPECTED_TEST_REPORT_SHA256,
    IperammortamentoFinalReviewPacketV0,
)
from app.api.rule_packs.iperammortamento_publication_approval import (
    IperammortamentoPublicationApprovalInputV1,
    IperammortamentoPublicationApprovalOutcomeV1,
)
from app.api.rule_packs.iperammortamento_publication_release import (
    EXPECTED_DECISION_RECORD_ID,
    EXPECTED_RELEASE_ID,
    EXPECTED_RELEASED_BY,
    IperammortamentoPublicationReleaseError,
    IperammortamentoPublicationReleaseReasonCode,
    build_iperammortamento_publication_release,
)
from app.api.rule_packs.iperammortamento_runner import IperammortamentoRunnerEnvelope
from app.api.rule_packs.release_governance import build_publication_release_v1
from app.api.rule_packs.release_governance_hashes import (
    executable_rule_pack_v1_record_sha256,
    rule_pack_release_v1_record_sha256,
)
from app.api.rule_packs.release_hashes import (
    executable_rule_catalog_sha256,
    executable_rule_record_sha256,
)

RELEASED_AT = "2026-08-17T11:37:00Z"
APPROVAL_RECORD_SHA256 = "6fa8624f8cfabe62f098825ee9f7b1ea4de59199be88ba61500e85e0f6b63c79"
APPROVE_REJECT_OUTCOME_SHA256 = "9870900fa804dc6bfb9781e9470580e6cdf5cab6ba48b93934cac22079826eb3"
APPROVE_REJECT_RECORD_SHA256 = "10e9c9eb9390afc7c8f218967a91f7aa4a43e3e09276a2040650dd2ed85f1f25"
REJECT_REJECT_OUTCOME_SHA256 = "61a13c7ac5703716600019294d9ef5efd4980f6327e9819df4397dae4e5593f9"
REJECT_REJECT_RECORD_SHA256 = "ed828a51d8bad5da872dbb19b60b6afa486268a5cbea11ce6194b9c3ab4296c7"
RELEASE_SHA256 = "15b7b63359937c073721cb9e93a05d06a0c76da6d14fd95b936731218b1cf369"
EXECUTABLE_CATALOG_SHA256 = "547e9c2f1371332c10c3462b26034f661d996c54432ebf70711f334b63671158"
EXECUTABLE_PACK_SHA256 = "049516478d4328fc93ce6740e986a9df0af86f9464bd02b6561655cc83f58dcf"
APPROVED_ANCHORS = {
    "expected_outcome_sha256": APPROVE_OUTCOME_SHA256,
    "expected_record_sha256": APPROVAL_RECORD_SHA256,
}
APPROVE_REJECT_ANCHORS = {
    "expected_outcome_sha256": APPROVE_REJECT_OUTCOME_SHA256,
    "expected_record_sha256": APPROVE_REJECT_RECORD_SHA256,
}
REJECT_REJECT_ANCHORS = {
    "expected_outcome_sha256": REJECT_REJECT_OUTCOME_SHA256,
    "expected_record_sha256": REJECT_REJECT_RECORD_SHA256,
}


def _oracle_digest(artifact_type: str, schema_version: str, payload: object) -> str:
    envelope = {
        "hash_contract": "afos.sha256/v0",
        "artifact_type": artifact_type,
        "schema_version": schema_version,
        "payload": payload,
    }
    canonical = json.dumps(
        envelope,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _oracle_entry_projection(entry) -> dict[str, object]:
    raw = entry.model_dump(mode="json", warnings="error")
    return {
        name: raw[name]
        for name in (
            "rule",
            "rule_id",
            "rule_version",
            "source_sha256",
            "draft_rule_semantic_sha256",
            "interpretation_id",
            "interpretation_version",
            "executable_rule_sha256",
        )
    }


def _oracle_release_projection(release) -> dict[str, object]:
    raw = release.model_dump(mode="json", warnings="error")
    fields = (
        "schema_version",
        "release_contract_version",
        "release_id",
        "released_at",
        "released_by",
        "decision_record_id",
        "candidate_id",
        "candidate_sha256",
        "draft_pack_semantic_sha256",
        "test_run_id",
        "test_report_sha256",
        "policy_id",
        "policy_version",
        "policy_sha256",
        "policy_evaluation_id",
        "policy_evaluation_sha256",
        "approval_record_id",
        "approval_record_sha256",
        "governance_profile",
        "assurance_level",
        "approval_status",
        "pack_id",
        "pack_version",
        "measure_id",
        "measure_version",
        "executable_catalog_sha256",
    )
    transition_fields = (
        "rule_id",
        "rule_version",
        "from_lifecycle",
        "to_lifecycle",
        "from_binding",
        "to_binding",
        "event_code",
        "release_id",
        "transitioned_at",
        "transitioned_by",
        "decision_record_id",
        "approval_record_sha256",
        "governance_profile",
        "assurance_level",
    )
    return {
        **{name: raw[name] for name in fields},
        "transitions": [
            {name: transition[name] for name in transition_fields}
            for transition in raw["transitions"]
        ],
    }


def _oracle_pack_projection(pack) -> dict[str, object]:
    raw = pack.model_dump(mode="json", warnings="error")
    fields = (
        "schema_version",
        "release_contract_version",
        "release_id",
        "release_sha256",
        "governance_profile",
        "assurance_level",
        "approval_status",
        "draft_pack_semantic_sha256",
        "pack_id",
        "pack_version",
        "measure_id",
        "measure_version",
        "executable_catalog_sha256",
    )
    return {
        **{name: raw[name] for name in fields},
        "entries": [_oracle_entry_projection(entry) for entry in pack.entries],
    }


@pytest.fixture(scope="module")
def chain():
    return approval_tests.chain.__wrapped__()


def _approved(chain):
    return _evaluate(_wrapper(chain))


def _release(
    value,
    *,
    expected_outcome_sha256: str,
    expected_record_sha256: str,
    **changes,
):
    values = {
        "presented_approval_outcome_sha256": expected_outcome_sha256,
        "expected_approval_record_sha256": expected_record_sha256,
        "release_id": EXPECTED_RELEASE_ID,
        "released_at": RELEASED_AT,
        "released_by": EXPECTED_RELEASED_BY,
        "decision_record_id": EXPECTED_DECISION_RECORD_ID,
    }
    values.update(changes)
    return build_iperammortamento_publication_release(value, **values)


def _assert_not_released(value) -> None:
    assert value.status is not PublicationReleaseOutcomeStatus.RELEASED
    assert value.rule_pack_release is None
    assert value.executable_rule_pack is None


def _blocked_outcome(
    *codes: PublicationReleaseBlockingReasonCode,
) -> PublicationReleaseOutcomeV1:
    findings = tuple(
        PublicationReleaseBlockingFinding(reason_code=code, message=BLOCKING_MESSAGES[code])
        for code in sorted(codes, key=lambda item: item.value)
    )
    return PublicationReleaseOutcomeV1(
        status=PublicationReleaseOutcomeStatus.BLOCKED,
        rule_pack_release=None,
        executable_rule_pack=None,
        release_violations=(),
        blocking_findings=findings,
    )


def _not_released_outcome() -> PublicationReleaseOutcomeV1:
    code = PublicationReleaseViolationCode.APPROVAL_RECORD_NOT_APPROVED
    return PublicationReleaseOutcomeV1(
        status=PublicationReleaseOutcomeStatus.NOT_RELEASED,
        rule_pack_release=None,
        executable_rule_pack=None,
        release_violations=(
            PublicationReleaseViolation(reason_code=code, message=VIOLATION_MESSAGES[code]),
        ),
        blocking_findings=(),
    )


def test_approved_nominal_is_exact_deterministic_and_governed(chain) -> None:
    approval = _approved(chain)
    first = _release(approval, **APPROVED_ANCHORS)
    second = _release(approval, **APPROVED_ANCHORS)
    assert first == second
    assert first.status is PublicationReleaseOutcomeStatus.RELEASED
    assert first.release_violations == first.blocking_findings == ()
    release = first.rule_pack_release
    pack = first.executable_rule_pack
    assert release is not None and pack is not None
    assert len(release.transitions) == len(pack.entries) == 17
    assert tuple((x.rule_id, x.rule_version) for x in release.transitions) == tuple(
        (x.rule_id, x.rule_version) for x in pack.entries
    )
    assert release.approval_status is ApprovalRecordV1Status.APPROVED
    assert release.release_sha256 == pack.release_sha256
    assert release.executable_catalog_sha256 == pack.executable_catalog_sha256
    assert approval.outcome_sha256 == APPROVE_OUTCOME_SHA256
    assert release.approval_record_sha256 == APPROVAL_RECORD_SHA256
    assert release.release_sha256 == RELEASE_SHA256
    assert release.executable_catalog_sha256 == EXECUTABLE_CATALOG_SHA256
    assert pack.executable_rule_pack_sha256 == EXECUTABLE_PACK_SHA256


def test_pr47_hash_goldens_have_an_independent_test_oracle(chain) -> None:
    outcome = _release(_approved(chain), **APPROVED_ANCHORS)
    release = outcome.rule_pack_release
    pack = outcome.executable_rule_pack
    assert release is not None and pack is not None
    release_oracle = _oracle_digest(
        "rule-pack-release",
        release.schema_version,
        _oracle_release_projection(release),
    )
    catalog_oracle = _oracle_digest(
        "executable-rule-catalog",
        "afos.executable-rule-catalog/v0",
        {"entries": [_oracle_entry_projection(entry) for entry in pack.entries]},
    )
    pack_oracle = _oracle_digest(
        "executable-rule-pack",
        pack.schema_version,
        _oracle_pack_projection(pack),
    )
    assert release_oracle == RELEASE_SHA256
    assert catalog_oracle == EXECUTABLE_CATALOG_SHA256
    assert pack_oracle == EXECUTABLE_PACK_SHA256


@pytest.mark.parametrize(
    ("evidence_decision", "human_decision", "anchors"),
    [
        (ApprovalDecision.APPROVE, ApprovalDecision.REJECT, APPROVE_REJECT_ANCHORS),
        (ApprovalDecision.REJECT, ApprovalDecision.REJECT, REJECT_REJECT_ANCHORS),
    ],
)
def test_not_approved_is_never_released(chain, evidence_decision, human_decision, anchors) -> None:
    approval = _evaluate(
        _wrapper(
            chain,
            evidence_decision=evidence_decision,
            human_decision=human_decision,
        )
    )
    record = approval.approval_governance_outcome.approval_record
    assert record is not None and record.status is ApprovalRecordV1Status.NOT_APPROVED
    result = _release(approval, **anchors)
    _assert_not_released(result)


def test_core_is_once_for_every_valid_decision_and_zero_for_invalid(chain, monkeypatch) -> None:
    original = release_module.build_publication_release_v1
    calls = 0

    def spy(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(release_module, "build_publication_release_v1", spy)
    approval = _approved(chain)
    assert _release(approval, **APPROVED_ANCHORS).status is PublicationReleaseOutcomeStatus.RELEASED
    assert calls == 1
    with pytest.raises(IperammortamentoPublicationReleaseError):
        _release(approval, release_id="FOREIGN.RELEASE", **APPROVED_ANCHORS)
    assert calls == 1
    rejected = _evaluate(_wrapper(chain, human_decision=ApprovalDecision.REJECT))
    _assert_not_released(_release(rejected, **APPROVE_REJECT_ANCHORS))
    assert calls == 2


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (
            {"presented_approval_outcome_sha256": "0" * 64},
            IperammortamentoPublicationReleaseReasonCode.APPROVAL_OUTCOME_FINGERPRINT_MISMATCH,
        ),
        (
            {"expected_approval_record_sha256": "0" * 64},
            IperammortamentoPublicationReleaseReasonCode.APPROVAL_RECORD_FINGERPRINT_MISMATCH,
        ),
        (
            {"release_id": "FOREIGN.RELEASE"},
            IperammortamentoPublicationReleaseReasonCode.RELEASE_METADATA_INVALID,
        ),
        (
            {"released_by": "FOREIGN_ACTOR"},
            IperammortamentoPublicationReleaseReasonCode.RELEASE_METADATA_INVALID,
        ),
        (
            {"decision_record_id": "FOREIGN.DECISION"},
            IperammortamentoPublicationReleaseReasonCode.RELEASE_METADATA_INVALID,
        ),
        (
            {"released_at": "2026-08-17T11:35:59Z"},
            IperammortamentoPublicationReleaseReasonCode.RELEASE_METADATA_INVALID,
        ),
    ],
)
def test_anchors_and_release_metadata_are_independent(chain, change, code) -> None:
    with pytest.raises(IperammortamentoPublicationReleaseError) as caught:
        _release(_approved(chain), **APPROVED_ANCHORS, **change)
    assert caught.value.code is code


@pytest.mark.parametrize(
    ("anchors", "guard", "digest_kind", "code"),
    [
        (
            {
                "expected_outcome_sha256": "0" * 64,
                "expected_record_sha256": APPROVAL_RECORD_SHA256,
            },
            "approval_outcome_sha256_presented",
            "approval_outcome",
            IperammortamentoPublicationReleaseReasonCode.APPROVAL_OUTCOME_FINGERPRINT_MISMATCH,
        ),
        (
            {
                "expected_outcome_sha256": APPROVE_OUTCOME_SHA256,
                "expected_record_sha256": "0" * 64,
            },
            "approval_record_sha256_expected",
            "approval_record",
            IperammortamentoPublicationReleaseReasonCode.APPROVAL_RECORD_FINGERPRINT_MISMATCH,
        ),
    ],
)
def test_each_anchor_guard_has_an_external_data_mutation(
    chain, monkeypatch, anchors, guard, digest_kind, code
) -> None:
    approval = _approved(chain)
    original_compare = release_module._compare_digest_guarded
    observed = []
    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1
        raise AssertionError("core must not be called")

    def observe(**values):
        result = original_compare(**values)
        observed.append((values, result))
        return result

    monkeypatch.setattr(release_module, "build_publication_release_v1", forbidden)
    monkeypatch.setattr(release_module, "_compare_digest_guarded", observe)
    with pytest.raises(IperammortamentoPublicationReleaseError) as caught:
        _release(approval, **anchors)
    assert caught.value.code is code
    failed = [(values, result) for values, result in observed if not result]
    assert len(failed) == 1
    assert (
        failed[0][0]["phase"],
        failed[0][0]["guard"],
        failed[0][0]["digest_kind"],
        failed[0][0]["reason_code"],
    ) == ("approval_anchor", guard, digest_kind, code)
    assert failed[0][0]["actual"] != failed[0][0]["expected"]
    assert calls == 0


def test_exact_type_round_trip_and_tampered_outcome_are_rejected(chain) -> None:
    approval = _approved(chain)
    with pytest.raises(IperammortamentoPublicationReleaseError) as caught:
        _release(
            approval.model_copy(update={"outcome_sha256": "0" * 64}),
            **APPROVED_ANCHORS,
        )
    assert (
        caught.value.code is IperammortamentoPublicationReleaseReasonCode.INPUT_OUTCOME_INCOHERENT
    )
    record = approval.approval_governance_outcome.approval_record
    assert record is not None
    with pytest.raises(IperammortamentoPublicationReleaseError):
        build_iperammortamento_publication_release(
            approval.model_dump(),
            presented_approval_outcome_sha256=approval.outcome_sha256,
            expected_approval_record_sha256=record.approval_record_sha256,
            release_id=EXPECTED_RELEASE_ID,
            released_at=RELEASED_AT,
            released_by=EXPECTED_RELEASED_BY,
            decision_record_id=EXPECTED_DECISION_RECORD_ID,
        )


def test_model_construct_contract_is_content_based(chain) -> None:
    approval = _approved(chain)
    normalized = IperammortamentoPublicationApprovalOutcomeV1.model_construct(**approval.__dict__)
    assert (
        _release(normalized, **APPROVED_ANCHORS).status is PublicationReleaseOutcomeStatus.RELEASED
    )

    non_normalized = IperammortamentoPublicationApprovalOutcomeV1.model_construct(
        **approval.model_dump(mode="json")
    )
    with pytest.raises(IperammortamentoPublicationReleaseError) as caught:
        _release(
            non_normalized,
            **APPROVED_ANCHORS,
        )
    assert (
        caught.value.code is IperammortamentoPublicationReleaseReasonCode.INPUT_OUTCOME_INCOHERENT
    )


def test_swapped_foreign_and_decision_changed_anchors_are_rejected_before_core(
    chain, monkeypatch
) -> None:
    approval = _approved(chain)
    changed_decision = _evaluate(_wrapper(chain, human_decision=ApprovalDecision.REJECT))
    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1
        raise AssertionError("core must not be called")

    monkeypatch.setattr(release_module, "build_publication_release_v1", forbidden)
    scenarios = (
        (
            approval,
            {
                "expected_outcome_sha256": APPROVAL_RECORD_SHA256,
                "expected_record_sha256": APPROVAL_RECORD_SHA256,
            },
            IperammortamentoPublicationReleaseReasonCode.APPROVAL_OUTCOME_FINGERPRINT_MISMATCH,
        ),
        (
            approval,
            {
                "expected_outcome_sha256": APPROVE_OUTCOME_SHA256,
                "expected_record_sha256": APPROVE_OUTCOME_SHA256,
            },
            IperammortamentoPublicationReleaseReasonCode.APPROVAL_RECORD_FINGERPRINT_MISMATCH,
        ),
        (
            approval,
            APPROVE_REJECT_ANCHORS,
            IperammortamentoPublicationReleaseReasonCode.APPROVAL_OUTCOME_FINGERPRINT_MISMATCH,
        ),
        (
            approval,
            REJECT_REJECT_ANCHORS,
            IperammortamentoPublicationReleaseReasonCode.APPROVAL_OUTCOME_FINGERPRINT_MISMATCH,
        ),
        (
            changed_decision,
            APPROVED_ANCHORS,
            IperammortamentoPublicationReleaseReasonCode.APPROVAL_OUTCOME_FINGERPRINT_MISMATCH,
        ),
    )
    for value, anchors, code in scenarios:
        with pytest.raises(IperammortamentoPublicationReleaseError) as caught:
            _release(value, **anchors)
        assert caught.value.code is code
    assert calls == 0


def test_core_exception_and_hostile_output_have_no_retry(chain, monkeypatch) -> None:
    calls = 0

    def hostile(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise RuntimeError("secret payload C:/private")

    monkeypatch.setattr(release_module, "build_publication_release_v1", hostile)
    with pytest.raises(IperammortamentoPublicationReleaseError) as caught:
        _release(_approved(chain), **APPROVED_ANCHORS)
    assert (
        caught.value.code
        is IperammortamentoPublicationReleaseReasonCode.RELEASE_CORE_EXECUTION_FAILED
    )
    assert calls == 1


@pytest.mark.parametrize("signal", [KeyboardInterrupt(), SystemExit(17)])
def test_domain_propagates_base_interrupts_without_retry(chain, monkeypatch, signal) -> None:
    calls = 0

    def interrupted(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1
        raise signal

    monkeypatch.setattr(release_module, "build_publication_release_v1", interrupted)
    with pytest.raises(type(signal)):
        _release(_approved(chain), **APPROVED_ANCHORS)
    assert calls == 1


def test_non_model_core_output_is_incoherent_after_one_call(chain, monkeypatch) -> None:
    calls = 0

    def hostile(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1
        return {"status": "RELEASED"}

    monkeypatch.setattr(release_module, "build_publication_release_v1", hostile)
    with pytest.raises(IperammortamentoPublicationReleaseError) as caught:
        _release(_approved(chain), **APPROVED_ANCHORS)
    assert (
        caught.value.code is IperammortamentoPublicationReleaseReasonCode.RELEASE_OUTCOME_INCOHERENT
    )
    assert calls == 1


def test_not_approved_cannot_accept_substituted_released_output(chain, monkeypatch) -> None:
    released = _release(_approved(chain), **APPROVED_ANCHORS)
    rejected = _evaluate(_wrapper(chain, human_decision=ApprovalDecision.REJECT))
    calls = 0

    def hostile(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1
        return released

    monkeypatch.setattr(release_module, "build_publication_release_v1", hostile)
    with pytest.raises(IperammortamentoPublicationReleaseError) as caught:
        _release(rejected, **APPROVE_REJECT_ANCHORS)
    assert caught.value.code is IperammortamentoPublicationReleaseReasonCode.UNAUTHORIZED_RELEASE
    assert calls == 1


def test_semantically_false_non_release_outputs_are_rejected_once(chain, monkeypatch) -> None:
    approved = _approved(chain)
    rejected = _evaluate(_wrapper(chain, human_decision=ApprovalDecision.REJECT))
    variants = (
        (approved, APPROVED_ANCHORS, _not_released_outcome()),
        (
            approved,
            APPROVED_ANCHORS,
            _blocked_outcome(PublicationReleaseBlockingReasonCode.RELEASE_BUILD_FAILED),
        ),
        (rejected, APPROVE_REJECT_ANCHORS, _not_released_outcome()),
        (
            rejected,
            APPROVE_REJECT_ANCHORS,
            _blocked_outcome(PublicationReleaseBlockingReasonCode.RELEASE_BUILD_FAILED),
        ),
        (
            rejected,
            APPROVE_REJECT_ANCHORS,
            _blocked_outcome(
                PublicationReleaseBlockingReasonCode.APPROVAL_RECORD_REPLAY_MISMATCH,
                PublicationReleaseBlockingReasonCode.RELEASE_BUILD_FAILED,
            ),
        ),
    )
    for approval, anchors, hostile_outcome in variants:
        calls = 0

        def hostile(*args, _outcome=hostile_outcome, **kwargs):
            nonlocal calls
            del args, kwargs
            calls += 1
            return _outcome

        monkeypatch.setattr(release_module, "build_publication_release_v1", hostile)
        with pytest.raises(IperammortamentoPublicationReleaseError) as caught:
            _release(approval, **anchors)
        assert (
            caught.value.code
            is IperammortamentoPublicationReleaseReasonCode.RELEASE_OUTCOME_INCOHERENT
        )
        assert calls == 1


def test_valid_foreign_core_output_is_rejected(chain, monkeypatch) -> None:
    approval = _approved(chain)
    runner = approval.runner_envelope
    evaluation = approval.packet.readiness_outcome.publication_policy_outcome.evaluation
    record = approval.approval_governance_outcome.approval_record
    assert evaluation is not None and record is not None
    foreign = build_publication_release_v1(
        runner.candidate,
        runner.test_report,
        evaluation.policy,
        evaluation,
        record,
        release_id="FOREIGN.RELEASE.001",
        released_at=RELEASED_AT,
        released_by=EXPECTED_RELEASED_BY,
        decision_record_id=EXPECTED_DECISION_RECORD_ID,
    )
    monkeypatch.setattr(release_module, "build_publication_release_v1", lambda *a, **k: foreign)
    with pytest.raises(IperammortamentoPublicationReleaseError) as caught:
        _release(approval, **APPROVED_ANCHORS)
    assert (
        caught.value.code
        is IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH
    )


def _shortened_outcome(value: PublicationReleaseOutcomeV1) -> PublicationReleaseOutcomeV1:
    release = value.rule_pack_release
    pack = value.executable_rule_pack
    assert release is not None and pack is not None
    entries = pack.entries[:-1]
    transitions = release.transitions[:-1]
    catalog = executable_rule_catalog_sha256(entries)
    release_values = release.model_dump(mode="python", exclude={"release_sha256"}, warnings="error")
    release_values.update(transitions=transitions, executable_catalog_sha256=catalog)
    changed_release = RulePackReleaseV1(
        **release_values,
        release_sha256=rule_pack_release_v1_record_sha256(**release_values),
    )
    pack_values = pack.model_dump(
        mode="python", exclude={"executable_rule_pack_sha256"}, warnings="error"
    )
    pack_values.update(
        entries=entries,
        executable_catalog_sha256=catalog,
        release_sha256=changed_release.release_sha256,
    )
    changed_pack = ExecutableRulePackV1(
        **pack_values,
        executable_rule_pack_sha256=executable_rule_pack_v1_record_sha256(**pack_values),
    )
    return PublicationReleaseOutcomeV1(
        status=PublicationReleaseOutcomeStatus.RELEASED,
        rule_pack_release=changed_release,
        executable_rule_pack=changed_pack,
        release_violations=(),
        blocking_findings=(),
    )


def _changed_candidate_binding(value: PublicationReleaseOutcomeV1) -> PublicationReleaseOutcomeV1:
    release = value.rule_pack_release
    pack = value.executable_rule_pack
    assert release is not None and pack is not None
    release_values = release.model_dump(mode="python", exclude={"release_sha256"}, warnings="error")
    release_values.update(candidate_id="FOREIGN.CANDIDATE.001", transitions=release.transitions)
    changed_release = RulePackReleaseV1(
        **release_values,
        release_sha256=rule_pack_release_v1_record_sha256(**release_values),
    )
    pack_values = pack.model_dump(
        mode="python", exclude={"executable_rule_pack_sha256"}, warnings="error"
    )
    pack_values.update(release_sha256=changed_release.release_sha256, entries=pack.entries)
    changed_pack = ExecutableRulePackV1(
        **pack_values,
        executable_rule_pack_sha256=executable_rule_pack_v1_record_sha256(**pack_values),
    )
    return PublicationReleaseOutcomeV1(
        status=PublicationReleaseOutcomeStatus.RELEASED,
        rule_pack_release=changed_release,
        executable_rule_pack=changed_pack,
        release_violations=(),
        blocking_findings=(),
    )


def _changed_release_digest_binding(
    value: PublicationReleaseOutcomeV1, field_name: str
) -> PublicationReleaseOutcomeV1:
    release = value.rule_pack_release
    pack = value.executable_rule_pack
    assert release is not None and pack is not None
    foreign_sha256 = "0" * 64
    release_values = release.model_dump(mode="python", exclude={"release_sha256"}, warnings="error")
    release_values["transitions"] = release.transitions
    release_values[field_name] = foreign_sha256
    if field_name == "approval_record_sha256":
        transitions = []
        for transition in release.transitions:
            transition_values = transition.model_dump(mode="python", warnings="error")
            transition_values["approval_record_sha256"] = foreign_sha256
            transitions.append(RuleLifecycleTransitionV1(**transition_values))
        release_values["transitions"] = tuple(transitions)
    changed_release = RulePackReleaseV1(
        **release_values,
        release_sha256=rule_pack_release_v1_record_sha256(**release_values),
    )
    pack_values = pack.model_dump(
        mode="python", exclude={"executable_rule_pack_sha256"}, warnings="error"
    )
    pack_values.update(release_sha256=changed_release.release_sha256, entries=pack.entries)
    if field_name == "draft_pack_semantic_sha256":
        pack_values["draft_pack_semantic_sha256"] = foreign_sha256
    changed_pack = ExecutableRulePackV1(
        **pack_values,
        executable_rule_pack_sha256=executable_rule_pack_v1_record_sha256(**pack_values),
    )
    return PublicationReleaseOutcomeV1(
        status=PublicationReleaseOutcomeStatus.RELEASED,
        rule_pack_release=changed_release,
        executable_rule_pack=changed_pack,
        release_violations=(),
        blocking_findings=(),
    )


def _changed_entry_digest_binding(
    value: PublicationReleaseOutcomeV1, field_name: str
) -> PublicationReleaseOutcomeV1:
    release = value.rule_pack_release
    pack = value.executable_rule_pack
    assert release is not None and pack is not None
    entry_values = pack.entries[0].model_dump(
        mode="python", exclude={"executable_rule_sha256"}, warnings="error"
    )
    entry_values["rule"] = pack.entries[0].rule
    entry_values[field_name] = "0" * 64
    changed_entry = ExecutableRuleEntry(
        **entry_values,
        executable_rule_sha256=executable_rule_record_sha256(**entry_values),
    )
    entries = (changed_entry, *pack.entries[1:])
    catalog = executable_rule_catalog_sha256(entries)
    release_values = release.model_dump(mode="python", exclude={"release_sha256"}, warnings="error")
    release_values.update(executable_catalog_sha256=catalog, transitions=release.transitions)
    changed_release = RulePackReleaseV1(
        **release_values,
        release_sha256=rule_pack_release_v1_record_sha256(**release_values),
    )
    pack_values = pack.model_dump(
        mode="python", exclude={"executable_rule_pack_sha256"}, warnings="error"
    )
    pack_values.update(
        release_sha256=changed_release.release_sha256,
        executable_catalog_sha256=catalog,
        entries=entries,
    )
    changed_pack = ExecutableRulePackV1(
        **pack_values,
        executable_rule_pack_sha256=executable_rule_pack_v1_record_sha256(**pack_values),
    )
    return PublicationReleaseOutcomeV1(
        status=PublicationReleaseOutcomeStatus.RELEASED,
        rule_pack_release=changed_release,
        executable_rule_pack=changed_pack,
        release_violations=(),
        blocking_findings=(),
    )


def test_coherently_rehashed_missing_catalog_item_is_rejected(chain, monkeypatch) -> None:
    approval = _approved(chain)
    authentic = _release(approval, **APPROVED_ANCHORS)
    shortened = _shortened_outcome(authentic)
    monkeypatch.setattr(release_module, "build_publication_release_v1", lambda *a, **k: shortened)
    with pytest.raises(IperammortamentoPublicationReleaseError) as caught:
        _release(approval, **APPROVED_ANCHORS)
    assert (
        caught.value.code is IperammortamentoPublicationReleaseReasonCode.RELEASE_CATALOG_MISMATCH
    )


def test_coherently_rehashed_foreign_candidate_binding_is_rejected(chain, monkeypatch) -> None:
    approval = _approved(chain)
    foreign = _changed_candidate_binding(_release(approval, **APPROVED_ANCHORS))
    monkeypatch.setattr(release_module, "build_publication_release_v1", lambda *a, **k: foreign)
    with pytest.raises(IperammortamentoPublicationReleaseError) as caught:
        _release(approval, **APPROVED_ANCHORS)
    assert (
        caught.value.code
        is IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH
    )


def test_hostile_status_transition_entry_lifecycle_and_governance_are_rejected(
    chain, monkeypatch
) -> None:
    approval = _approved(chain)
    authentic = _release(approval, **APPROVED_ANCHORS)
    release = authentic.rule_pack_release
    pack = authentic.executable_rule_pack
    assert release is not None and pack is not None
    bad_transition = release.transitions[0].model_copy(
        update={
            "from_lifecycle": LifecycleStatus.APPROVED,
            "from_binding": BindingLevel.VALIDATED,
        }
    )
    variants = (
        authentic.model_copy(update={"status": PublicationReleaseOutcomeStatus.BLOCKED}),
        authentic.model_copy(
            update={
                "rule_pack_release": release.model_copy(
                    update={"transitions": release.transitions[:-1]}
                )
            }
        ),
        authentic.model_copy(
            update={
                "rule_pack_release": release.model_copy(
                    update={"transitions": release.transitions + (release.transitions[0],)}
                )
            }
        ),
        authentic.model_copy(
            update={
                "rule_pack_release": release.model_copy(
                    update={"transitions": tuple(reversed(release.transitions))}
                )
            }
        ),
        authentic.model_copy(
            update={
                "rule_pack_release": release.model_copy(
                    update={"transitions": (bad_transition, *release.transitions[1:])}
                )
            }
        ),
        authentic.model_copy(
            update={"executable_rule_pack": pack.model_copy(update={"entries": pack.entries[:-1]})}
        ),
        authentic.model_copy(
            update={
                "executable_rule_pack": pack.model_copy(
                    update={"entries": pack.entries + (pack.entries[0],)}
                )
            }
        ),
        authentic.model_copy(
            update={
                "executable_rule_pack": pack.model_copy(
                    update={"entries": tuple(reversed(pack.entries))}
                )
            }
        ),
        authentic.model_copy(
            update={
                "executable_rule_pack": pack.model_copy(
                    update={
                        "governance_profile": GovernanceProfile.DUAL_HUMAN_REVIEW,
                        "assurance_level": AssuranceLevel.DUAL_REVIEWED,
                    }
                )
            }
        ),
    )
    for hostile in variants:
        monkeypatch.setattr(
            release_module,
            "build_publication_release_v1",
            lambda *args, _value=hostile, **kwargs: _value,
        )
        with pytest.raises(IperammortamentoPublicationReleaseError) as caught:
            _release(approval, **APPROVED_ANCHORS)
        assert (
            caught.value.code
            is IperammortamentoPublicationReleaseReasonCode.RELEASE_OUTCOME_INCOHERENT
        )


@pytest.mark.parametrize(
    ("field_name", "guard", "digest_kind"),
    [
        ("candidate_sha256", "release_candidate_sha256", "candidate"),
        (
            "draft_pack_semantic_sha256",
            "release_draft_pack_semantic_sha256",
            "draft_pack_semantic",
        ),
        ("test_report_sha256", "release_test_report_sha256", "test_report"),
        ("policy_sha256", "release_policy_sha256", "publication_policy"),
        (
            "policy_evaluation_sha256",
            "release_policy_evaluation_sha256",
            "publication_policy_evaluation",
        ),
        (
            "approval_record_sha256",
            "release_approval_record_sha256",
            "approval_record",
        ),
    ],
)
def test_each_release_digest_guard_has_a_coherent_data_mutation(
    chain, monkeypatch, field_name, guard, digest_kind
) -> None:
    approval = _approved(chain)
    authentic = _release(approval, **APPROVED_ANCHORS)
    hostile_outcome = _changed_release_digest_binding(authentic, field_name)
    original_compare = release_module._compare_digest_guarded
    observed = []
    calls = 0

    def hostile(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1
        return hostile_outcome

    def observe(**values):
        result = original_compare(**values)
        observed.append((values, result))
        return result

    monkeypatch.setattr(release_module, "build_publication_release_v1", hostile)
    monkeypatch.setattr(release_module, "_compare_digest_guarded", observe)
    with pytest.raises(IperammortamentoPublicationReleaseError) as caught:
        _release(approval, **APPROVED_ANCHORS)
    assert caught.value.code is (
        IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH
    )
    failed = [(values, result) for values, result in observed if not result]
    assert len(failed) == 1
    assert (
        failed[0][0]["phase"],
        failed[0][0]["guard"],
        failed[0][0]["digest_kind"],
        failed[0][0]["reason_code"],
    ) == (
        "release_binding",
        guard,
        digest_kind,
        IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH,
    )
    assert failed[0][0]["actual"] != failed[0][0]["expected"]
    assert calls == 1


@pytest.mark.parametrize(
    ("field_name", "guard", "digest_kind"),
    [
        ("source_sha256", "entry_source_sha256", "source"),
        (
            "draft_rule_semantic_sha256",
            "entry_draft_rule_semantic_sha256",
            "draft_rule_semantic",
        ),
    ],
)
def test_each_entry_digest_guard_has_a_coherent_data_mutation(
    chain, monkeypatch, field_name, guard, digest_kind
) -> None:
    approval = _approved(chain)
    authentic = _release(approval, **APPROVED_ANCHORS)
    hostile_outcome = _changed_entry_digest_binding(authentic, field_name)
    original_compare = release_module._compare_digest_guarded
    observed = []
    calls = 0

    def hostile(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1
        return hostile_outcome

    def observe(**values):
        result = original_compare(**values)
        observed.append((values, result))
        return result

    monkeypatch.setattr(release_module, "build_publication_release_v1", hostile)
    monkeypatch.setattr(release_module, "_compare_digest_guarded", observe)
    with pytest.raises(IperammortamentoPublicationReleaseError) as caught:
        _release(approval, **APPROVED_ANCHORS)
    assert (
        caught.value.code is IperammortamentoPublicationReleaseReasonCode.RELEASE_CATALOG_MISMATCH
    )
    failed = [(values, result) for values, result in observed if not result]
    assert len(failed) == 1
    assert (
        failed[0][0]["phase"],
        failed[0][0]["guard"],
        failed[0][0]["digest_kind"],
        failed[0][0]["reason_code"],
    ) == (
        "entry_binding",
        guard,
        digest_kind,
        IperammortamentoPublicationReleaseReasonCode.RELEASE_CATALOG_MISMATCH,
    )
    assert failed[0][0]["actual"] != failed[0][0]["expected"]
    assert calls == 1


def test_digest_guard_map_is_complete_and_observed_on_nominal_data(chain, monkeypatch) -> None:
    original = release_module._compare_digest_guarded
    observed: list[tuple[str, str, str, object, object, object]] = []

    def observe(*, phase, guard, digest_kind, actual, expected, reason_code):
        observed.append((phase, guard, digest_kind, actual, expected, reason_code))
        return original(
            phase=phase,
            guard=guard,
            digest_kind=digest_kind,
            actual=actual,
            expected=expected,
            reason_code=reason_code,
        )

    monkeypatch.setattr(release_module, "_compare_digest_guarded", observe)
    assert _release(_approved(chain), **APPROVED_ANCHORS).status is (
        PublicationReleaseOutcomeStatus.RELEASED
    )
    assert all(actual == expected for _, _, _, actual, expected, _ in observed)
    assert {
        (phase, guard, digest_kind, reason_code)
        for phase, guard, digest_kind, _, _, reason_code in observed
    } == {
        (
            "approval_anchor",
            "approval_outcome_sha256_presented",
            "approval_outcome",
            IperammortamentoPublicationReleaseReasonCode.APPROVAL_OUTCOME_FINGERPRINT_MISMATCH,
        ),
        (
            "approval_anchor",
            "approval_record_sha256_expected",
            "approval_record",
            IperammortamentoPublicationReleaseReasonCode.APPROVAL_RECORD_FINGERPRINT_MISMATCH,
        ),
        (
            "release_binding",
            "release_candidate_sha256",
            "candidate",
            IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH,
        ),
        (
            "release_binding",
            "release_draft_pack_semantic_sha256",
            "draft_pack_semantic",
            IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH,
        ),
        (
            "release_binding",
            "release_test_report_sha256",
            "test_report",
            IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH,
        ),
        (
            "release_binding",
            "release_policy_sha256",
            "publication_policy",
            IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH,
        ),
        (
            "release_binding",
            "release_policy_evaluation_sha256",
            "publication_policy_evaluation",
            IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH,
        ),
        (
            "release_binding",
            "release_approval_record_sha256",
            "approval_record",
            IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH,
        ),
        (
            "entry_binding",
            "entry_source_sha256",
            "source",
            IperammortamentoPublicationReleaseReasonCode.RELEASE_CATALOG_MISMATCH,
        ),
        (
            "entry_binding",
            "entry_draft_rule_semantic_sha256",
            "draft_rule_semantic",
            IperammortamentoPublicationReleaseReasonCode.RELEASE_CATALOG_MISMATCH,
        ),
    }


def _argv(
    value,
    *,
    expected_outcome_sha256: str,
    expected_record_sha256: str,
) -> tuple[str, ...]:
    del value
    return (
        "--presented-approval-outcome-sha256",
        expected_outcome_sha256,
        "--expected-approval-record-sha256",
        expected_record_sha256,
        "--release-id",
        EXPECTED_RELEASE_ID,
        "--released-at",
        RELEASED_AT,
        "--released-by",
        EXPECTED_RELEASED_BY,
        "--decision-record-id",
        EXPECTED_DECISION_RECORD_ID,
    )


@dataclass
class _BinaryInput:
    buffer: io.BytesIO


def test_cli_released_and_not_approved_exit_contract(chain, monkeypatch, capsysbinary) -> None:
    for approval, anchors, expected_exit in (
        (_approved(chain), APPROVED_ANCHORS, 0),
        (
            _evaluate(_wrapper(chain, human_decision=ApprovalDecision.REJECT)),
            APPROVE_REJECT_ANCHORS,
            2,
        ),
    ):
        payload = approval.model_dump_json(warnings="error").encode()
        monkeypatch.setattr(release_cli.sys, "stdin", _BinaryInput(io.BytesIO(payload)))
        assert release_cli.main(_argv(approval, **anchors)) == expected_exit
        captured = capsysbinary.readouterr()
        parsed = PublicationReleaseOutcomeV1.model_validate_json(captured.out)
        assert (parsed.status is PublicationReleaseOutcomeStatus.RELEASED) is (expected_exit == 0)
        if expected_exit == 0:
            assert captured.err == b""
        else:
            assert captured.err == (release_cli.STATIC_BLOCKED + "\n").encode()


def test_cli_rejects_each_semantically_false_core_outcome_once(
    chain, monkeypatch, capsysbinary
) -> None:
    approved = _approved(chain)
    rejected = _evaluate(_wrapper(chain, human_decision=ApprovalDecision.REJECT))
    released = _release(approved, **APPROVED_ANCHORS)
    cases = (
        (approved, APPROVED_ANCHORS, _not_released_outcome()),
        (
            approved,
            APPROVED_ANCHORS,
            _blocked_outcome(PublicationReleaseBlockingReasonCode.RELEASE_BUILD_FAILED),
        ),
        (rejected, APPROVE_REJECT_ANCHORS, _not_released_outcome()),
        (
            rejected,
            APPROVE_REJECT_ANCHORS,
            _blocked_outcome(PublicationReleaseBlockingReasonCode.RELEASE_BUILD_FAILED),
        ),
        (
            rejected,
            APPROVE_REJECT_ANCHORS,
            _blocked_outcome(
                PublicationReleaseBlockingReasonCode.APPROVAL_RECORD_REPLAY_MISMATCH,
                PublicationReleaseBlockingReasonCode.RELEASE_BUILD_FAILED,
            ),
        ),
        (rejected, APPROVE_REJECT_ANCHORS, released),
    )
    for approval, anchors, hostile_outcome in cases:
        calls = 0

        def hostile(*args, _outcome=hostile_outcome, **kwargs):
            nonlocal calls
            del args, kwargs
            calls += 1
            return _outcome

        monkeypatch.setattr(release_module, "build_publication_release_v1", hostile)
        monkeypatch.setattr(
            release_cli.sys,
            "stdin",
            _BinaryInput(io.BytesIO(approval.model_dump_json(warnings="error").encode())),
        )
        assert release_cli.main(_argv(approval, **anchors)) == 2
        captured = capsysbinary.readouterr()
        assert calls == 1
        assert captured.out == b""
        assert captured.err == (release_cli.STATIC_BLOCKED + "\n").encode()
        assert b"C:/" not in captured.err
        assert b"Traceback" not in captured.err


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        codecs.BOM_UTF8 + b"{}",
        b'{"a":1,"a":2}',
        b'{"outer":{"a":1,"a":2}}',
        b"1",
        b'{"a":1.0}',
        b'{"a":1e2}',
        b'{"a":NaN}',
        b'{"a":Infinity}',
        b"{}{}",
        b"\xff",
    ],
)
def test_cli_restricted_json_is_static(chain, payload, monkeypatch, capsysbinary) -> None:
    approval = _approved(chain)
    monkeypatch.setattr(release_cli.sys, "stdin", _BinaryInput(io.BytesIO(payload)))
    assert release_cli.main(_argv(approval, **APPROVED_ANCHORS)) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (release_cli.STATIC_ERROR + "\n").encode()


def test_cli_argv_prescan_rejects_ambiguity_and_unexpected_tokens(
    chain, monkeypatch, capsysbinary
) -> None:
    approval = _approved(chain)
    argv = _argv(approval, **APPROVED_ANCHORS)
    pairs = tuple(zip(argv[::2], argv[1::2], strict=True))
    equals = tuple(f"{flag}={value}" for flag, value in pairs)
    five_equals = tuple(f"{flag}={value}" for flag, value in pairs if flag != "--release-id")
    invalid_vectors = (
        (*five_equals, "--release-id", EXPECTED_RELEASE_ID, "--release-id", EXPECTED_RELEASE_ID),
        (*equals, f"--release-id={EXPECTED_RELEASE_ID}"),
        (*five_equals, "--release-id", EXPECTED_RELEASE_ID, f"--release-id={EXPECTED_RELEASE_ID}"),
        tuple(
            "--release-i=FOREIGN" if item.startswith("--release-id=") else item for item in equals
        ),
        (*equals, "--unknown=value"),
        (*equals, "positional"),
        tuple(item for item in argv if item != EXPECTED_DECISION_RECORD_ID),
        (*equals, ""),
    )
    for argv in invalid_vectors:
        monkeypatch.setattr(
            release_cli.sys,
            "stdin",
            _BinaryInput(io.BytesIO(approval.model_dump_json(warnings="error").encode())),
        )
        assert release_cli.main(tuple(argv)) == 1
        captured = capsysbinary.readouterr()
        assert captured.out == b""
        assert captured.err == (release_cli.STATIC_ERROR + "\n").encode()


def test_cli_argv_limit_is_inclusive_and_checked_before_parsing(chain) -> None:
    approval = _approved(chain)
    at_limit = _argv(approval, **APPROVED_ANCHORS)
    assert len(at_limit) == release_cli.MAX_ARGV_ITEMS
    assert release_cli._bounded_argv(at_limit) == at_limit
    with pytest.raises(ValueError):
        release_cli._bounded_argv((*at_limit, "unexpected"))


def test_cli_size_depth_node_and_integer_limits_are_inclusive(monkeypatch) -> None:
    monkeypatch.setattr(
        release_cli.sys,
        "stdin",
        _BinaryInput(io.BytesIO(b" " * release_cli.MAX_STDIN_BYTES)),
    )
    assert len(release_cli._read_bounded_stdin()) == release_cli.MAX_STDIN_BYTES
    monkeypatch.setattr(
        release_cli.sys,
        "stdin",
        _BinaryInput(io.BytesIO(b" " * (release_cli.MAX_STDIN_BYTES + 1))),
    )
    with pytest.raises(ValueError):
        release_cli._read_bounded_stdin()
    assert release_cli._bounded_integer("9" * release_cli.MAX_INTEGER_DIGITS) > 0
    with pytest.raises(ValueError):
        release_cli._bounded_integer("9" * (release_cli.MAX_INTEGER_DIGITS + 1))
    at_depth: object = None
    for _ in range(release_cli.MAX_JSON_DEPTH - 1):
        at_depth = [at_depth]
    release_cli._validate_json_complexity(at_depth)
    with pytest.raises(ValueError):
        release_cli._validate_json_complexity([at_depth])
    release_cli._validate_json_complexity([None] * (release_cli.MAX_JSON_NODES - 1))
    with pytest.raises(ValueError):
        release_cli._validate_json_complexity([None] * release_cli.MAX_JSON_NODES)


def test_stdout_limit_is_inclusive(monkeypatch) -> None:
    value = {"payload": "x" * 100}
    measured = len((json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode())
    monkeypatch.setattr(release_cli, "MAX_STDOUT_BYTES", measured)
    assert len(release_cli._canonical_json(value)) == measured
    monkeypatch.setattr(release_cli, "MAX_STDOUT_BYTES", measured - 1)
    with pytest.raises(ValueError):
        release_cli._canonical_json(value)


def test_main_transport_failure_is_static_and_has_no_retry(
    chain, monkeypatch, capsysbinary
) -> None:
    approval = _approved(chain)
    monkeypatch.setattr(
        release_cli.sys,
        "stdin",
        _BinaryInput(io.BytesIO(approval.model_dump_json(warnings="error").encode())),
    )
    calls = 0

    def fail_once(payload):
        nonlocal calls
        del payload
        calls += 1
        raise OSError("C:/private/output")

    monkeypatch.setattr(release_cli, "_write_stdout", fail_once)
    assert release_cli.main(_argv(approval, **APPROVED_ANCHORS)) == 1
    captured = capsysbinary.readouterr()
    assert calls == 1
    assert captured.out == b""
    assert captured.err == (release_cli.STATIC_ERROR + "\n").encode()


def test_cli_core_exception_is_static_and_does_not_leak(chain, monkeypatch, capsysbinary) -> None:
    approval = _approved(chain)
    monkeypatch.setattr(
        release_cli.sys,
        "stdin",
        _BinaryInput(io.BytesIO(approval.model_dump_json(warnings="error").encode())),
    )
    calls = 0

    def failed(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1
        raise RuntimeError("secret payload C:/private traceback marker")

    monkeypatch.setattr(release_module, "build_publication_release_v1", failed)
    assert release_cli.main(_argv(approval, **APPROVED_ANCHORS)) == 1
    captured = capsysbinary.readouterr()
    assert calls == 1
    assert captured.out == b""
    assert captured.err == (release_cli.STATIC_ERROR + "\n").encode()


@pytest.mark.parametrize("signal", [KeyboardInterrupt(), SystemExit(19)])
def test_cli_propagates_base_interrupts_without_retry(
    chain, monkeypatch, capsysbinary, signal
) -> None:
    approval = _approved(chain)
    monkeypatch.setattr(
        release_cli.sys,
        "stdin",
        _BinaryInput(io.BytesIO(approval.model_dump_json(warnings="error").encode())),
    )
    calls = 0

    def interrupted(*args, **kwargs):
        nonlocal calls
        del args, kwargs
        calls += 1
        raise signal

    monkeypatch.setattr(release_module, "build_publication_release_v1", interrupted)
    with pytest.raises(type(signal)):
        release_cli.main(_argv(approval, **APPROVED_ANCHORS))
    captured = capsysbinary.readouterr()
    assert calls == 1
    assert captured.out == captured.err == b""


def test_stdout_is_single_write_single_flush_and_never_retries(monkeypatch) -> None:
    class Stream:
        def __init__(self, short=False):
            self.short = short
            self.writes = 0
            self.flushes = 0

        def write(self, payload):
            self.writes += 1
            return len(payload) - int(self.short)

        def flush(self):
            self.flushes += 1

    class Stdout:
        def __init__(self, stream):
            self.buffer = stream

    stream = Stream()
    monkeypatch.setattr(release_cli.sys, "stdout", Stdout(stream))
    release_cli._write_stdout(b"{}\n")
    assert (stream.writes, stream.flushes) == (1, 1)
    short = Stream(short=True)
    monkeypatch.setattr(release_cli.sys, "stdout", Stdout(short))
    with pytest.raises(OSError):
        release_cli._write_stdout(b"{}\n")
    assert (short.writes, short.flushes) == (1, 0)


def test_authentic_payload_measurements_have_documented_margin(chain) -> None:
    approval = _approved(chain)
    raw = json.loads(approval.model_dump_json(warnings="error"))
    nodes = 0
    depth_max = 0
    stack = [(raw, 1)]
    while stack:
        current, depth = stack.pop()
        nodes += 1
        depth_max = max(depth_max, depth)
        if type(current) is dict:
            stack.extend((item, depth + 1) for item in current.values())
        elif type(current) is list:
            stack.extend((item, depth + 1) for item in current)
    input_bytes = len(approval.model_dump_json(warnings="error").encode())
    output_bytes = len(
        release_cli._canonical_json(_release(approval, **APPROVED_ANCHORS).model_dump(mode="json"))
    )
    assert (input_bytes, depth_max, nodes) == (1_154_797, 15, 38_911)
    assert output_bytes == 46_934
    assert output_bytes < release_cli.MAX_STDOUT_BYTES
    assert input_bytes < release_cli.MAX_STDIN_BYTES


def test_real_subprocess_pipe_pr42_through_pr47(tmp_path: Path) -> None:
    controlled_root = tmp_path / "controlled"
    controlled_api = controlled_root / "apps" / "api"
    controlled_pack = (
        controlled_root / "rule-packs" / "it" / "national" / "iperammortamento-2026-2028"
    )
    release_cwd = controlled_root / "run" / "pr47"
    shutil.copytree(
        approval_tests.REPOSITORY_ROOT / "apps" / "api" / "app",
        controlled_api / "app",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copytree(
        approval_tests.PACK_ROOT,
        controlled_pack,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    release_cwd.mkdir(parents=True)
    assert not (release_cwd / "rule-packs").exists()
    before = approval_tests._file_inventory(controlled_root)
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
            approval_tests.CANDIDATE_ID,
            "--created-at",
            "2026-08-17T11:30:00Z",
            "--created-by",
            approval_tests.ACTOR,
        ),
        (
            sys.executable,
            "-m",
            "app.api.rule_packs.iperammortamento_runner_cli",
            "--expected-candidate-id",
            approval_tests.CANDIDATE_ID,
            "--expected-candidate-sha256",
            EXPECTED_CANDIDATE_SHA256,
            "--run-id",
            approval_tests.RUN_ID,
            "--executed-at",
            "2026-08-17T11:31:00Z",
            "--executed-by",
            approval_tests.ACTOR,
        ),
        (
            sys.executable,
            "-m",
            "app.api.rule_packs.iperammortamento_publication_readiness_cli",
            "--expected-candidate-id",
            approval_tests.CANDIDATE_ID,
            "--expected-candidate-sha256",
            EXPECTED_CANDIDATE_SHA256,
            "--expected-run-id",
            approval_tests.RUN_ID,
            "--expected-test-report-sha256",
            EXPECTED_TEST_REPORT_SHA256,
            "--expected-executed-at",
            "2026-08-17T11:31:00Z",
            "--expected-executed-by",
            approval_tests.ACTOR,
            "--evaluation-id",
            "IT.NAT.IPERAMM2026.READINESS.001",
            "--evaluated-at",
            "2026-08-17T11:32:00Z",
            "--evaluated-by",
            approval_tests.ACTOR,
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
            approval_tests.ACTOR,
            "--accountable-publisher-id",
            approval_tests.ACTOR,
            "--automated-reviewer-id",
            EXPECTED_AUTOMATED_REVIEWER_ID,
        ),
    )
    payload = None
    stdout_chain = []
    for index, command in enumerate(commands):
        process = subprocess.run(
            command,
            cwd=controlled_api if index < 3 else release_cwd,
            env=env,
            input=payload,
            capture_output=True,
            check=False,
        )
        assert process.returncode == 0 and process.stderr == b""
        process.stdout.decode("utf-8", errors="strict")
        stdout_chain.append(process.stdout)
        payload = process.stdout
    packet = IperammortamentoFinalReviewPacketV0.model_validate_json(stdout_chain[3])
    runner = IperammortamentoRunnerEnvelope.model_validate_json(stdout_chain[1])

    truth_table = (
        (
            ApprovalDecision.APPROVE,
            ApprovalDecision.APPROVE,
            0,
            0,
            APPROVE_OUTCOME_SHA256,
            APPROVAL_RECORD_SHA256,
        ),
        (
            ApprovalDecision.APPROVE,
            ApprovalDecision.REJECT,
            0,
            2,
            APPROVE_REJECT_OUTCOME_SHA256,
            APPROVE_REJECT_RECORD_SHA256,
        ),
        (
            ApprovalDecision.REJECT,
            ApprovalDecision.REJECT,
            0,
            2,
            REJECT_REJECT_OUTCOME_SHA256,
            REJECT_REJECT_RECORD_SHA256,
        ),
        (ApprovalDecision.REJECT, ApprovalDecision.APPROVE, 2, None, None, None),
    )
    for (
        evidence_decision,
        human_decision,
        approval_exit,
        release_exit,
        expected_outcome_sha256,
        expected_record_sha256,
    ) in truth_table:
        evidence = approval_tests._evidence(packet, decision=evidence_decision)
        human = approval_tests._human(packet, evidence, decision=human_decision)
        wrapper = IperammortamentoPublicationApprovalInputV1(
            packet=packet,
            runner_envelope=runner,
            automated_review_evidence=evidence,
            human_attestation=human,
        )
        approval_process = subprocess.run(
            (
                sys.executable,
                "-m",
                "app.api.rule_packs.iperammortamento_publication_approval_cli",
                *approval_tests._cli_args(wrapper),
            ),
            cwd=release_cwd,
            env=env,
            input=wrapper.model_dump_json(warnings="error").encode(),
            capture_output=True,
            check=False,
        )
        assert approval_process.returncode == approval_exit
        if release_exit is None:
            assert approval_process.stdout == b""
            continue
        assert expected_outcome_sha256 is not None
        assert expected_record_sha256 is not None
        approval = IperammortamentoPublicationApprovalOutcomeV1.model_validate_json(
            approval_process.stdout
        )
        release_process = subprocess.run(
            (
                sys.executable,
                "-m",
                "app.api.rule_packs.iperammortamento_publication_release_cli",
                *_argv(
                    approval,
                    expected_outcome_sha256=expected_outcome_sha256,
                    expected_record_sha256=expected_record_sha256,
                ),
            ),
            cwd=release_cwd,
            env=env,
            input=approval_process.stdout,
            capture_output=True,
            check=False,
        )
        assert release_process.returncode == release_exit
        release_process.stdout.decode("utf-8", errors="strict")
        released = PublicationReleaseOutcomeV1.model_validate_json(release_process.stdout)
        if release_exit == 0:
            assert release_process.stderr == b""
            assert len(released.rule_pack_release.transitions) == 17
            assert len(released.executable_rule_pack.entries) == 17
        else:
            _assert_not_released(released)
            assert release_process.stderr == (release_cli.STATIC_BLOCKED + os.linesep).encode()
    assert before == approval_tests._file_inventory(controlled_root)
    assert list(release_cwd.iterdir()) == []
