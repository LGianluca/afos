from __future__ import annotations

import json

import pytest

from afos_api.rule_packs import candidate, publication_policy, release, runner
from afos_api.rule_packs.canonical import pack_projection, semantic_sha256
from afos_api.rule_packs.case_intake import prepare_pre_eligibility_case
from afos_api.rule_packs.case_intake_models import (
    MAX_CASE_DOCUMENTS,
    MAX_CASE_OBSERVATIONS,
    MAX_CASE_PARSE_FACTS,
    CaseFactInput,
    CaseFactRole,
    CasePreparationReasonCode,
    CasePreparationStatus,
    PreEligibilityCaseIntakeV0,
)
from afos_api.rule_packs.models import DraftRulePackValidation
from afos_api.rules import engine
from tests.case_intake_builders import (
    complete_facts,
    document,
    hash_coherent_draft_mutation,
    intake,
    intake_payload,
    observation,
    real_draft,
)


def reason_codes(outcome) -> set[CasePreparationReasonCode]:
    return {item.reason_code for item in outcome.blocking_findings}


def test_complete_intake_with_all_twelve_facts_is_ready() -> None:
    draft = real_draft()
    outcome = prepare_pre_eligibility_case(draft, intake(draft, facts=complete_facts(draft)))
    assert outcome.status is CasePreparationStatus.READY
    assert outcome.snapshot is not None
    assert len(outcome.snapshot.facts.facts) == 12
    assert len(outcome.snapshot.expected_fact_catalog) == 12
    assert all(
        item.fact_roles == (CaseFactRole.REQUIREMENT,)
        for item in outcome.snapshot.expected_fact_catalog
    )
    assert outcome.snapshot.missing_fact_paths == ()


def test_measure_binding_is_derived_only_from_revalidated_manifest() -> None:
    draft = real_draft()
    assert draft.manifest is not None
    outcome = prepare_pre_eligibility_case(draft, intake(draft))
    assert outcome.snapshot is not None
    assert (outcome.snapshot.measure_id, outcome.snapshot.measure_version) == (
        draft.manifest.measure_id,
        draft.manifest.measure_version,
    )
    assert all(
        compiled.measure_id == outcome.snapshot.measure_id
        for compiled in draft.compiled_rules
    )


def test_manifest_measure_version_is_preserved_without_compiled_rule_fallback() -> None:
    draft = real_draft()
    changed = hash_coherent_draft_mutation(
        draft,
        lambda payload: payload["manifest"].__setitem__(  # type: ignore[union-attr]
            "measure_version", "  measure version  "
        ),
    )
    outcome = prepare_pre_eligibility_case(changed, intake(changed))
    assert outcome.snapshot is not None
    assert outcome.snapshot.measure_version == "  measure version  "


def test_compiled_rule_measure_id_mismatch_blocks_without_snapshot() -> None:
    draft = real_draft()

    def mutate(payload: dict[str, object]) -> None:
        compiled = payload["compiled_rules"]
        assert isinstance(compiled, list)
        compiled[0]["measure_id"] = "IT.PIE.OTHER"

    changed = hash_coherent_draft_mutation(draft, mutate)
    outcome = prepare_pre_eligibility_case(changed, intake(changed))
    assert outcome.snapshot is None
    assert CasePreparationReasonCode.RULE_CATALOG_INVALID in reason_codes(outcome)


def test_partial_and_completely_empty_intakes_are_ready() -> None:
    draft = real_draft()
    fact = complete_facts(draft)[0]
    partial = prepare_pre_eligibility_case(draft, intake(draft, facts=[fact]))
    empty = prepare_pre_eligibility_case(draft, intake(draft))
    assert partial.snapshot is not None and len(partial.snapshot.missing_fact_paths) == 11
    assert empty.snapshot is not None and len(empty.snapshot.missing_fact_paths) == 12
    assert empty.snapshot.facts.facts == ()


def test_unknown_fact_path_blocks_without_partial_snapshot() -> None:
    draft = real_draft()
    outcome = prepare_pre_eligibility_case(
        draft,
        intake(
            draft,
            facts=[
                {
                    "path": "applicant.unapproved_fact",
                    "observations": [observation("evidence-secret-001")],
                }
            ],
        ),
    )
    assert outcome.snapshot is None
    assert CasePreparationReasonCode.UNKNOWN_FACT_PATH in reason_codes(outcome)
    assert "applicant.unapproved_fact" not in outcome.model_dump_json()


@pytest.mark.parametrize(
    ("path", "value_type", "value"),
    [
        ("applicant.eu_enterprise_size", "boolean", True),
        ("applicant.contribution_requirement_is_satisfied", "string", "true"),
    ],
)
def test_wrong_string_boolean_type_blocks(path: str, value_type: str, value: object) -> None:
    draft = real_draft()
    outcome = prepare_pre_eligibility_case(
        draft,
        intake(
            draft,
            facts=[
                {
                    "path": path,
                    "observations": [
                        observation("evidence-001", value_type=value_type, value=value)
                    ],
                }
            ],
        ),
    )
    assert outcome.snapshot is None
    assert CasePreparationReasonCode.FACT_VALUE_TYPE_MISMATCH in reason_codes(outcome)


def test_multiple_coherent_and_conflicting_observations_are_preserved() -> None:
    draft = real_draft()
    path = "applicant.contribution_requirement_is_satisfied"
    coherent = prepare_pre_eligibility_case(
        draft,
        intake(
            draft,
            facts=[
                {
                    "path": path,
                    "observations": [
                        observation("evidence-002"),
                        observation("evidence-001"),
                    ],
                }
            ],
        ),
    )
    conflict = prepare_pre_eligibility_case(
        draft,
        intake(
            draft,
            facts=[
                {
                    "path": path,
                    "observations": [
                        observation("evidence-002", value=False),
                        observation("evidence-001", value=True),
                    ],
                }
            ],
        ),
    )
    assert coherent.snapshot is not None and conflict.snapshot is not None
    assert tuple(
        item.evidence.evidence_id for item in coherent.snapshot.facts.facts[0].observations
    ) == ("evidence-001", "evidence-002")
    assert len(conflict.snapshot.facts.facts[0].observations) == 2


def test_snapshot_is_deterministic_across_set_like_input_order() -> None:
    draft = real_draft()
    facts = [
        {
            "path": "applicant.contribution_requirement_is_satisfied",
            "observations": [
                observation("evidence-002"),
                observation("evidence-001"),
            ],
        },
        {
            "path": "applicant.has_antimafia_obstacle",
            "observations": [observation("evidence-003", value=False)],
        },
    ]
    documents = [document("document-002"), document("document-001")]
    first = prepare_pre_eligibility_case(draft, intake(draft, facts=facts, documents=documents))
    reordered_facts = list(reversed(facts))
    reordered_facts[1]["observations"] = list(  # type: ignore[index]
        reversed(reordered_facts[1]["observations"])  # type: ignore[arg-type,index]
    )
    second = prepare_pre_eligibility_case(
        draft,
        intake(
            draft,
            facts=reordered_facts,
            documents=list(reversed(documents)),
        ),
    )
    assert first.snapshot is not None and second.snapshot is not None
    assert first.snapshot == second.snapshot


@pytest.mark.parametrize("cross_fact", [False, True])
def test_duplicate_evidence_id_blocks_within_and_across_facts(
    cross_fact: bool,
) -> None:
    draft = real_draft()
    facts = [
        {
            "path": "applicant.contribution_requirement_is_satisfied",
            "observations": [observation("duplicate-evidence")],
        }
    ]
    if cross_fact:
        facts.append(
            {
                "path": "applicant.has_antimafia_obstacle",
                "observations": [observation("duplicate-evidence")],
            }
        )
    else:
        facts[0]["observations"].append(observation("duplicate-evidence"))  # type: ignore[union-attr]
    outcome = prepare_pre_eligibility_case(draft, intake(draft, facts=facts))
    assert outcome.snapshot is None
    assert CasePreparationReasonCode.DUPLICATE_EVIDENCE_ID in reason_codes(outcome)


@pytest.mark.parametrize(
    ("catalog", "document_id", "version", "expected"),
    [
        ([document()], "document-001", "v1", None),
        ([], "missing-document", "v1", CasePreparationReasonCode.DOCUMENT_REFERENCE_NOT_FOUND),
        ([document()], "document-001", "v2", CasePreparationReasonCode.DOCUMENT_VERSION_MISMATCH),
    ],
)
def test_document_references_resolve_exactly(
    catalog: list[dict[str, object]],
    document_id: str,
    version: str,
    expected: CasePreparationReasonCode | None,
) -> None:
    draft = real_draft()
    outcome = prepare_pre_eligibility_case(
        draft,
        intake(
            draft,
            documents=catalog,
            facts=[
                {
                    "path": "applicant.contribution_requirement_is_satisfied",
                    "observations": [
                        observation(
                            "document-evidence-001",
                            document_id=document_id,
                            document_version=version,
                        )
                    ],
                }
            ],
        ),
    )
    if expected is None:
        assert outcome.snapshot is not None
    else:
        assert outcome.snapshot is None and expected in reason_codes(outcome)


def test_duplicate_documents_block() -> None:
    draft = real_draft()
    outcome = prepare_pre_eligibility_case(draft, intake(draft, documents=[document(), document()]))
    assert CasePreparationReasonCode.DOCUMENT_CATALOG_INVALID in reason_codes(outcome)


@pytest.mark.parametrize(
    ("observed_at", "effective_date"),
    [
        ("2026-08-01T10:00:01Z", "2026-10-22"),
        ("2026-08-01T09:00:00Z", "2026-10-23"),
    ],
)
def test_observation_temporality_blocks(observed_at: str, effective_date: str) -> None:
    draft = real_draft()
    outcome = prepare_pre_eligibility_case(
        draft,
        intake(
            draft,
            facts=[
                {
                    "path": "applicant.contribution_requirement_is_satisfied",
                    "observations": [
                        observation(
                            "evidence-001",
                            observed_at=observed_at,
                            effective_date=effective_date,
                        )
                    ],
                }
            ],
        ),
    )
    assert CasePreparationReasonCode.TEMPORAL_INCONSISTENCY in reason_codes(outcome)


@pytest.mark.parametrize("as_of", ["2026-10-21", "2026-12-16"])
def test_as_of_outside_manifest_period_blocks(as_of: str) -> None:
    draft = real_draft()
    outcome = prepare_pre_eligibility_case(draft, intake(draft, as_of=as_of))
    assert CasePreparationReasonCode.TEMPORAL_INCONSISTENCY in reason_codes(outcome)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"pack_id": "IT.PIE.OTHER"}, CasePreparationReasonCode.PACK_IDENTITY_MISMATCH),
        ({"pack_version": "9.9.9"}, CasePreparationReasonCode.PACK_IDENTITY_MISMATCH),
        ({"pack_semantic_sha256": "f" * 64}, CasePreparationReasonCode.PACK_HASH_MISMATCH),
    ],
)
def test_pack_identity_version_and_hash_mismatch_block(
    change: dict[str, object], expected: CasePreparationReasonCode
) -> None:
    draft = real_draft()
    outcome = prepare_pre_eligibility_case(draft, intake(draft, **change))
    assert expected in reason_codes(outcome)


def test_manipulated_rule_semantic_hash_is_detected() -> None:
    draft = real_draft()
    payload = draft.model_dump(mode="json")
    payload["compiled_rules"][0]["semantic_sha256"] = "0" * 64
    manipulated = DraftRulePackValidation.model_validate_json(json.dumps(payload))
    outcome = prepare_pre_eligibility_case(manipulated, intake(draft))
    assert CasePreparationReasonCode.RULE_CATALOG_INVALID in reason_codes(outcome)


def test_unexpected_draft_warning_blocks() -> None:
    draft = real_draft()
    payload = draft.model_dump(mode="json")
    payload["report"]["issues"].insert(
        2,
        {
            "source_file": "manifest.yaml",
            "field_path": "/unexpected_warning",
            "issue_code": "SOURCE_HASH_PENDING",
            "severity": "WARNING",
            "message": "synthetic warning",
            "rule_id": None,
        },
    )
    payload["report"]["warning_count"] += 1
    manipulated = DraftRulePackValidation.model_validate_json(json.dumps(payload))
    outcome = prepare_pre_eligibility_case(manipulated, intake(draft))
    assert CasePreparationReasonCode.DRAFT_VALIDATION_MISMATCH in reason_codes(outcome)


def test_duplicate_rule_catalog_blocks_even_with_recalculated_pack_hash() -> None:
    draft = real_draft()
    payload = draft.model_dump(mode="json")
    payload["compiled_rules"].append(payload["compiled_rules"][0])
    duplicated = DraftRulePackValidation.model_validate_json(json.dumps(payload))
    recalculated = semantic_sha256(
        pack_projection(duplicated.manifest, duplicated.compiled_rules)  # type: ignore[arg-type]
    )
    payload["report"]["pack_semantic_sha256"] = recalculated
    manipulated = DraftRulePackValidation.model_validate_json(json.dumps(payload))
    case_payload = intake_payload(draft)
    case_payload["pack_semantic_sha256"] = recalculated
    case = PreEligibilityCaseIntakeV0.model_validate_json(json.dumps(case_payload))
    outcome = prepare_pre_eligibility_case(manipulated, case)
    assert CasePreparationReasonCode.RULE_CATALOG_INVALID in reason_codes(outcome)


def test_hash_coherent_interpretation_locator_tampering_blocks() -> None:
    draft = real_draft()

    def mutate(payload: dict[str, object]) -> None:
        payload["manifest"]["interpretations"][0]["source_refs"][0][  # type: ignore[index]
            "locator"
        ] = "Art. 999, altered locator"

    manipulated = hash_coherent_draft_mutation(draft, mutate)
    outcome = prepare_pre_eligibility_case(manipulated, intake(manipulated))
    assert outcome.snapshot is None
    assert CasePreparationReasonCode.RULE_CATALOG_INVALID in reason_codes(outcome)


@pytest.mark.parametrize(
    ("field", "replacement"),
    [
        ("source_file", "warnings/altered.yaml"),
        ("field_path", "/altered"),
        ("message", "altered static warning message"),
    ],
)
def test_expected_warning_binding_includes_all_static_fields(field: str, replacement: str) -> None:
    draft = real_draft()

    def mutate(payload: dict[str, object]) -> None:
        issues = payload["report"]["issues"]  # type: ignore[index]
        issues[0][field] = replacement
        issues.sort(
            key=lambda issue: (
                0 if issue["severity"] == "ERROR" else 1,
                issue["source_file"],
                issue["field_path"],
                issue["issue_code"],
                issue["rule_id"] or "",
                issue["message"],
            )
        )

    manipulated = hash_coherent_draft_mutation(draft, mutate)
    outcome = prepare_pre_eligibility_case(manipulated, intake(manipulated))
    assert outcome.snapshot is None
    assert CasePreparationReasonCode.DRAFT_VALIDATION_MISMATCH in reason_codes(outcome)


def test_predicate_on_same_path_is_deduplicated_with_explicit_roles() -> None:
    draft = real_draft()

    def mutate(payload: dict[str, object]) -> None:
        rule = payload["compiled_rules"][0]["rule"]  # type: ignore[index]
        rule["applicability"] = {
            "mode": "predicate",
            "fact_path": rule["fact_path"],
            "operator": "equals",
            "expected": {"type": "string", "value": "MICRO"},
        }

    manipulated = hash_coherent_draft_mutation(draft, mutate)
    outcome = prepare_pre_eligibility_case(manipulated, intake(manipulated))
    assert outcome.snapshot is not None
    entry = next(
        item
        for item in outcome.snapshot.expected_fact_catalog
        if item.rule_id == "IT.PIE.VDPMI2026.SUBJ.001"
    )
    assert entry.fact_path == "applicant.eu_enterprise_size"
    assert entry.fact_roles == (
        CaseFactRole.APPLICABILITY,
        CaseFactRole.REQUIREMENT,
    )


def test_predicate_on_different_path_is_in_catalog_and_accepted_by_intake() -> None:
    draft = real_draft()
    gate_path = "applicant.synthetic_predicate_gate"

    def mutate(payload: dict[str, object]) -> None:
        rule = payload["compiled_rules"][0]["rule"]  # type: ignore[index]
        rule["applicability"] = {
            "mode": "predicate",
            "fact_path": gate_path,
            "operator": "equals",
            "expected": {"type": "boolean", "value": True},
        }

    manipulated = hash_coherent_draft_mutation(draft, mutate)
    case = intake(
        manipulated,
        facts=[
            {
                "path": "applicant.eu_enterprise_size",
                "observations": [
                    observation("requirement-evidence", value_type="string", value="MICRO")
                ],
            },
            {
                "path": gate_path,
                "observations": [observation("applicability-evidence")],
            },
        ],
    )
    outcome = prepare_pre_eligibility_case(manipulated, case)
    assert outcome.snapshot is not None
    gate = next(
        item for item in outcome.snapshot.expected_fact_catalog if item.fact_path == gate_path
    )
    assert gate.fact_roles == (CaseFactRole.APPLICABILITY,)
    assert set(outcome.snapshot.present_fact_paths) == {
        "applicant.eu_enterprise_size",
        gate_path,
    }


@pytest.mark.parametrize("mode", ["conflicting_type", "not_derivable"])
def test_predicate_type_conflict_or_undetermined_type_blocks(mode: str) -> None:
    draft = real_draft()

    def mutate(payload: dict[str, object]) -> None:
        rule = payload["compiled_rules"][0]["rule"]  # type: ignore[index]
        if mode == "conflicting_type":
            rule["applicability"] = {
                "mode": "predicate",
                "fact_path": rule["fact_path"],
                "operator": "equals",
                "expected": {"type": "boolean", "value": True},
            }
        else:
            rule["applicability"] = {
                "mode": "predicate",
                "fact_path": "applicant.synthetic_predicate_gate",
                "operator": "exists",
                "expected": None,
            }

    manipulated = hash_coherent_draft_mutation(draft, mutate)
    outcome = prepare_pre_eligibility_case(manipulated, intake(manipulated))
    assert outcome.snapshot is None
    assert CasePreparationReasonCode.RULE_CATALOG_INVALID in reason_codes(outcome)


@pytest.mark.parametrize(
    "received_at",
    ["2026-08-01T10:00:00Z", "2026-08-01T12:00:00+02:00"],
)
def test_document_received_at_equal_or_timezone_equivalent_is_allowed(
    received_at: str,
) -> None:
    draft = real_draft()
    case_document = {**document(), "received_at": received_at}
    outcome = prepare_pre_eligibility_case(draft, intake(draft, documents=[case_document]))
    assert outcome.snapshot is not None


def test_document_received_one_second_after_preparation_blocks() -> None:
    draft = real_draft()
    case_document = {
        **document(),
        "received_at": "2026-08-01T10:00:01Z",
    }
    outcome = prepare_pre_eligibility_case(draft, intake(draft, documents=[case_document]))
    assert outcome.snapshot is None
    assert CasePreparationReasonCode.TEMPORAL_INCONSISTENCY in reason_codes(outcome)


def test_observation_and_document_limits_accept_exact_and_block_over() -> None:
    draft = real_draft()
    observations = [observation(f"evidence-{index:04}") for index in range(MAX_CASE_OBSERVATIONS)]
    exact = prepare_pre_eligibility_case(
        draft,
        intake(
            draft,
            documents=[document(f"document-{index:03}") for index in range(MAX_CASE_DOCUMENTS)],
            facts=[
                {
                    "path": "applicant.contribution_requirement_is_satisfied",
                    "observations": observations,
                }
            ],
        ),
    )
    assert exact.snapshot is not None

    over_observations = observations + [observation("evidence-over-limit")]
    over = prepare_pre_eligibility_case(
        draft,
        intake(
            draft,
            facts=[
                {
                    "path": "applicant.contribution_requirement_is_satisfied",
                    "observations": over_observations,
                }
            ],
        ),
    )
    assert CasePreparationReasonCode.INPUT_LIMIT_EXCEEDED in reason_codes(over)
    over_documents = prepare_pre_eligibility_case(
        draft,
        intake(
            draft,
            documents=[document(f"document-{index:03}") for index in range(MAX_CASE_DOCUMENTS + 1)],
        ),
    )
    assert CasePreparationReasonCode.INPUT_LIMIT_EXCEEDED in reason_codes(over_documents)


def test_fact_path_limit_accepts_exact_boundary_and_blocks_over() -> None:
    draft = real_draft()
    repeated = [
        {"path": "applicant.contribution_requirement_is_satisfied", "observations": []}
        for _ in range(100)
    ]
    exact = prepare_pre_eligibility_case(draft, intake(draft, facts=repeated))
    assert CasePreparationReasonCode.INPUT_LIMIT_EXCEEDED not in reason_codes(exact)
    over = prepare_pre_eligibility_case(
        draft,
        intake(
            draft,
            facts=repeated
            + [
                {
                    "path": "applicant.contribution_requirement_is_satisfied",
                    "observations": [],
                }
            ],
        ),
    )
    assert CasePreparationReasonCode.INPUT_LIMIT_EXCEEDED in reason_codes(over)


def test_absolute_parse_limit_fails_closed_during_input_revalidation() -> None:
    draft = real_draft()
    valid = intake(draft)
    fact = CaseFactInput.model_validate_json(
        json.dumps(
            {
                "path": "applicant.contribution_requirement_is_satisfied",
                "observations": [],
            }
        )
    )
    values = {
        name: getattr(valid, name)
        for name in PreEligibilityCaseIntakeV0.model_fields
        if name != "facts"
    }
    oversized = PreEligibilityCaseIntakeV0.model_construct(
        **values, facts=(fact,) * (MAX_CASE_PARSE_FACTS + 1)
    )
    outcome = prepare_pre_eligibility_case(draft, oversized)
    assert outcome.snapshot is None
    assert reason_codes(outcome) == {CasePreparationReasonCode.INPUT_REVALIDATION_FAILED}


def test_foreign_and_serialization_hostile_inputs_fail_closed() -> None:
    draft = real_draft()
    case = intake(draft)
    object.__setattr__(case, "prepared_at", object())
    outcome = prepare_pre_eligibility_case(draft, case)
    assert reason_codes(outcome) == {CasePreparationReasonCode.INPUT_REVALIDATION_FAILED}
    foreign = prepare_pre_eligibility_case(draft, object())  # type: ignore[arg-type]
    assert reason_codes(foreign) == {CasePreparationReasonCode.INPUT_REVALIDATION_FAILED}


def test_boundary_never_calls_engine_or_editorial_workflows(monkeypatch) -> None:
    def forbidden(*args, **kwargs):
        raise AssertionError("excluded workflow was called")

    monkeypatch.setattr(engine, "evaluate_rule", forbidden)
    monkeypatch.setattr(engine, "aggregate_results", forbidden)
    monkeypatch.setattr(candidate, "prepare_candidate", forbidden)
    monkeypatch.setattr(runner, "run_candidate_tests", forbidden)
    monkeypatch.setattr(publication_policy, "evaluate_publication_policy", forbidden)
    monkeypatch.setattr(release, "build_publication_release", forbidden)
    draft = real_draft()
    outcome = prepare_pre_eligibility_case(draft, intake(draft))
    assert outcome.snapshot is not None


def test_findings_do_not_echo_values_paths_or_exception_details() -> None:
    draft = real_draft()
    secret_path = "applicant.secret_customer_value"
    secret_evidence = "customer-tax-id-SECRET"
    outcome = prepare_pre_eligibility_case(
        draft,
        intake(
            draft,
            facts=[
                {
                    "path": secret_path,
                    "observations": [observation(secret_evidence)],
                }
            ],
        ),
    )
    serialized = outcome.model_dump_json()
    assert secret_path not in serialized
    assert secret_evidence not in serialized
    assert "Traceback" not in serialized
