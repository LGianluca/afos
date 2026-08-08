from __future__ import annotations

from pathlib import Path

from rule_pack_builders import (
    completed_test_report,
    prepared_candidate,
    valid_publication_policy,
)

from afos_api.rule_packs import evaluate_publication_policy
from afos_api.rule_packs.publication_policy_hashes import (
    publication_policy_evaluation_projection,
    publication_policy_evaluation_sha256,
    publication_policy_projection,
    publication_policy_record_sha256,
    publication_policy_sha256,
)


def completed_evaluation(tmp_path: Path, *, evaluated_by: str = "reviewer-id"):
    candidate = prepared_candidate(tmp_path / evaluated_by)
    report = completed_test_report(candidate)
    outcome = evaluate_publication_policy(
        candidate,
        report,
        valid_publication_policy(),
        evaluation_id="evaluation-hash",
        evaluated_at="2026-07-31T12:00:00Z",
        evaluated_by=evaluated_by,
    )
    assert outcome.evaluation is not None
    return outcome.evaluation


def test_policy_hash_is_lowercase_golden_and_excludes_digest() -> None:
    policy = valid_publication_policy()
    assert policy.policy_sha256 == (
        "5951578a4dbf95ba6e56420fa30fa9284a8c36c8da57bd1982e620903613f043"
    )
    assert policy.policy_sha256 == policy.policy_sha256.lower()
    assert publication_policy_sha256(policy) == policy.policy_sha256
    assert "policy_sha256" not in publication_policy_projection(policy)


def test_policy_hash_projection_is_explicit_and_mapping_order_independent() -> None:
    policy = valid_publication_policy()
    values = policy.model_dump(mode="python", exclude={"policy_sha256"})
    assert publication_policy_record_sha256(**values) == publication_policy_record_sha256(
        **dict(reversed(tuple(values.items())))
    )


def test_evaluation_hash_is_lowercase_golden_and_excludes_digest(tmp_path: Path) -> None:
    evaluation = completed_evaluation(tmp_path)
    assert evaluation.policy_evaluation_sha256 == (
        "a092ee5e8fbe82b24933d3c0a62ee9ac35339b36e7fe0981d064b62a2d90e9db"
    )
    assert evaluation.policy_evaluation_sha256 == evaluation.policy_evaluation_sha256.lower()
    assert publication_policy_evaluation_sha256(evaluation) == (
        evaluation.policy_evaluation_sha256
    )
    assert "policy_evaluation_sha256" not in publication_policy_evaluation_projection(
        evaluation
    )


def test_same_inputs_and_metadata_produce_same_evaluation_hash(tmp_path: Path) -> None:
    candidate = prepared_candidate(tmp_path / "pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    metadata = {
        "evaluation_id": "evaluation-repeatable",
        "evaluated_at": "2026-07-31T12:00:00Z",
        "evaluated_by": "reviewer-id",
    }
    first = evaluate_publication_policy(candidate, report, policy, **metadata).evaluation
    second = evaluate_publication_policy(candidate, report, policy, **metadata).evaluation
    assert first is not None and second is not None
    assert first == second
    assert first.policy_evaluation_sha256 == second.policy_evaluation_sha256


def test_metadata_and_semantic_policy_changes_change_evaluation_hash(tmp_path: Path) -> None:
    first = completed_evaluation(tmp_path, evaluated_by="reviewer-one")
    second = completed_evaluation(tmp_path, evaluated_by="reviewer-two")
    assert first.policy_evaluation_sha256 != second.policy_evaluation_sha256

    candidate = prepared_candidate(tmp_path / "policy-change")
    report = completed_test_report(candidate)
    changed = evaluate_publication_policy(
        candidate,
        report,
        valid_publication_policy(minimum_direct_cases_per_rule=1),
        evaluation_id="evaluation-hash",
        evaluated_at="2026-07-31T12:00:00Z",
        evaluated_by="reviewer-id",
    ).evaluation
    assert changed is not None
    assert first.policy_evaluation_sha256 != changed.policy_evaluation_sha256
