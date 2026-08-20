from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest
from governed_evaluation_builders import build_evidence_snapshot, eligible_evidence_snapshot
from pydantic import ValidationError

from app.models.governed_evaluation import (
    EvidenceCompletenessReasonCode,
    EvidenceCompletenessState,
    EvidenceCompletenessV1,
    EvidenceFactAssertionV1,
    EvidenceProvenanceV1,
    EvidenceSourceV1,
    EvidenceVerificationV1,
    GovernedEvidenceItemV1,
    GovernedEvidenceSnapshotV1,
    RuleEvidenceCompletenessV1,
    VerificationStatus,
)
from app.models.rules import BooleanValue, ExtractionMethod, SourceType

NOW = datetime(2026, 8, 20, tzinfo=UTC)


def _item(**changes) -> GovernedEvidenceItemV1:
    values = {
        "evidence_id": "EV.MODEL.001",
        "fact_assertion": EvidenceFactAssertionV1(
            fact_path="applicant.is_qualified",
            value=BooleanValue(type="boolean", value=True),
            effective_from=NOW,
            effective_to=None,
        ),
        "source": EvidenceSourceV1(
            source_id="DOC.MODEL",
            source_type=SourceType.DOCUMENT,
            document_id="DOC.MODEL",
            document_version="1",
            page=1,
            locator=None,
        ),
        "provenance": EvidenceProvenanceV1(
            extraction_method=ExtractionMethod.HUMAN_VERIFIED,
            observed_at=NOW,
            observation_version="v1",
        ),
        "verification": EvidenceVerificationV1(
            verification_status=VerificationStatus.VERIFIED,
            verified_at=NOW,
            valid_from=NOW,
            valid_until=None,
        ),
    }
    values.update(changes)
    return GovernedEvidenceItemV1(**values)


def test_models_are_strict_frozen_and_extra_forbid() -> None:
    item = _item()
    with pytest.raises(ValidationError):
        EvidenceFactAssertionV1(
            fact_path="applicant.is_qualified",
            value=None,
            effective_from=NOW,
            effective_to=None,
            unexpected=True,
        )
    with pytest.raises(ValidationError):
        item.evidence_id = "EV.CHANGED"
    with pytest.raises(ValidationError):
        EvidenceSourceV1(
            source_id=1,
            source_type=SourceType.HUMAN_DECLARATION,
            document_id=None,
            document_version=None,
            page=None,
            locator=None,
        )


@pytest.mark.parametrize(
    "value",
    [
        datetime(2026, 8, 20),
        datetime(2026, 8, 20, tzinfo=UTC).replace(microsecond=1),
        datetime(2026, 8, 20, tzinfo=timezone(timedelta(hours=1))),
    ],
)
def test_datetime_contract_rejects_naive_fractional_and_non_utc(value) -> None:
    with pytest.raises(ValidationError):
        EvidenceProvenanceV1(
            extraction_method=ExtractionMethod.HUMAN_VERIFIED,
            observed_at=value,
            observation_version="v1",
        )


@pytest.mark.parametrize(
    ("model", "values"),
    [
        (
            EvidenceFactAssertionV1,
            {
                "fact_path": "applicant.is_qualified",
                "value": None,
                "effective_from": NOW,
                "effective_to": NOW,
            },
        ),
        (
            EvidenceVerificationV1,
            {
                "verification_status": VerificationStatus.VERIFIED,
                "verified_at": NOW,
                "valid_from": NOW,
                "valid_until": NOW,
            },
        ),
    ],
)
def test_half_open_intervals_must_be_non_empty(model, values) -> None:
    with pytest.raises(ValidationError):
        model(**values)


@pytest.mark.parametrize("status", [VerificationStatus.PENDING, VerificationStatus.REJECTED])
def test_non_verified_status_cannot_claim_verified_at(status) -> None:
    with pytest.raises(ValidationError):
        EvidenceVerificationV1(
            verification_status=status,
            verified_at=NOW,
            valid_from=None,
            valid_until=None,
        )


def test_verified_status_requires_verified_at() -> None:
    with pytest.raises(ValidationError):
        EvidenceVerificationV1(
            verification_status=VerificationStatus.VERIFIED,
            verified_at=None,
            valid_from=None,
            valid_until=None,
        )


def test_verified_at_cannot_precede_observed_at() -> None:
    with pytest.raises(ValidationError):
        _item(
            provenance=EvidenceProvenanceV1(
                extraction_method=ExtractionMethod.HUMAN_VERIFIED,
                observed_at=NOW,
                observation_version="v1",
            ),
            verification=EvidenceVerificationV1(
                verification_status=VerificationStatus.VERIFIED,
                verified_at=NOW - timedelta(seconds=1),
                valid_from=None,
                valid_until=None,
            ),
        )


@pytest.mark.parametrize("status", [VerificationStatus.PENDING, VerificationStatus.REJECTED])
def test_non_verified_status_may_keep_validity_but_never_verified_at(status) -> None:
    verification = EvidenceVerificationV1(
        verification_status=status,
        verified_at=None,
        valid_from=NOW - timedelta(seconds=1),
        valid_until=NOW + timedelta(seconds=1),
    )
    assert verification.valid_from is not None
    assert verification.valid_until is not None


def test_source_and_provenance_pair_reuses_evidence_ref_invariants() -> None:
    with pytest.raises(ValidationError):
        _item(
            source=EvidenceSourceV1(
                source_id="HUMAN.MODEL",
                source_type=SourceType.HUMAN_DECLARATION,
                document_id=None,
                document_version=None,
                page=None,
                locator=None,
            ),
            provenance=EvidenceProvenanceV1(
                extraction_method=ExtractionMethod.DOCUMENT_EXTRACTED,
                observed_at=NOW,
                observation_version="v1",
            ),
        )


def test_snapshot_normalizes_input_order_and_rejects_global_id_collision() -> None:
    first = _item()
    second = _item(
        evidence_id="EV.MODEL.002",
        fact_assertion=EvidenceFactAssertionV1(
            fact_path="applicant.alpha",
            value=BooleanValue(type="boolean", value=True),
            effective_from=NOW,
            effective_to=None,
        ),
    )
    snapshot = build_evidence_snapshot((first, second))
    reordered = build_evidence_snapshot((second, first))
    assert reordered == snapshot
    assert snapshot.evidence_items[0].evidence_id == "EV.MODEL.002"
    with pytest.raises(ValidationError):
        build_evidence_snapshot((first, first))


def test_completeness_state_machine() -> None:
    complete = RuleEvidenceCompletenessV1(
        rule_id="RULE.001",
        rule_version="1.0.0",
        state=EvidenceCompletenessState.COMPLETE,
        reason_codes=(),
        evidence_ids=("EV.001",),
    )
    not_required = RuleEvidenceCompletenessV1(
        rule_id="RULE.002",
        rule_version="1.0.0",
        state=EvidenceCompletenessState.NOT_REQUIRED,
        reason_codes=(EvidenceCompletenessReasonCode.RULE_NOT_APPLICABLE,),
        evidence_ids=(),
    )
    assessment = EvidenceCompletenessV1(
        overall_state=EvidenceCompletenessState.COMPLETE,
        rule_assessments=(complete, not_required),
    )
    assert assessment.overall_state is EvidenceCompletenessState.COMPLETE
    with pytest.raises(ValidationError):
        EvidenceCompletenessV1(
            overall_state=EvidenceCompletenessState.NOT_REQUIRED,
            rule_assessments=(complete, not_required),
        )


def test_no_economic_optimization_or_identity_scope_fields_exist() -> None:
    eligible_evidence_snapshot()
    fields = set(GovernedEvidenceSnapshotV1.model_fields)
    forbidden = {
        "organization_id",
        "project_id",
        "applicant_id",
        "tenant_id",
        "user_id",
        "score",
        "ranking",
        "probability",
        "economic_attractiveness",
        "optimization",
    }
    assert fields.isdisjoint(forbidden)
