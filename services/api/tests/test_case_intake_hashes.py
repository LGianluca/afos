from __future__ import annotations

import json
from datetime import date

import pytest
from pydantic import ValidationError

from afos_api.rule_packs.case_intake import prepare_pre_eligibility_case
from afos_api.rule_packs.case_intake_hashes import (
    case_snapshot_sha256,
    document_catalog_sha256,
)
from afos_api.rule_packs.case_intake_models import (
    CaseDocument,
    PreEligibilityCaseSnapshot,
)
from afos_api.rules.models import EvaluationContext
from tests.case_intake_builders import document, intake, real_draft


def test_document_hash_is_order_independent_and_semantic() -> None:
    one = CaseDocument.model_validate_json(json.dumps(document("document-001")))
    two = CaseDocument.model_validate_json(json.dumps(document("document-002")))
    assert document_catalog_sha256((one, two)) == document_catalog_sha256((two, one))
    changed = CaseDocument.model_validate_json(
        json.dumps({**document("document-002"), "content_sha256": "b" * 64})
    )
    assert document_catalog_sha256((one, two)) != document_catalog_sha256((one, changed))


def test_empty_case_golden_hash_and_round_trip() -> None:
    draft = real_draft()
    outcome = prepare_pre_eligibility_case(draft, intake(draft))
    assert outcome.snapshot is not None
    assert (
        outcome.snapshot.case_snapshot_sha256
        == "ec23ed38d976db7f317b58fca360912ca3e47074844f1c8dd4539c55507e0317"
    )
    assert outcome.snapshot.model_validate_json(outcome.snapshot.model_dump_json()) == (
        outcome.snapshot
    )


def test_case_hash_changes_for_semantic_identity_change() -> None:
    draft = real_draft()
    first = prepare_pre_eligibility_case(draft, intake(draft))
    second = prepare_pre_eligibility_case(draft, intake(draft, applicant_id="applicant-002"))
    assert first.snapshot is not None and second.snapshot is not None
    assert first.snapshot.case_snapshot_sha256 != second.snapshot.case_snapshot_sha256


@pytest.mark.parametrize(
    ("field", "value"),
    [("measure_id", "IT.PIE.OTHER"), ("measure_version", "other-version")],
)
def test_measure_binding_is_independently_hash_relevant(field: str, value: str) -> None:
    outcome = prepare_pre_eligibility_case(real_draft(), intake())
    assert outcome.snapshot is not None
    changed = _rehashed_snapshot(outcome.snapshot, **{field: value})
    assert changed.case_snapshot_sha256 != outcome.snapshot.case_snapshot_sha256


@pytest.mark.parametrize("missing", ["measure_id", "measure_version"])
def test_legacy_snapshot_without_measure_binding_is_rejected(missing: str) -> None:
    outcome = prepare_pre_eligibility_case(real_draft(), intake())
    assert outcome.snapshot is not None
    payload = outcome.snapshot.model_dump(mode="json")
    payload.pop(missing)
    with pytest.raises(ValueError):
        PreEligibilityCaseSnapshot.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize("value", ["", " ", "x" * 101, 1])
def test_snapshot_measure_version_is_strict_non_blank_and_bounded(value: object) -> None:
    outcome = prepare_pre_eligibility_case(real_draft(), intake())
    assert outcome.snapshot is not None
    payload = outcome.snapshot.model_dump(mode="json")
    payload["measure_version"] = value
    with pytest.raises(ValueError):
        PreEligibilityCaseSnapshot.model_validate_json(json.dumps(payload))


def _rehashed_snapshot(
    snapshot: PreEligibilityCaseSnapshot,
    **changes: object,
) -> PreEligibilityCaseSnapshot:
    values = {
        name: getattr(snapshot, name)
        for name in PreEligibilityCaseSnapshot.model_fields
        if name != "case_snapshot_sha256"
    }
    values.update(changes)
    provisional = PreEligibilityCaseSnapshot.model_construct(
        **values, case_snapshot_sha256="0" * 64
    )
    return PreEligibilityCaseSnapshot.model_construct(
        **values,
        case_snapshot_sha256=case_snapshot_sha256(provisional),
    )


@pytest.mark.parametrize(
    "as_of",
    [date(2026, 10, 21), date(2026, 12, 16)],
)
def test_hash_coherent_snapshot_outside_pack_period_is_rejected(
    as_of: date,
) -> None:
    draft = real_draft()
    outcome = prepare_pre_eligibility_case(draft, intake(draft))
    assert outcome.snapshot is not None
    forged = _rehashed_snapshot(
        outcome.snapshot,
        as_of=as_of,
        evaluation_context=EvaluationContext(evaluation_id=outcome.snapshot.case_id, as_of=as_of),
    )
    with pytest.raises(ValidationError):
        PreEligibilityCaseSnapshot.model_validate_json(forged.model_dump_json())


@pytest.mark.parametrize("as_of", [date(2026, 10, 22), date(2026, 12, 15)])
def test_pack_period_endpoints_are_inclusive(as_of: date) -> None:
    draft = real_draft()
    outcome = prepare_pre_eligibility_case(draft, intake(draft))
    assert outcome.snapshot is not None
    rebound = _rehashed_snapshot(
        outcome.snapshot,
        as_of=as_of,
        evaluation_context=EvaluationContext(evaluation_id=outcome.snapshot.case_id, as_of=as_of),
    )
    assert PreEligibilityCaseSnapshot.model_validate_json(rebound.model_dump_json()) == rebound


def test_snapshot_period_without_effective_to_has_no_upper_bound() -> None:
    draft = real_draft()
    outcome = prepare_pre_eligibility_case(draft, intake(draft))
    assert outcome.snapshot is not None
    as_of = date(2027, 1, 1)
    rebound = _rehashed_snapshot(
        outcome.snapshot,
        pack_effective_to=None,
        as_of=as_of,
        evaluation_context=EvaluationContext(evaluation_id=outcome.snapshot.case_id, as_of=as_of),
    )
    validated = PreEligibilityCaseSnapshot.model_validate_json(rebound.model_dump_json())
    assert validated.pack_effective_to is None
    assert validated.as_of == as_of


def test_hash_coherent_future_document_is_rejected_by_snapshot() -> None:
    draft = real_draft()
    outcome = prepare_pre_eligibility_case(draft, intake(draft))
    assert outcome.snapshot is not None
    future_document = CaseDocument.model_validate_json(
        json.dumps({**document(), "received_at": "2026-08-01T10:00:01Z"})
    )
    documents = (future_document,)
    forged = _rehashed_snapshot(
        outcome.snapshot,
        document_catalog=documents,
        document_catalog_sha256=document_catalog_sha256(documents),
    )
    with pytest.raises(ValidationError):
        PreEligibilityCaseSnapshot.model_validate_json(forged.model_dump_json())
