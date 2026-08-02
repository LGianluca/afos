from __future__ import annotations

import json
from datetime import date

import pytest
from pydantic import ValidationError

from afos_api.rule_packs.case_intake_models import (
    CASE_PREPARATION_MESSAGES,
    MAX_CASE_PARSE_DOCUMENTS,
    MAX_CASE_PARSE_FACTS,
    MAX_CASE_PARSE_OBSERVATIONS_PER_FACT,
    CasePreparationFinding,
    CasePreparationReasonCode,
    CasePreparationStatus,
    PreEligibilityCaseIntakeV0,
    PreEligibilityCasePreparationOutcome,
)
from tests.case_intake_builders import intake_payload


def test_intake_is_strict_frozen_and_extra_forbid() -> None:
    payload = intake_payload()
    payload["extra"] = "forbidden"
    with pytest.raises(ValidationError):
        PreEligibilityCaseIntakeV0.model_validate_json(json.dumps(payload))
    payload.pop("extra")
    payload["as_of"] = 20261022
    with pytest.raises(ValidationError):
        PreEligibilityCaseIntakeV0.model_validate(payload)

    model = PreEligibilityCaseIntakeV0.model_validate_json(json.dumps(intake_payload()))
    with pytest.raises(ValidationError):
        model.as_of = date(2026, 10, 23)  # type: ignore[misc]


@pytest.mark.parametrize("field", ["measure_id", "measure_version"])
def test_intake_cannot_supply_or_override_measure_binding(field: str) -> None:
    payload = intake_payload()
    payload[field] = "caller-controlled"
    with pytest.raises(ValidationError):
        PreEligibilityCaseIntakeV0.model_validate_json(json.dumps(payload))


def test_intake_json_schema_exposes_collection_max_items() -> None:
    schema = PreEligibilityCaseIntakeV0.model_json_schema()
    assert schema["properties"]["documents"]["maxItems"] == MAX_CASE_PARSE_DOCUMENTS
    assert schema["properties"]["facts"]["maxItems"] == MAX_CASE_PARSE_FACTS
    fact_schema = schema["$defs"]["CaseFactInput"]
    assert (
        fact_schema["properties"]["observations"]["maxItems"]
        == MAX_CASE_PARSE_OBSERVATIONS_PER_FACT
    )


@pytest.mark.parametrize("collection", ["documents", "facts", "observations"])
def test_absolute_parse_limits_reject_limit_plus_one(collection: str) -> None:
    payload = intake_payload()
    if collection == "documents":
        template = {
            "document_version": "v1",
            "document_type": "TECHNICAL_OFFER",
            "media_type": "application/pdf",
            "content_sha256": "a" * 64,
            "received_at": "2026-08-01T08:00:00Z",
            "source_label": "customer-upload",
        }
        payload["documents"] = [
            {**template, "document_id": f"document-{index:03}"}
            for index in range(MAX_CASE_PARSE_DOCUMENTS + 1)
        ]
    elif collection == "facts":
        payload["facts"] = [
            {
                "path": "applicant.contribution_requirement_is_satisfied",
                "observations": [],
            }
            for _ in range(MAX_CASE_PARSE_FACTS + 1)
        ]
    else:
        observation = {
            "value": {"type": "boolean", "value": True},
            "evidence": {
                "evidence_id": "evidence-001",
                "source_id": "human-source",
                "source_type": "HUMAN_DECLARATION",
                "document_id": None,
                "document_version": None,
                "page": None,
                "locator": "declaration-field",
                "extraction_method": "HUMAN_DECLARED",
            },
            "observed_at": "2026-08-01T09:00:00Z",
            "effective_date": None,
            "observation_version": "v1",
        }
        payload["facts"] = [
            {
                "path": "applicant.contribution_requirement_is_satisfied",
                "observations": [
                    observation for _ in range(MAX_CASE_PARSE_OBSERVATIONS_PER_FACT + 1)
                ],
            }
        ]
    with pytest.raises(ValidationError):
        PreEligibilityCaseIntakeV0.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize(
    "prepared_at",
    [
        "2026-08-01T10:00:00+00:00",
        "2026-08-01T10:00:00.000Z",
        "2026-08-01T12:00:00+02:00",
        "2026-08-01 10:00:00Z",
    ],
)
def test_prepared_at_requires_exact_canonical_utc(prepared_at: str) -> None:
    payload = intake_payload()
    payload["prepared_at"] = prepared_at
    with pytest.raises(ValidationError):
        PreEligibilityCaseIntakeV0.model_validate_json(json.dumps(payload))


def test_float_naive_datetime_and_incompatible_evidence_are_rejected() -> None:
    payload = intake_payload()
    payload["facts"] = [
        {
            "path": "applicant.contribution_requirement_is_satisfied",
            "observations": [
                {
                    "value": {"type": "decimal", "value": 1.5},
                    "evidence": {
                        "evidence_id": "evidence-001",
                        "source_id": "human-source",
                        "source_type": "HUMAN_DECLARATION",
                        "document_id": "fake-document",
                        "document_version": "v1",
                        "page": 1,
                        "locator": None,
                        "extraction_method": "DOCUMENT_EXTRACTED",
                    },
                    "observed_at": "2026-08-01T09:00:00",
                    "effective_date": None,
                    "observation_version": "v1",
                }
            ],
        }
    ]
    with pytest.raises(ValidationError):
        PreEligibilityCaseIntakeV0.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize(
    ("value_type", "value"),
    [
        ("string", "MICRO"),
        ("boolean", True),
        ("integer", 3),
        ("decimal", "12.50"),
        ("date", "2026-10-22"),
    ],
)
def test_intake_dto_supports_all_afos_scalar_types(value_type: str, value: object) -> None:
    payload = intake_payload()
    payload["facts"] = [
        {
            "path": "applicant.contribution_requirement_is_satisfied",
            "observations": [
                {
                    "value": {"type": value_type, "value": value},
                    "evidence": {
                        "evidence_id": "evidence-001",
                        "source_id": "human-source",
                        "source_type": "HUMAN_DECLARATION",
                        "document_id": None,
                        "document_version": None,
                        "page": None,
                        "locator": "declaration-field",
                        "extraction_method": "HUMAN_DECLARED",
                    },
                    "observed_at": "2026-08-01T09:00:00Z",
                    "effective_date": None,
                    "observation_version": "v1",
                }
            ],
        }
    ]
    model = PreEligibilityCaseIntakeV0.model_validate_json(json.dumps(payload))
    assert model.facts[0].observations[0].value.type == value_type


def test_outcome_state_machine_cannot_be_contradictory() -> None:
    finding = CasePreparationFinding(
        reason_code=CasePreparationReasonCode.INPUT_REVALIDATION_FAILED,
        message=CASE_PREPARATION_MESSAGES[CasePreparationReasonCode.INPUT_REVALIDATION_FAILED],
    )
    with pytest.raises(ValidationError):
        PreEligibilityCasePreparationOutcome(
            status=CasePreparationStatus.READY,
            snapshot=None,
            blocking_findings=(finding,),
        )
    with pytest.raises(ValidationError):
        PreEligibilityCasePreparationOutcome(
            status=CasePreparationStatus.BLOCKED,
            snapshot=None,
            blocking_findings=(),
        )


def test_finding_message_is_static_and_bounded() -> None:
    with pytest.raises(ValidationError):
        CasePreparationFinding(
            reason_code=CasePreparationReasonCode.UNKNOWN_FACT_PATH,
            message="secret path: C:/customer/document.pdf value=true",
        )
