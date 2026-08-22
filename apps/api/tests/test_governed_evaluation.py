from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone

import pytest
import test_rule_engine as rule_engine_tests
from governed_evaluation_builders import (
    build_evidence_snapshot,
    eligible_evidence_snapshot,
    future_proof,
    proof_from_authorized,
    replace_item,
)
from pydantic import ValidationError

import app.api.rule_packs.governed_evaluation as core
from app.models.governed_evaluation import (
    RULE_RESULT_AUTHORITATIVE_FIELDS,
    EvidenceCompletenessReasonCode,
    EvidenceCompletenessState,
    EvidenceCompletenessV1,
    EvidenceProvenanceV1,
    EvidenceVerificationV1,
    GovernedEvaluationBlockingReasonCode,
    GovernedEvaluationSnapshotV1,
    GovernedEvaluationStatus,
    GovernedEvidenceItemV1,
    GovernedEvidenceSnapshotV1,
    GovernedResolutionProofV1,
    RuleEvidenceCompletenessV1,
    VerificationStatus,
    authoritative_rule_result_matches,
)
from app.models.rules import (
    BooleanValue,
    DateValue,
    DecimalValue,
    ExtractionMethod,
    IntegerValue,
    Operator,
    PredicateApplicability,
    ReasonCode,
    RuleEvaluationStage,
    RuleResult,
    RuleState,
    StringValue,
)
from app.api.rule_packs.governed_evaluation import (
    evaluate_governed_resolved_pack,
    project_governed_evidence,
)
from app.api.rule_packs.governed_evaluation_hashes import (
    governed_evaluation_snapshot_record_sha256,
)
from app.rules.engine import evaluate_rule

SCENARIO_SNAPSHOT_GOLDENS = {
    ("ELIGIBLE", "COMPLETE"): ("5261d5579097f4c3bc22a46858ea58f41e262ac562b987e576716bce04468478"),
    ("NOT_ELIGIBLE", "COMPLETE"): (
        "878742abba6484da7ea9cfa3a4d51c5b66e4a3c3082dd54a1d1c1ae0423c0ea6"
    ),
    ("NOT_ELIGIBLE", "INCOMPLETE"): (
        "5d6b33d3cf0700e56a9f720808c42218c34fda7d6bf8f480382d07486273dbd8"
    ),
    ("NOT_DETERMINABLE", "INCOMPLETE"): (
        "247cf772a47f6032ec7933a4736ec62c4e6cf3f49cc0bc4bb7e0c540b824d9bd"
    ),
    ("NOT_DETERMINABLE", "NOT_REQUIRED"): (
        "77762e1c77de8851e321c1dc44c8c7bea9bebb860e2bb16d425286a0a8401da0"
    ),
}


def _item_for_path(snapshot, path):
    return next(item for item in snapshot.evidence_items if item.fact_assertion.fact_path == path)


def _replace_component(item, field, component):
    values = item.model_dump(mode="python", exclude={field})
    return GovernedEvidenceItemV1(**values, **{field: component})


def _with_value(snapshot, path, value):
    item = _item_for_path(snapshot, path)
    assertion = item.fact_assertion.model_copy(update={"value": value})
    return replace_item(
        snapshot,
        item.evidence_id,
        _replace_component(item, "fact_assertion", assertion),
    )


def _without_path(snapshot, path):
    return build_evidence_snapshot(
        tuple(item for item in snapshot.evidence_items if item.fact_assertion.fact_path != path)
    )


def _core(snapshot=None, proof=None):
    return evaluate_governed_resolved_pack(
        proof_from_authorized() if proof is None else proof,
        eligible_evidence_snapshot() if snapshot is None else snapshot,
    )


def _constructed_rehashed_snapshot(snapshot, **changes):
    values = {
        name: getattr(snapshot, name)
        for name in GovernedEvaluationSnapshotV1.model_fields
        if name != "governed_evaluation_snapshot_sha256"
    }
    values.update(changes)
    digest = governed_evaluation_snapshot_record_sha256(**values)
    return GovernedEvaluationSnapshotV1.model_construct(
        **values, governed_evaluation_snapshot_sha256=digest
    )


def _assert_completed(outcome, legal, completeness, *, golden=False):
    assert outcome.status is GovernedEvaluationStatus.COMPLETED
    assert outcome.snapshot is not None
    assert outcome.snapshot.legal_eligibility.value == legal
    assert outcome.snapshot.evidence_completeness.overall_state.value == completeness
    if golden:
        assert (
            outcome.snapshot.governed_evaluation_snapshot_sha256
            == (SCENARIO_SNAPSHOT_GOLDENS[(legal, completeness)])
        )
    return outcome.snapshot


def test_eligible_complete_nominal_snapshot_is_autonomous_and_deterministic() -> None:
    proof = proof_from_authorized()
    evidence = eligible_evidence_snapshot()
    first = _assert_completed(_core(evidence, proof), "ELIGIBLE", "COMPLETE", golden=True)
    second = _assert_completed(_core(evidence, proof), "ELIGIBLE", "COMPLETE", golden=True)
    assert first == second
    assert first.resolution_proof.executable_rule_pack == proof.executable_rule_pack
    assert first.evidence_snapshot == evidence
    assert first.evaluated_fact_set.facts
    assert len(first.rule_results) == len(proof.executable_rule_pack.entries)


def test_not_eligible_complete() -> None:
    evidence = _with_value(
        eligible_evidence_snapshot(),
        "applicant.has_applicable_interdictive_sanction_231",
        BooleanValue(type="boolean", value=True),
    )
    _assert_completed(_core(evidence), "NOT_ELIGIBLE", "COMPLETE", golden=True)


def test_not_eligible_incomplete() -> None:
    evidence = _with_value(
        eligible_evidence_snapshot(),
        "applicant.has_applicable_interdictive_sanction_231",
        BooleanValue(type="boolean", value=True),
    )
    evidence = _without_path(evidence, "investment.asset_is_new")
    _assert_completed(_core(evidence), "NOT_ELIGIBLE", "INCOMPLETE", golden=True)


def test_not_determinable_incomplete() -> None:
    evidence = _without_path(eligible_evidence_snapshot(), "investment.asset_is_new")
    _assert_completed(_core(evidence), "NOT_DETERMINABLE", "INCOMPLETE", golden=True)


def test_not_determinable_not_required() -> None:
    proof = proof_from_authorized()
    snapshot = _assert_completed(
        _core(build_evidence_snapshot(()), future_proof(proof)),
        "NOT_DETERMINABLE",
        "NOT_REQUIRED",
        golden=True,
    )
    assert all(
        item.state is EvidenceCompletenessState.NOT_REQUIRED
        for item in snapshot.evidence_completeness.rule_assessments
    )


@pytest.mark.parametrize(
    ("legal", "target"),
    [
        ("ELIGIBLE", EvidenceCompletenessState.INCOMPLETE),
        ("ELIGIBLE", EvidenceCompletenessState.NOT_REQUIRED),
        ("NOT_ELIGIBLE", EvidenceCompletenessState.NOT_REQUIRED),
        ("NOT_DETERMINABLE", EvidenceCompletenessState.COMPLETE),
    ],
)
def test_forbidden_legal_completeness_combinations_reject_coordinated_rehash(legal, target) -> None:
    evidence = eligible_evidence_snapshot()
    if legal == "NOT_ELIGIBLE":
        evidence = _with_value(
            evidence,
            "applicant.has_applicable_interdictive_sanction_231",
            BooleanValue(type="boolean", value=True),
        )
        snapshot = _core(evidence).snapshot
    elif legal == "NOT_DETERMINABLE":
        snapshot = _core(_without_path(evidence, "investment.asset_is_new")).snapshot
    else:
        snapshot = _core(evidence).snapshot
    assert snapshot is not None
    changed = []
    for index, assessment in enumerate(snapshot.evidence_completeness.rule_assessments):
        if target is EvidenceCompletenessState.COMPLETE:
            state = EvidenceCompletenessState.COMPLETE
            reasons = ()
        elif target is EvidenceCompletenessState.INCOMPLETE and index == 0:
            state = EvidenceCompletenessState.INCOMPLETE
            reasons = (EvidenceCompletenessReasonCode.FACT_MISSING,)
        elif target is EvidenceCompletenessState.INCOMPLETE:
            state = assessment.state
            reasons = assessment.reason_codes
        else:
            state = EvidenceCompletenessState.NOT_REQUIRED
            reasons = (EvidenceCompletenessReasonCode.RULE_NOT_APPLICABLE,)
        changed.append(
            RuleEvidenceCompletenessV1(
                rule_id=assessment.rule_id,
                rule_version=assessment.rule_version,
                state=state,
                reason_codes=reasons,
                evidence_ids=(
                    assessment.evidence_ids
                    if state is not EvidenceCompletenessState.NOT_REQUIRED
                    else ()
                ),
            )
        )
    completeness = EvidenceCompletenessV1(
        overall_state=target,
        rule_assessments=tuple(changed),
    )
    values = {
        field: getattr(snapshot, field)
        for field in snapshot.__class__.model_fields
        if field != "governed_evaluation_snapshot_sha256"
    }
    values["evidence_completeness"] = completeness
    digest = governed_evaluation_snapshot_record_sha256(**values)
    with pytest.raises(ValidationError):
        GovernedEvaluationSnapshotV1(**values, governed_evaluation_snapshot_sha256=digest)


@pytest.mark.parametrize(
    "attack",
    [
        "foreign_reason",
        "missing_reason",
        "duplicate_reason",
        "reason_order",
        "extra_assessment",
        "missing_assessment",
        "complete_unauthorized",
        "incomplete_unmotivated",
        "not_required_unmotivated",
    ],
)
def test_exact_completeness_rejects_coordinated_rehashed_mutation(attack) -> None:
    if attack in {
        "foreign_reason",
        "missing_reason",
        "duplicate_reason",
        "reason_order",
        "complete_unauthorized",
    }:
        snapshot = _core(
            _without_path(eligible_evidence_snapshot(), "investment.asset_is_new")
        ).snapshot
    else:
        snapshot = _core().snapshot
    assert snapshot is not None
    assessments = list(snapshot.evidence_completeness.rule_assessments)
    index = next(
        (
            offset
            for offset, assessment in enumerate(assessments)
            if assessment.state is EvidenceCompletenessState.INCOMPLETE
        ),
        0,
    )
    current = assessments[index]
    if attack == "foreign_reason":
        reasons = tuple(
            sorted(
                (*current.reason_codes, EvidenceCompletenessReasonCode.EVIDENCE_EXPIRED),
                key=lambda item: item.value,
            )
        )
        assessments[index] = current.model_copy(update={"reason_codes": reasons})
    elif attack == "missing_reason":
        assessments[index] = RuleEvidenceCompletenessV1.model_construct(
            **current.model_dump(mode="python", exclude={"reason_codes"}), reason_codes=()
        )
    elif attack == "duplicate_reason":
        assessments[index] = RuleEvidenceCompletenessV1.model_construct(
            **current.model_dump(mode="python", exclude={"reason_codes"}),
            reason_codes=(*current.reason_codes, *current.reason_codes),
        )
    elif attack == "reason_order":
        assessments[index] = RuleEvidenceCompletenessV1.model_construct(
            **current.model_dump(mode="python", exclude={"reason_codes"}),
            reason_codes=(
                EvidenceCompletenessReasonCode.FACT_MISSING,
                EvidenceCompletenessReasonCode.EVIDENCE_EXPIRED,
            ),
        )
    elif attack == "extra_assessment":
        assessments.append(current.model_copy(update={"rule_id": "IT.TEST.HOSTILE.001"}))
    elif attack == "missing_assessment":
        assessments.pop()
    elif attack == "complete_unauthorized":
        assessments[index] = current.model_copy(
            update={"state": EvidenceCompletenessState.COMPLETE, "reason_codes": ()}
        )
    elif attack == "incomplete_unmotivated":
        assessments[index] = current.model_copy(
            update={
                "state": EvidenceCompletenessState.INCOMPLETE,
                "reason_codes": (EvidenceCompletenessReasonCode.FACT_MISSING,),
            }
        )
    else:
        assessments[index] = current.model_copy(
            update={
                "state": EvidenceCompletenessState.NOT_REQUIRED,
                "reason_codes": (EvidenceCompletenessReasonCode.RULE_NOT_APPLICABLE,),
            }
        )
    states = {assessment.state for assessment in assessments}
    overall = (
        EvidenceCompletenessState.INCOMPLETE
        if EvidenceCompletenessState.INCOMPLETE in states
        else EvidenceCompletenessState.COMPLETE
        if EvidenceCompletenessState.COMPLETE in states
        else EvidenceCompletenessState.NOT_REQUIRED
    )
    completeness = EvidenceCompletenessV1.model_construct(
        overall_state=overall, rule_assessments=tuple(assessments)
    )
    hostile = _constructed_rehashed_snapshot(snapshot, evidence_completeness=completeness)
    with pytest.raises(ValidationError):
        GovernedEvaluationSnapshotV1.model_validate_json(
            hostile.model_dump_json(warnings="error"), strict=True
        )


@pytest.mark.parametrize(
    ("mutation", "expected_reason"),
    [
        ("missing", EvidenceCompletenessReasonCode.FACT_MISSING),
        ("null", EvidenceCompletenessReasonCode.VALUE_NULL),
        ("wrong_type", EvidenceCompletenessReasonCode.TYPE_MISMATCH),
        ("unqualified", EvidenceCompletenessReasonCode.EVIDENCE_NOT_QUALIFIED),
        ("pending", EvidenceCompletenessReasonCode.VERIFICATION_PENDING),
        ("rejected", EvidenceCompletenessReasonCode.VERIFICATION_REJECTED),
        ("expired", EvidenceCompletenessReasonCode.EVIDENCE_EXPIRED),
        ("future", EvidenceCompletenessReasonCode.EVIDENCE_NOT_YET_VALID),
        (
            "assertion_future",
            EvidenceCompletenessReasonCode.ASSERTION_NOT_YET_EFFECTIVE,
        ),
        ("assertion_expired", EvidenceCompletenessReasonCode.ASSERTION_EXPIRED),
        ("conflict", EvidenceCompletenessReasonCode.EVIDENCE_CONFLICT),
    ],
)
def test_evidence_conditions_are_valid_evaluation_results(mutation, expected_reason) -> None:
    path = "investment.asset_is_new"
    snapshot = eligible_evidence_snapshot()
    item = _item_for_path(snapshot, path)
    if mutation == "missing":
        changed = _without_path(snapshot, path)
    elif mutation == "null":
        changed = _with_value(snapshot, path, None)
    elif mutation == "wrong_type":
        changed = _with_value(snapshot, path, StringValue(type="string", value="yes"))
    elif mutation == "unqualified":
        provenance = EvidenceProvenanceV1(
            extraction_method=ExtractionMethod.DOCUMENT_EXTRACTED,
            observed_at=item.provenance.observed_at,
            observation_version=item.provenance.observation_version,
        )
        changed = replace_item(
            snapshot,
            item.evidence_id,
            _replace_component(item, "provenance", provenance),
        )
    elif mutation in {"pending", "rejected"}:
        status = (
            VerificationStatus.PENDING if mutation == "pending" else VerificationStatus.REJECTED
        )
        verification = EvidenceVerificationV1(
            verification_status=status,
            verified_at=None,
            valid_from=item.verification.valid_from,
            valid_until=None,
        )
        changed = replace_item(
            snapshot,
            item.evidence_id,
            _replace_component(item, "verification", verification),
        )
    elif mutation in {"expired", "future"}:
        verification = EvidenceVerificationV1(
            verification_status=VerificationStatus.VERIFIED,
            verified_at=item.verification.verified_at,
            valid_from=(
                datetime(2026, 8, 21, tzinfo=UTC)
                if mutation == "future"
                else item.verification.valid_from
            ),
            valid_until=(datetime(2026, 8, 20, tzinfo=UTC) if mutation == "expired" else None),
        )
        changed = replace_item(
            snapshot,
            item.evidence_id,
            _replace_component(item, "verification", verification),
        )
    elif mutation in {"assertion_future", "assertion_expired"}:
        assertion = item.fact_assertion.model_copy(
            update={
                "effective_from": (
                    datetime(2026, 8, 21, tzinfo=UTC)
                    if mutation == "assertion_future"
                    else datetime(2026, 1, 1, tzinfo=UTC)
                ),
                "effective_to": (
                    datetime(2026, 8, 20, tzinfo=UTC) if mutation == "assertion_expired" else None
                ),
            }
        )
        changed = replace_item(
            snapshot,
            item.evidence_id,
            _replace_component(item, "fact_assertion", assertion),
        )
    else:
        conflicting = GovernedEvidenceItemV1(
            evidence_id="EV.CONFLICT.ASSET.NEW",
            fact_assertion=item.fact_assertion.model_copy(
                update={"value": BooleanValue(type="boolean", value=False)}
            ),
            source=item.source,
            provenance=item.provenance,
            verification=item.verification,
        )
        changed = build_evidence_snapshot((*snapshot.evidence_items, conflicting))
    governed = _assert_completed(_core(changed), "NOT_DETERMINABLE", "INCOMPLETE")
    assessment = next(
        value
        for value in governed.evidence_completeness.rule_assessments
        if value.rule_id.endswith("INV.001")
    )
    assert expected_reason in assessment.reason_codes


def test_verification_filters_but_qualification_remains_rule_specific() -> None:
    path = "investment.asset_is_new"
    evidence = eligible_evidence_snapshot()
    item = _item_for_path(evidence, path)
    pending = EvidenceVerificationV1(
        verification_status=VerificationStatus.PENDING,
        verified_at=None,
        valid_from=item.verification.valid_from,
        valid_until=None,
    )
    pending_snapshot = replace_item(
        evidence,
        item.evidence_id,
        _replace_component(item, "verification", pending),
    )
    pending_result = _assert_completed(_core(pending_snapshot), "NOT_DETERMINABLE", "INCOMPLETE")
    assert item.evidence_id not in {
        observation.evidence.evidence_id
        for fact in pending_result.evaluated_fact_set.facts
        for observation in fact.observations
    }
    provenance = item.provenance.model_copy(
        update={"extraction_method": ExtractionMethod.DOCUMENT_EXTRACTED}
    )
    unqualified_snapshot = replace_item(
        evidence,
        item.evidence_id,
        _replace_component(item, "provenance", provenance),
    )
    unqualified_result = _assert_completed(
        _core(unqualified_snapshot), "NOT_DETERMINABLE", "INCOMPLETE"
    )
    assert item.evidence_id in {
        observation.evidence.evidence_id
        for fact in unqualified_result.evaluated_fact_set.facts
        for observation in fact.observations
    }


def test_extra_excluded_evidence_does_not_make_complete_rule_incomplete() -> None:
    evidence = eligible_evidence_snapshot()
    base = _item_for_path(evidence, "investment.asset_is_new")
    rejected = GovernedEvidenceItemV1(
        evidence_id="EV.EXTRA.REJECTED",
        fact_assertion=base.fact_assertion,
        source=base.source,
        provenance=base.provenance,
        verification=EvidenceVerificationV1(
            verification_status=VerificationStatus.REJECTED,
            verified_at=None,
            valid_from=None,
            valid_until=None,
        ),
    )
    changed = build_evidence_snapshot((*evidence.evidence_items, rejected))
    result = _assert_completed(_core(changed), "ELIGIBLE", "COMPLETE")
    assert any(item.evidence_id == rejected.evidence_id for item in result.excluded_evidence)


@pytest.mark.parametrize(
    ("observed_offset", "verified_offset", "expected_reasons"),
    [
        (0, 0, ()),
        (0, 1, (EvidenceCompletenessReasonCode.EVIDENCE_VERIFIED_AFTER_AS_OF,)),
        (
            1,
            1,
            (
                EvidenceCompletenessReasonCode.EVIDENCE_OBSERVED_AFTER_AS_OF,
                EvidenceCompletenessReasonCode.EVIDENCE_VERIFIED_AFTER_AS_OF,
            ),
        ),
    ],
)
def test_observed_and_verified_as_of_boundary(
    observed_offset, verified_offset, expected_reasons
) -> None:
    evidence = eligible_evidence_snapshot()
    item = _item_for_path(evidence, "investment.asset_is_new")
    as_of = proof_from_authorized().resolution_record.as_of
    replacement = GovernedEvidenceItemV1(
        **item.model_dump(mode="python", exclude={"provenance", "verification"}),
        provenance=EvidenceProvenanceV1(
            extraction_method=item.provenance.extraction_method,
            observed_at=as_of + timedelta(seconds=observed_offset),
            observation_version=item.provenance.observation_version,
        ),
        verification=EvidenceVerificationV1(
            verification_status=VerificationStatus.VERIFIED,
            verified_at=as_of + timedelta(seconds=verified_offset),
            valid_from=item.verification.valid_from,
            valid_until=item.verification.valid_until,
        ),
    )
    outcome = _core(replace_item(evidence, item.evidence_id, replacement))
    assert outcome.status is GovernedEvaluationStatus.COMPLETED
    assert outcome.snapshot is not None
    excluded = {value.evidence_id: value for value in outcome.snapshot.excluded_evidence}
    if expected_reasons:
        assert (
            tuple(
                EvidenceCompletenessReasonCode(reason.value)
                for reason in excluded[item.evidence_id].reason_codes
            )
            == expected_reasons
        )
        assessment = next(
            value
            for value in outcome.snapshot.evidence_completeness.rule_assessments
            if value.rule_id.endswith("INV.001")
        )
        assert assessment.reason_codes == expected_reasons
    else:
        assert item.evidence_id not in excluded


@pytest.mark.parametrize(
    "as_of",
    [
        datetime(2026, 8, 20),
        datetime(2026, 8, 20, tzinfo=timezone(timedelta(hours=1))),
        datetime(2026, 8, 20, tzinfo=UTC, microsecond=1),
    ],
)
def test_public_projection_rejects_noncanonical_as_of(as_of) -> None:
    with pytest.raises(ValueError):
        project_governed_evidence(eligible_evidence_snapshot(), as_of=as_of)


@pytest.mark.parametrize("attack", ["temporal_relation", "status", "timestamp", "hash"])
def test_public_projection_revalidates_model_construct_snapshot(attack) -> None:
    snapshot = eligible_evidence_snapshot()
    item = snapshot.evidence_items[0]
    as_of = proof_from_authorized().resolution_record.as_of
    provenance = item.provenance
    verification = item.verification
    digest = snapshot.evidence_snapshot_sha256
    if attack == "temporal_relation":
        provenance = EvidenceProvenanceV1.model_construct(
            extraction_method=provenance.extraction_method,
            observed_at=as_of,
            observation_version=provenance.observation_version,
        )
        verification = EvidenceVerificationV1.model_construct(
            verification_status=VerificationStatus.VERIFIED,
            verified_at=as_of - timedelta(seconds=1),
            valid_from=None,
            valid_until=None,
        )
    elif attack == "status":
        verification = EvidenceVerificationV1.model_construct(
            verification_status=VerificationStatus.PENDING,
            verified_at=as_of,
            valid_from=None,
            valid_until=None,
        )
    elif attack == "timestamp":
        provenance = EvidenceProvenanceV1.model_construct(
            extraction_method=provenance.extraction_method,
            observed_at=as_of.replace(microsecond=1),
            observation_version=provenance.observation_version,
        )
    else:
        digest = "0" * 64
    hostile_item = GovernedEvidenceItemV1.model_construct(
        evidence_id=item.evidence_id,
        fact_assertion=item.fact_assertion,
        source=item.source,
        provenance=provenance,
        verification=verification,
    )
    hostile = GovernedEvidenceSnapshotV1.model_construct(
        evidence_items=(hostile_item, *snapshot.evidence_items[1:]),
        evidence_snapshot_sha256=digest,
    )
    with pytest.raises(ValueError, match="snapshot input is not coherent"):
        project_governed_evidence(hostile, as_of=as_of)


def test_public_projection_propagates_control_exceptions(monkeypatch) -> None:
    snapshot = eligible_evidence_snapshot()

    def fail(*args, **kwargs):
        raise MemoryError

    monkeypatch.setattr(GovernedEvidenceSnapshotV1, "model_validate_json", fail)
    with pytest.raises(MemoryError):
        project_governed_evidence(
            snapshot,
            as_of=proof_from_authorized().resolution_record.as_of,
        )


def test_future_conflicting_assertion_is_excluded_without_hiding_it() -> None:
    evidence = eligible_evidence_snapshot()
    item = _item_for_path(evidence, "investment.asset_is_new")
    as_of = proof_from_authorized().resolution_record.as_of
    future = GovernedEvidenceItemV1(
        evidence_id="EV.FUTURE.CONFLICT",
        fact_assertion=item.fact_assertion.model_copy(
            update={"value": BooleanValue(type="boolean", value=False)}
        ),
        source=item.source,
        provenance=item.provenance.model_copy(update={"observed_at": as_of + timedelta(seconds=1)}),
        verification=item.verification.model_copy(
            update={"verified_at": as_of + timedelta(seconds=1)}
        ),
    )
    outcome = _core(build_evidence_snapshot((*evidence.evidence_items, future)))
    governed = _assert_completed(outcome, "ELIGIBLE", "COMPLETE")
    excluded = next(
        item for item in governed.excluded_evidence if item.evidence_id == future.evidence_id
    )
    assert set(reason.value for reason in excluded.reason_codes) == {
        "EVIDENCE_OBSERVED_AFTER_AS_OF",
        "EVIDENCE_VERIFIED_AFTER_AS_OF",
    }


@pytest.mark.parametrize("status", [VerificationStatus.PENDING, VerificationStatus.REJECTED])
def test_non_verified_future_evidence_preserves_all_temporal_explanations(status) -> None:
    evidence = eligible_evidence_snapshot()
    item = _item_for_path(evidence, "investment.asset_is_new")
    as_of = proof_from_authorized().resolution_record.as_of
    future = as_of + timedelta(seconds=1)
    replacement = GovernedEvidenceItemV1(
        **item.model_dump(mode="python", exclude={"fact_assertion", "provenance", "verification"}),
        fact_assertion=item.fact_assertion.model_copy(update={"effective_from": future}),
        provenance=item.provenance.model_copy(update={"observed_at": future}),
        verification=EvidenceVerificationV1(
            verification_status=status,
            verified_at=None,
            valid_from=future,
            valid_until=None,
        ),
    )
    outcome = _core(replace_item(evidence, item.evidence_id, replacement))
    assert outcome.status is GovernedEvaluationStatus.COMPLETED
    assert outcome.snapshot is not None
    excluded = next(
        value
        for value in outcome.snapshot.excluded_evidence
        if value.evidence_id == item.evidence_id
    )
    assert set(reason.value for reason in excluded.reason_codes) == {
        f"VERIFICATION_{status.value}",
        "EVIDENCE_OBSERVED_AFTER_AS_OF",
        "EVIDENCE_NOT_YET_VALID",
        "ASSERTION_NOT_YET_EFFECTIVE",
    }


def test_grouping_is_independent_from_input_order() -> None:
    evidence = eligible_evidence_snapshot()
    reordered = GovernedEvidenceSnapshotV1(
        evidence_items=tuple(reversed(evidence.evidence_items)),
        evidence_snapshot_sha256=evidence.evidence_snapshot_sha256,
    )
    first = _assert_completed(_core(evidence), "ELIGIBLE", "COMPLETE")
    second = _assert_completed(_core(reordered), "ELIGIBLE", "COMPLETE")
    assert first.evaluated_fact_set == second.evaluated_fact_set
    assert first.evaluated_fact_set_sha256 == second.evaluated_fact_set_sha256


def test_exactly_once_per_rule_and_once_for_aggregate(monkeypatch) -> None:
    proof = proof_from_authorized()
    real_rule = core.evaluate_rule
    real_aggregate = core.aggregate_results
    counts = {"rule": 0, "aggregate": 0}

    def counted_rule(*args, **kwargs):
        counts["rule"] += 1
        return real_rule(*args, **kwargs)

    def counted_aggregate(*args, **kwargs):
        counts["aggregate"] += 1
        return real_aggregate(*args, **kwargs)

    monkeypatch.setattr(core, "evaluate_rule", counted_rule)
    monkeypatch.setattr(core, "aggregate_results", counted_aggregate)
    _assert_completed(_core(proof=proof), "ELIGIBLE", "COMPLETE")
    assert counts == {"rule": len(proof.executable_rule_pack.entries), "aggregate": 1}


@pytest.mark.parametrize(
    ("operator", "observed", "expected", "state"),
    [
        (
            Operator.EQUALS,
            StringValue(type="string", value="a"),
            StringValue(type="string", value="a"),
            RuleState.PASS,
        ),
        (
            Operator.EQUALS,
            BooleanValue(type="boolean", value=False),
            BooleanValue(type="boolean", value=True),
            RuleState.FAIL,
        ),
        (
            Operator.NOT_EQUALS,
            BooleanValue(type="boolean", value=False),
            BooleanValue(type="boolean", value=True),
            RuleState.PASS,
        ),
        (Operator.EXISTS, IntegerValue(type="integer", value=1), None, RuleState.PASS),
        (
            Operator.IN,
            StringValue(type="string", value="b"),
            (StringValue(type="string", value="a"), StringValue(type="string", value="b")),
            RuleState.PASS,
        ),
        (
            Operator.IN,
            StringValue(type="string", value="c"),
            (StringValue(type="string", value="a"), StringValue(type="string", value="b")),
            RuleState.FAIL,
        ),
        (
            Operator.GTE,
            IntegerValue(type="integer", value=10),
            IntegerValue(type="integer", value=9),
            RuleState.PASS,
        ),
        (
            Operator.GTE,
            DecimalValue(type="decimal", value="9.9"),
            DecimalValue(type="decimal", value="10"),
            RuleState.FAIL,
        ),
        (
            Operator.LTE,
            DateValue(type="date", value="2026-07-31"),
            DateValue(type="date", value="2026-07-31"),
            RuleState.PASS,
        ),
    ],
)
def test_semantic_oracle_matches_engine_operator_and_type_matrix(
    operator, observed, expected, state
) -> None:
    rule = rule_engine_tests.make_rule(operator=operator, expected=expected)
    facts = rule_engine_tests.fact_set(
        rule_engine_tests.fact(rule.fact_path, rule_engine_tests.observation(observed))
    )
    result = evaluate_rule(rule, facts, rule_engine_tests.CONTEXT)
    assert result.state is state
    assert authoritative_rule_result_matches(result, rule, facts, rule_engine_tests.CONTEXT)


@pytest.mark.parametrize(
    ("facts", "state"),
    [
        (rule_engine_tests.fact_set(), RuleState.UNKNOWN),
        (
            rule_engine_tests.fact_set(
                rule_engine_tests.fact("company.value", rule_engine_tests.observation(None))
            ),
            RuleState.UNKNOWN,
        ),
        (
            rule_engine_tests.fact_set(
                rule_engine_tests.fact(
                    "company.value",
                    rule_engine_tests.observation(IntegerValue(type="integer", value=1)),
                )
            ),
            RuleState.UNKNOWN,
        ),
        (
            rule_engine_tests.fact_set(
                rule_engine_tests.fact(
                    "company.value",
                    rule_engine_tests.observation(StringValue(type="string", value="a"), "ev-a"),
                    rule_engine_tests.observation(StringValue(type="string", value="b"), "ev-b"),
                )
            ),
            RuleState.CONFLICT,
        ),
    ],
)
def test_semantic_oracle_matches_engine_missing_null_type_and_conflict(facts, state) -> None:
    rule = rule_engine_tests.make_rule(expected=StringValue(type="string", value="a"))
    result = evaluate_rule(rule, facts, rule_engine_tests.CONTEXT)
    assert result.state is state
    assert authoritative_rule_result_matches(result, rule, facts, rule_engine_tests.CONTEXT)


@pytest.mark.parametrize(
    ("applicability_value", "state"),
    [
        (BooleanValue(type="boolean", value=True), RuleState.PASS),
        (BooleanValue(type="boolean", value=False), RuleState.NOT_APPLICABLE),
        (None, RuleState.UNKNOWN),
    ],
)
def test_semantic_oracle_matches_engine_applicability_paths(applicability_value, state) -> None:
    applicability = PredicateApplicability(
        mode="predicate",
        fact_path="company.applies",
        operator=Operator.EQUALS,
        expected=BooleanValue(type="boolean", value=True),
    )
    rule = rule_engine_tests.make_rule(
        expected=StringValue(type="string", value="ok"), applicability=applicability
    )
    facts = [
        rule_engine_tests.fact(
            rule.fact_path,
            rule_engine_tests.observation(StringValue(type="string", value="ok"), "ev-value"),
        )
    ]
    if applicability_value is not None:
        facts.append(
            rule_engine_tests.fact(
                "company.applies",
                rule_engine_tests.observation(applicability_value, "ev-applies"),
            )
        )
    fact_set = rule_engine_tests.fact_set(*facts)
    result = evaluate_rule(rule, fact_set, rule_engine_tests.CONTEXT)
    assert result.state is state
    assert authoritative_rule_result_matches(result, rule, fact_set, rule_engine_tests.CONTEXT)


def test_semantic_oracle_matches_engine_effective_period_and_rejects_future_operator() -> None:
    rule = rule_engine_tests.make_rule(effective_from=date(2027, 1, 1))
    result = evaluate_rule(rule, rule_engine_tests.fact_set(), rule_engine_tests.CONTEXT)
    assert result.state is RuleState.NOT_APPLICABLE
    assert authoritative_rule_result_matches(
        result, rule, rule_engine_tests.fact_set(), rule_engine_tests.CONTEXT
    )
    future = rule_engine_tests.make_rule().model_copy(update={"operator": "future_operator"})
    with pytest.raises(ValueError, match="unsupported operator"):
        authoritative_rule_result_matches(
            result,
            future,
            rule_engine_tests.fact_set(
                rule_engine_tests.fact(
                    future.fact_path,
                    rule_engine_tests.observation(StringValue(type="string", value="x")),
                )
            ),
            rule_engine_tests.CONTEXT,
        )


def test_semantic_oracle_field_classification_is_exhaustive() -> None:
    assert set(RuleResult.model_fields) == set(RULE_RESULT_AUTHORITATIVE_FIELDS)


@pytest.mark.parametrize(
    "attack",
    [
        "pass_to_fail",
        "fail_to_pass",
        "unknown_to_pass",
        "unknown_to_fail",
        "observed",
        "reason",
        "stage",
        "rule_id",
        "requirement_binding",
        "message",
    ],
)
def test_semantic_oracle_rejects_exact_pydantic_valid_hostile_results(attack, monkeypatch) -> None:
    proof = proof_from_authorized()
    evidence = eligible_evidence_snapshot()
    if attack == "fail_to_pass":
        evidence = _with_value(
            evidence,
            "applicant.has_applicable_interdictive_sanction_231",
            BooleanValue(type="boolean", value=True),
        )
    elif attack in {"unknown_to_pass", "unknown_to_fail", "reason"}:
        evidence = _with_value(
            evidence,
            "investment.asset_is_new",
            StringValue(type="string", value="yes"),
        )
    elif attack == "stage":
        item = _item_for_path(evidence, "investment.asset_is_new")
        evidence = replace_item(
            evidence,
            item.evidence_id,
            _replace_component(
                item,
                "provenance",
                item.provenance.model_copy(
                    update={"extraction_method": ExtractionMethod.DOCUMENT_EXTRACTED}
                ),
            ),
        )

    real_rule = core.evaluate_rule
    real_aggregate = core.aggregate_results
    calls: list[str] = []
    aggregate_calls = 0
    attacked = False

    def hostile(rule, facts, context):
        nonlocal attacked
        calls.append(rule.id)
        result = real_rule(rule, facts, context)
        values = result.model_dump(mode="python")
        should_attack = False
        if attack in {"pass_to_fail", "observed", "rule_id", "requirement_binding", "message"}:
            should_attack = result.state is RuleState.PASS
        elif attack == "fail_to_pass":
            should_attack = result.state is RuleState.FAIL
        else:
            should_attack = result.state is RuleState.UNKNOWN
        if attacked or not should_attack:
            return result
        attacked = True
        if attack == "pass_to_fail":
            values.update(
                state=RuleState.FAIL,
                reason_code=ReasonCode.PREDICATE_NOT_SATISFIED,
                message=rule.messages.fail,
            )
        elif attack == "fail_to_pass":
            values.update(
                state=RuleState.PASS,
                reason_code=ReasonCode.PREDICATE_SATISFIED,
                message=rule.messages.pass_message,
            )
        elif attack in {"unknown_to_pass", "unknown_to_fail"}:
            state = RuleState.PASS if attack.endswith("pass") else RuleState.FAIL
            values.update(
                state=state,
                reason_code=(
                    ReasonCode.PREDICATE_SATISFIED
                    if state is RuleState.PASS
                    else ReasonCode.PREDICATE_NOT_SATISFIED
                ),
                message=rule.messages.pass_message
                if state is RuleState.PASS
                else rule.messages.fail,
            )
        elif attack == "observed":
            values["observed"] = BooleanValue(type="boolean", value=not result.observed.value)
        elif attack == "reason":
            values["reason_code"] = ReasonCode.EVIDENCE_NOT_QUALIFIED
        elif attack == "stage":
            values["evaluation_stage"] = RuleEvaluationStage.APPLICABILITY
        elif attack == "rule_id":
            values["rule_id"] = "HOSTILE.RULE.ID"
        elif attack == "requirement_binding":
            foreign = next(
                item.evidence.evidence_id
                for fact in facts.facts
                if fact.path != rule.fact_path
                for item in fact.observations
            )
            values["used_evidence_ids"] = tuple(
                sorted(set(result.applicability_evidence_ids) | {foreign})
            )
        else:
            values["message"] = "hostile but schema-valid message"
        hostile_result = RuleResult(**values)
        assert type(hostile_result) is RuleResult
        assert (
            RuleResult.model_validate_json(
                hostile_result.model_dump_json(warnings="error"), strict=True
            )
            == hostile_result
        )
        return hostile_result

    def counted_aggregate(*args, **kwargs):
        nonlocal aggregate_calls
        aggregate_calls += 1
        return real_aggregate(*args, **kwargs)

    monkeypatch.setattr(core, "evaluate_rule", hostile)
    monkeypatch.setattr(core, "aggregate_results", counted_aggregate)
    outcome = evaluate_governed_resolved_pack(proof, evidence)
    assert attacked
    assert outcome.status is GovernedEvaluationStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is (
        GovernedEvaluationBlockingReasonCode.RULE_RESULT_INCOHERENT
    )
    assert len(calls) == len(set(calls))
    assert aggregate_calls == 0


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("resolution", GovernedEvaluationBlockingReasonCode.INPUT_RESOLUTION_INCOHERENT),
        ("evidence", GovernedEvaluationBlockingReasonCode.INPUT_EVIDENCE_SNAPSHOT_INCOHERENT),
        ("limit", GovernedEvaluationBlockingReasonCode.INPUT_LIMIT_EXCEEDED),
        ("binding", GovernedEvaluationBlockingReasonCode.PACK_BINDING_MISMATCH),
        ("rule", GovernedEvaluationBlockingReasonCode.RULE_RESULT_INCOHERENT),
        ("aggregate", GovernedEvaluationBlockingReasonCode.AGGREGATE_MISMATCH),
        ("snapshot", GovernedEvaluationBlockingReasonCode.SNAPSHOT_BUILD_FAILED),
    ],
)
def test_core_reason_codes_have_public_reachable_paths(kind, expected, monkeypatch) -> None:
    proof = proof_from_authorized()
    evidence = eligible_evidence_snapshot()
    if kind == "resolution":
        values = proof.model_dump(mode="python")
        values["registry_sha256"] = "invalid"
        proof = GovernedResolutionProofV1.model_construct(**values)
    elif kind == "evidence":
        evidence = GovernedEvidenceSnapshotV1.model_construct(
            evidence_items=evidence.evidence_items,
            evidence_snapshot_sha256="invalid",
        )
    elif kind == "limit":
        evidence = GovernedEvidenceSnapshotV1.model_construct(
            evidence_items=(evidence.evidence_items[0],) * 10_001,
            evidence_snapshot_sha256=evidence.evidence_snapshot_sha256,
        )
    elif kind == "binding":
        proof = proof.model_copy(update={"registry_sha256": "0" * 64})
    elif kind == "rule":
        monkeypatch.setattr(core, "evaluate_rule", lambda *args, **kwargs: object())
    elif kind == "aggregate":
        real = core.aggregate_results

        def hostile(*args, **kwargs):
            result = real(*args, **kwargs)
            return result.model_copy(update={"total_rules": result.total_rules - 1})

        monkeypatch.setattr(core, "aggregate_results", hostile)
    else:
        monkeypatch.setattr(
            core,
            "governed_evaluation_snapshot_record_sha256",
            lambda **values: "invalid",
        )
    outcome = evaluate_governed_resolved_pack(proof, evidence)
    assert outcome.status is GovernedEvaluationStatus.BLOCKED
    assert outcome.blocking_findings[0].reason_code is expected


def test_rule_engine_execution_failure_has_real_public_path(monkeypatch) -> None:
    def fail(*args, **kwargs):
        raise RuntimeError("ordinary fault")

    monkeypatch.setattr(core, "evaluate_rule", fail)
    outcome = _core()
    assert outcome.blocking_findings[0].reason_code is (
        GovernedEvaluationBlockingReasonCode.RULE_ENGINE_EXECUTION_FAILED
    )


@pytest.mark.parametrize("error", [KeyboardInterrupt, SystemExit, MemoryError])
@pytest.mark.parametrize("target", ["evaluate_rule", "aggregate_results"])
def test_control_exceptions_propagate_without_retry(monkeypatch, error, target) -> None:
    calls = 0

    def fail(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise error

    monkeypatch.setattr(core, target, fail)
    with pytest.raises(error):
        _core()
    assert calls == 1
