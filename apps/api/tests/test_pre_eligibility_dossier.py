from __future__ import annotations

import json
from pathlib import Path

import pytest
from pre_eligibility_dossier_builders import dossier_inputs
from pre_eligibility_evaluation_builders import rebound_snapshot
from rule_pack_builders import executable_rule_pack, valid_evidence

import afos_api.rule_packs.pre_eligibility_dossier as boundary
from afos_api.rule_packs.case_intake_models import (
    CaseFactRole,
    CaseFactValueType,
    ExpectedCaseFact,
)
from afos_api.rule_packs.pre_eligibility_dossier_models import (
    DossierActionType,
    PreEligibilityDossierReasonCode,
    PreEligibilityDossierStatus,
    RequirementClassification,
)
from afos_api.rule_packs.pre_eligibility_evaluation_models import (
    PreEligibilityEvaluationOutcome,
)
from afos_api.rule_packs.runtime_evaluation_hashes import fact_set_sha256
from afos_api.rules.models import AggregateState, FactSet


@pytest.mark.parametrize(
    ("value", "state", "classification", "action"),
    [
        ("IT-21", AggregateState.ELIGIBLE, RequirementClassification.SATISFIED, None),
        (
            "IT-99",
            AggregateState.NOT_ELIGIBLE,
            RequirementClassification.NOT_SATISFIED,
            DossierActionType.VERIFY_UNSATISFIED_REQUIREMENT,
        ),
        (
            None,
            AggregateState.NOT_DETERMINABLE,
            RequirementClassification.INFORMATION_REQUIRED,
            DossierActionType.ACQUIRE_MISSING_INFORMATION,
        ),
    ],
)
def test_completed_states_are_projected_without_reinterpretation(
    value, state, classification, action
):
    snapshot, pack, evaluation = dossier_inputs(value=value)
    outcome = boundary.build_pre_eligibility_dossier(snapshot, pack, evaluation)
    assert outcome.status is PreEligibilityDossierStatus.COMPLETED
    assert outcome.dossier is not None
    assert outcome.dossier.eligibility_state is state
    assert outcome.dossier.requirements[0].operational_classification is classification
    assert tuple(item.action_type for item in outcome.dossier.actions) == (
        () if action is None else (action,)
    )


@pytest.mark.parametrize("rule_count", [2, 100])
def test_multiple_rules_and_maximum_rule_limit(rule_count):
    snapshot, pack, evaluation = dossier_inputs(rule_count=rule_count)
    outcome = boundary.build_pre_eligibility_dossier(snapshot, pack, evaluation)
    assert outcome.dossier is not None
    assert outcome.dossier.total_rules == rule_count
    assert outcome.dossier.requirements == tuple(
        sorted(outcome.dossier.requirements, key=lambda item: (item.rule_id, item.rule_version))
    )


def test_conflicting_evidence_is_projected_with_review_action():
    snapshot, pack, _ = dossier_inputs()
    facts = FactSet.model_validate_json(
        json.dumps(
            {
                "facts": [
                    {
                        "path": "operating_unit.region_code",
                        "observations": [
                            {
                                "value": {"type": "string", "value": value},
                                "evidence": valid_evidence(evidence_id),
                                "observed_at": "2026-07-30T10:00:00Z",
                                "effective_date": None,
                                "observation_version": "runtime-v1",
                            }
                            for value, evidence_id in (
                                ("IT-21", "ev-runtime-001"),
                                ("IT-99", "ev-runtime-002"),
                            )
                        ],
                    }
                ]
            }
        )
    )
    snapshot = rebound_snapshot(
        snapshot,
        facts=facts,
        fact_set_sha256=fact_set_sha256(facts),
    )
    evaluation = boundary.evaluate_pre_eligibility_case(snapshot, pack)
    outcome = boundary.build_pre_eligibility_dossier(snapshot, pack, evaluation)
    assert outcome.dossier is not None
    finding = outcome.dossier.requirements[0]
    assert finding.operational_classification is (
        RequirementClassification.CONFLICT_REQUIRES_REVIEW
    )
    assert len(finding.conflicting_evidence_ids) == 2
    assert outcome.dossier.actions[0].action_type is (
        DossierActionType.RESOLVE_CONFLICTING_EVIDENCE
    )


def test_completed_dossier_propagates_complete_case_provenance():
    snapshot, pack, evaluation = dossier_inputs()
    outcome = boundary.build_pre_eligibility_dossier(snapshot, pack, evaluation)
    assert outcome.dossier is not None
    dossier = outcome.dossier
    assert (
        dossier.applicant_id,
        dossier.project_id,
        dossier.measure_id,
        dossier.measure_version,
        dossier.release_id,
        dossier.case_snapshot_sha256,
        dossier.document_catalog_sha256,
    ) == (
        snapshot.applicant_id,
        snapshot.project_id,
        snapshot.measure_id,
        snapshot.measure_version,
        pack.release_id,
        snapshot.case_snapshot_sha256,
        snapshot.document_catalog_sha256,
    )


def test_not_applicable_is_preserved_without_action():
    snapshot, _, _ = dossier_inputs()
    pack = executable_rule_pack(
        applicability={
            "mode": "predicate",
            "fact_path": "operating_unit.region_code",
            "operator": "equals",
            "expected": {"type": "string", "value": "IT-99"},
        }
    )
    entry = pack.entries[0]
    catalog = (
        ExpectedCaseFact(
            rule_id=entry.rule_id,
            rule_version=entry.rule_version,
            fact_path=entry.rule.fact_path,
            value_type=CaseFactValueType.STRING,
            fact_roles=(CaseFactRole.APPLICABILITY, CaseFactRole.REQUIREMENT),
        ),
    )
    snapshot = rebound_snapshot(snapshot, expected_fact_catalog=catalog)
    evaluation = boundary.evaluate_pre_eligibility_case(snapshot, pack)
    outcome = boundary.build_pre_eligibility_dossier(snapshot, pack, evaluation)
    assert outcome.dossier is not None
    assert outcome.dossier.eligibility_state is AggregateState.NOT_DETERMINABLE
    assert outcome.dossier.requirements[0].operational_classification is (
        RequirementClassification.NOT_APPLICABLE
    )
    assert outcome.dossier.actions == ()


def test_not_applicable_keeps_available_but_unused_requirement_evidence():
    snapshot, _, _ = dossier_inputs()
    pack = executable_rule_pack(
        applicability={
            "mode": "predicate",
            "fact_path": "applicant.category",
            "operator": "equals",
            "expected": {"type": "string", "value": "EXPECTED"},
        }
    )
    entry = pack.entries[0]
    catalog = (
        ExpectedCaseFact(
            rule_id=entry.rule_id,
            rule_version=entry.rule_version,
            fact_path="applicant.category",
            value_type=CaseFactValueType.STRING,
            fact_roles=(CaseFactRole.APPLICABILITY,),
        ),
        ExpectedCaseFact(
            rule_id=entry.rule_id,
            rule_version=entry.rule_version,
            fact_path=entry.rule.fact_path,
            value_type=CaseFactValueType.STRING,
            fact_roles=(CaseFactRole.REQUIREMENT,),
        ),
    )
    facts = FactSet.model_validate_json(
        json.dumps(
            {
                "facts": [
                    {
                        "path": path,
                        "observations": [
                            {
                                "value": {"type": "string", "value": value},
                                "evidence": valid_evidence(evidence_id),
                                "observed_at": "2026-07-30T10:00:00Z",
                                "effective_date": None,
                                "observation_version": "runtime-v1",
                            }
                        ],
                    }
                    for path, value, evidence_id in (
                        ("applicant.category", "OTHER", "evidence-applicability"),
                        ("operating_unit.region_code", "IT-21", "evidence-requirement"),
                    )
                ]
            }
        )
    )
    snapshot = rebound_snapshot(
        snapshot,
        facts=facts,
        expected_fact_catalog=catalog,
        present_fact_paths=("applicant.category", "operating_unit.region_code"),
        missing_fact_paths=(),
        fact_set_sha256=fact_set_sha256(facts),
    )
    evaluation = boundary.evaluate_pre_eligibility_case(snapshot, pack)
    outcome = boundary.build_pre_eligibility_dossier(snapshot, pack, evaluation)
    assert outcome.status is PreEligibilityDossierStatus.COMPLETED
    assert outcome.dossier is not None
    dossier = outcome.dossier
    assert dossier.requirements[0].operational_classification is (
        RequirementClassification.NOT_APPLICABLE
    )
    assert dossier.available_evidence_ids == (
        "evidence-applicability",
        "evidence-requirement",
    )
    assert tuple(item.evidence_id for item in dossier.evidence_inventory) == (
        "evidence-applicability",
        "evidence-requirement",
    )
    assert dossier.requirements[0].used_evidence_ids == ("evidence-applicability",)
    assert "evidence-requirement" not in dossier.requirements[0].used_evidence_ids


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("pack_id", "OTHER.PACK"),
        ("pack_version", "9.9.9"),
        ("measure_id", "IT.PIE.OTHER"),
        ("measure_version", "other-version"),
        ("applicant_id", "other-applicant"),
        ("project_id", "other-project"),
        ("prepared_at", "2026-07-31T10:00:01Z"),
    ],
)
def test_hash_coherent_case_binding_divergence_is_blocked(field, value):
    snapshot, pack, evaluation = dossier_inputs()
    changed = rebound_snapshot(snapshot, **{field: value})
    outcome = boundary.build_pre_eligibility_dossier(changed, pack, evaluation)
    assert outcome.dossier is None


def test_incoherent_document_catalog_hash_is_blocked_at_input_boundary():
    snapshot, pack, evaluation = dossier_inputs()
    changed = type(snapshot).model_construct(
        **{**snapshot.__dict__, "document_catalog_sha256": "0" * 64}
    )
    outcome = boundary.build_pre_eligibility_dossier(changed, pack, evaluation)
    assert outcome.dossier is None
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityDossierReasonCode.INPUT_REVALIDATION_FAILED
    )


def test_blocked_evaluation_never_produces_a_partial_dossier():
    snapshot, pack, _ = dossier_inputs()
    blocked = boundary.evaluate_pre_eligibility_case(snapshot, pack.model_construct())
    outcome = boundary.build_pre_eligibility_dossier(snapshot, pack, blocked)
    assert outcome.status is PreEligibilityDossierStatus.BLOCKED
    assert outcome.dossier is None
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityDossierReasonCode.EVALUATION_NOT_COMPLETED
    )


@pytest.mark.parametrize("target", ["snapshot", "pack", "evaluation"])
def test_foreign_subclass_and_model_construct_inputs_are_rejected(target):
    snapshot, pack, evaluation = dossier_inputs()
    if target == "snapshot":

        class SnapshotSubclass(type(snapshot)):
            pass

        supplied = SnapshotSubclass.model_validate_json(snapshot.model_dump_json())
        args = (supplied, pack, evaluation)
    elif target == "pack":
        supplied = type(pack).model_construct(
            **{
                name: getattr(pack, name)
                for name in type(pack).model_fields
                if name != "executable_rule_pack_sha256"
            },
            executable_rule_pack_sha256="0" * 64,
        )
        args = (snapshot, supplied, evaluation)
    else:
        supplied = PreEligibilityEvaluationOutcome.model_construct(
            status=evaluation.status,
            evaluation=evaluation.evaluation,
            blocking_findings=[],
        )
        args = (snapshot, pack, supplied)
    outcome = boundary.build_pre_eligibility_dossier(*args)
    assert outcome.dossier is None
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityDossierReasonCode.INPUT_REVALIDATION_FAILED
    )


def test_hostile_object_and_sensitive_exception_are_sanitized(monkeypatch):
    snapshot, pack, evaluation = dossier_inputs()
    marker = "C:/customer/private-secret.pdf"

    class Hostile:
        @property
        def model_dump_json(self):
            raise RuntimeError(marker)

    outcome = boundary.build_pre_eligibility_dossier(Hostile(), pack, evaluation)  # type: ignore[arg-type]
    assert marker not in outcome.model_dump_json()

    def explode(*_args):
        raise RuntimeError(marker)

    monkeypatch.setattr(boundary, "evaluate_pre_eligibility_case", explode)
    outcome = boundary.build_pre_eligibility_dossier(snapshot, pack, evaluation)
    assert marker not in outcome.model_dump_json()
    assert outcome.dossier is None

    class HostileReplay:
        @property
        def model_dump_json(self):
            raise RuntimeError(marker)

    monkeypatch.setattr(boundary, "evaluate_pre_eligibility_case", lambda *_args: HostileReplay())
    outcome = boundary.build_pre_eligibility_dossier(snapshot, pack, evaluation)
    assert outcome.dossier is None
    assert marker not in outcome.model_dump_json()


def test_public_coordinator_is_called_exactly_once(monkeypatch):
    snapshot, pack, evaluation = dossier_inputs()
    real = boundary.evaluate_pre_eligibility_case
    calls = 0

    def counted(*args):
        nonlocal calls
        calls += 1
        return real(*args)

    monkeypatch.setattr(boundary, "evaluate_pre_eligibility_case", counted)
    outcome = boundary.build_pre_eligibility_dossier(snapshot, pack, evaluation)
    assert outcome.dossier is not None
    assert calls == 1


def test_exact_action_limit_reachable_from_maximum_rule_catalog():
    snapshot, pack, evaluation = dossier_inputs(rule_count=100, value="IT-99")
    outcome = boundary.build_pre_eligibility_dossier(snapshot, pack, evaluation)
    assert outcome.dossier is not None
    assert len(outcome.dossier.actions) == 100


def test_upstream_evidence_limit_is_revalidated_before_replay(monkeypatch):
    snapshot, pack, _ = dossier_inputs()

    def facts_with_count(count):
        observations = tuple(
            snapshot.facts.facts[0]
            .observations[0]
            .model_copy(
                update={
                    "evidence": snapshot.facts.facts[0]
                    .observations[0]
                    .evidence.model_copy(update={"evidence_id": f"evidence-{index:04}"})
                }
            )
            for index in range(count)
        )
        return FactSet(
            facts=(snapshot.facts.facts[0].model_copy(update={"observations": observations}),)
        )

    exact_facts = facts_with_count(1000)
    exact = rebound_snapshot(
        snapshot,
        facts=exact_facts,
        fact_set_sha256=fact_set_sha256(exact_facts),
    )
    exact_evaluation = boundary.evaluate_pre_eligibility_case(exact, pack)
    exact_outcome = boundary.build_pre_eligibility_dossier(exact, pack, exact_evaluation)
    assert exact_outcome.dossier is not None
    assert len(exact_outcome.dossier.available_evidence_ids) == 1000

    oversized_facts = facts_with_count(1001)
    oversized = type(snapshot).model_construct(**{**snapshot.__dict__, "facts": oversized_facts})
    calls = 0

    def counted(*_args):
        nonlocal calls
        calls += 1
        return exact_evaluation

    monkeypatch.setattr(boundary, "evaluate_pre_eligibility_case", counted)
    outcome = boundary.build_pre_eligibility_dossier(oversized, pack, exact_evaluation)
    assert outcome.dossier is None
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityDossierReasonCode.INPUT_REVALIDATION_FAILED
    )
    assert calls == 0


def test_exact_type_constructed_snapshot_cannot_expose_hostile_facts_before_json_round_trip(
    monkeypatch,
):
    snapshot, pack, evaluation = dossier_inputs()
    marker = "C:/customer/private-hostile-facts.pdf"
    state = {"serializing": False, "early_access": False, "calls": 0}

    class HostileFacts:
        @property
        def facts(self):
            if not state["serializing"]:
                state["early_access"] = True
            raise RuntimeError(marker)

        def __iter__(self):
            if not state["serializing"]:
                state["early_access"] = True
            raise RuntimeError(marker)

    constructed = type(snapshot).model_construct(**{**snapshot.__dict__, "facts": HostileFacts()})
    real_dump = type(snapshot).model_dump_json

    def tracked_dump(self, *args, **kwargs):
        state["serializing"] = True
        return real_dump(self, *args, **kwargs)

    def counted(*_args):
        state["calls"] += 1
        return evaluation

    monkeypatch.setattr(type(snapshot), "model_dump_json", tracked_dump)
    monkeypatch.setattr(boundary, "evaluate_pre_eligibility_case", counted)
    outcome = boundary.build_pre_eligibility_dossier(constructed, pack, evaluation)
    assert outcome.dossier is None
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityDossierReasonCode.INPUT_REVALIDATION_FAILED
    )
    assert state["early_access"] is False
    assert state["calls"] == 0
    assert marker not in outcome.model_dump_json()


def test_inputs_are_immutable_and_module_has_no_direct_rule_engine_dependency():
    snapshot, pack, evaluation = dossier_inputs()
    before = tuple(item.model_dump_json() for item in (snapshot, pack, evaluation))
    outcome = boundary.build_pre_eligibility_dossier(snapshot, pack, evaluation)
    assert outcome.dossier is not None
    assert tuple(item.model_dump_json() for item in (snapshot, pack, evaluation)) == before
    source = Path(boundary.__file__).read_text(encoding="utf-8")
    assert "afos_api.rules.engine" not in source
    assert "evaluate_rule" not in source
    assert "aggregate_results" not in source


def test_divergent_replay_is_blocked(monkeypatch):
    snapshot, pack, evaluation = dossier_inputs()
    _, _, other = dossier_inputs(value=None)
    monkeypatch.setattr(boundary, "evaluate_pre_eligibility_case", lambda *_args: other)
    outcome = boundary.build_pre_eligibility_dossier(snapshot, pack, evaluation)
    assert outcome.dossier is None
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityDossierReasonCode.EVALUATION_REPLAY_MISMATCH
    )
