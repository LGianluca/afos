from __future__ import annotations

from pre_eligibility_evaluation_builders import evaluation_inputs

from afos_api.rule_packs import evaluate_pre_eligibility_case
from afos_api.rule_packs.pre_eligibility_evaluation_hashes import (
    pre_eligibility_evaluation_record_sha256,
    pre_eligibility_evaluation_sha256,
)
from afos_api.rule_packs.pre_eligibility_evaluation_models import PreEligibilityEvaluation


def _evaluation():
    outcome = evaluate_pre_eligibility_case(*evaluation_inputs())
    assert outcome.evaluation is not None
    return outcome.evaluation


def _values(evaluation):
    return {
        name: getattr(evaluation, name)
        for name in PreEligibilityEvaluation.model_fields
        if name not in {"runtime_evaluation_report", "pre_eligibility_evaluation_sha256"}
    }


def test_hash_golden_and_replay():
    evaluation = _evaluation()
    assert evaluation.pre_eligibility_evaluation_sha256 == (
        "8d05356b873c7af851c03ffaeed55a1e112673e2bf288d760c5ec10ac3ec5d72"
    )
    assert pre_eligibility_evaluation_sha256(evaluation) == (
        evaluation.pre_eligibility_evaluation_sha256
    )


def test_hash_is_deterministic_and_explicit_projection_ignores_runtime_payload_copy():
    evaluation = _evaluation()
    values = _values(evaluation)
    assert pre_eligibility_evaluation_record_sha256(**values) == (
        pre_eligibility_evaluation_record_sha256(**values)
    )


def test_semantic_fields_propagate_to_hash():
    evaluation = _evaluation()
    base = _values(evaluation)
    changes = {
        "case_id": "other-case",
        "measure_id": "IT.PIE.OTHER",
        "measure_version": "other-version",
        "case_snapshot_sha256": "0" * 64,
        "draft_pack_semantic_sha256": "1" * 64,
        "release_sha256": "2" * 64,
        "executable_rule_pack_sha256": "3" * 64,
        "runtime_evaluation_report_sha256": "4" * 64,
        "evaluated_rule_ids": ("OTHER.RULE",),
        "missing_fact_paths": ("other.fact",),
    }
    for field, value in changes.items():
        assert (
            pre_eligibility_evaluation_record_sha256(**{**base, field: value})
            != evaluation.pre_eligibility_evaluation_sha256
        )
