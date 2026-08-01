from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from rule_pack_builders import (
    completed_test_report,
    prepared_candidate,
    valid_publication_policy,
)

from afos_api.rule_packs import evaluate_publication_policy
from afos_api.rule_packs.publication_policy_hashes import (
    publication_policy_evaluation_record_sha256,
    publication_policy_record_sha256,
)
from afos_api.rule_packs.publication_policy_models import (
    BLOCKING_MESSAGES,
    PublicationPolicyBlockingFinding,
    PublicationPolicyBlockingReasonCode,
    PublicationPolicyDecision,
    PublicationPolicyEvaluation,
    PublicationPolicyOutcome,
    PublicationPolicyOutcomeStatus,
    PublicationPolicyV0,
    PublicationPolicyViolationCode,
)
from afos_api.rules import AggregateState, ReasonCode, RuleState


def evaluation_for(tmp_path: Path):
    candidate = prepared_candidate(tmp_path / "pack")
    report = completed_test_report(candidate)
    outcome = evaluate_publication_policy(
        candidate,
        report,
        valid_publication_policy(),
        evaluation_id="evaluation-model",
        evaluated_at="2026-07-31T12:00:00Z",
        evaluated_by="reviewer-id",
    )
    assert outcome.evaluation is not None
    return outcome.evaluation


def rehash_policy(payload: dict[str, object]) -> dict[str, object]:
    changed = copy.deepcopy(payload)
    changed.pop("policy_sha256", None)
    changed["policy_sha256"] = publication_policy_record_sha256(**changed)
    return changed


def rehash_evaluation(payload: dict[str, object]) -> dict[str, object]:
    changed = copy.deepcopy(payload)
    changed.pop("policy_evaluation_sha256", None)
    changed["policy_evaluation_sha256"] = publication_policy_evaluation_record_sha256(
        **changed
    )
    return changed


def test_policy_model_is_frozen_strict_extra_forbid_and_round_trips() -> None:
    policy = valid_publication_policy()
    with pytest.raises(ValidationError):
        policy.policy_id = "changed"  # type: ignore[misc]
    payload = policy.model_dump(mode="json")
    payload["extra"] = True
    with pytest.raises(ValidationError):
        PublicationPolicyV0.model_validate(payload)
    assert PublicationPolicyV0.model_validate_json(policy.model_dump_json()) == policy


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("minimum_direct_coverage_basis_points", -1),
        ("minimum_execution_coverage_basis_points", 10_001),
        ("minimum_direct_cases_per_rule", -1),
        ("minimum_aggregate_case_count", 1_001),
        ("policy_version", "v1"),
        ("candidate_contract_version", " "),
        ("target_measure_version", "\t"),
    ),
)
def test_policy_rejects_out_of_bounds_and_blank_values(field: str, value: object) -> None:
    payload = valid_publication_policy().model_dump(mode="json")
    payload[field] = value
    with pytest.raises(ValidationError):
        PublicationPolicyV0.model_validate_json(json.dumps(rehash_policy(payload)))


def test_policy_rejects_unordered_duplicate_sets_and_incoherent_scope_pairs() -> None:
    payload = valid_publication_policy().model_dump(mode="json")
    payload["required_direct_rule_states_per_rule"] = ["UNKNOWN", "PASS", "PASS"]
    with pytest.raises(ValidationError, match="unique and ordered"):
        PublicationPolicyV0.model_validate_json(json.dumps(rehash_policy(payload)))

    for identifier_field, version_field in (
        ("target_pack_id", "target_pack_version"),
        ("target_measure_id", "target_measure_version"),
    ):
        payload = valid_publication_policy().model_dump(mode="json")
        payload[identifier_field] = None
        payload[version_field] = "1.0.0"
        with pytest.raises(ValidationError):
            PublicationPolicyV0.model_validate_json(json.dumps(rehash_policy(payload)))


def test_policy_hash_tampering_is_rejected() -> None:
    payload = valid_publication_policy().model_dump(mode="json")
    payload["policy_sha256"] = "0" * 64
    with pytest.raises(ValidationError, match="hash mismatch"):
        PublicationPolicyV0.model_validate_json(json.dumps(payload))


def test_evaluation_models_are_frozen_extra_forbid_and_round_trip(tmp_path: Path) -> None:
    evaluation = evaluation_for(tmp_path)
    with pytest.raises(ValidationError):
        evaluation.decision = PublicationPolicyDecision.NOT_SATISFIED  # type: ignore[misc]
    payload = evaluation.model_dump(mode="json")
    payload["extra"] = True
    with pytest.raises(ValidationError):
        PublicationPolicyEvaluation.model_validate(payload)
    assert PublicationPolicyEvaluation.model_validate_json(evaluation.model_dump_json()) == (
        evaluation
    )


@pytest.mark.parametrize(
    "attack",
    (
        "decision",
        "violation",
        "duplicate-violation",
        "evidence-counter",
        "duplicate-evidence",
        "policy-threshold",
        "policy-scope",
    ),
)
def test_hash_coherent_evaluation_attacks_are_rejected(
    tmp_path: Path, attack: str
) -> None:
    payload = evaluation_for(tmp_path).model_dump(mode="json")
    if attack == "decision":
        payload["decision"] = "NOT_SATISFIED"
    elif attack == "violation":
        payload["violations"] = [
            {
                "reason_code": "TEST_REPORT_NOT_PASSED",
                "message": "test report is not passed",
                "subject_id": None,
            }
        ]
        payload["decision"] = "NOT_SATISFIED"
    elif attack == "duplicate-violation":
        violation = {
            "reason_code": "TEST_REPORT_NOT_PASSED",
            "message": "test report is not passed",
            "subject_id": None,
        }
        payload["violations"] = [violation, violation]
        payload["decision"] = "NOT_SATISFIED"
    elif attack == "evidence-counter":
        payload["evidence"]["direct_coverage_basis_points"] = 0
        payload["policy"]["minimum_direct_coverage_basis_points"] = 1
        payload["policy"] = rehash_policy(payload["policy"])
    elif attack == "duplicate-evidence":
        payload["evidence"]["per_rule"].append(
            copy.deepcopy(payload["evidence"]["per_rule"][0])
        )
    elif attack == "policy-threshold":
        payload["policy"]["minimum_direct_cases_per_rule"] = 2
        payload["policy"] = rehash_policy(payload["policy"])
        payload["policy_sha256"] = payload["policy"]["policy_sha256"]
    else:
        payload["policy"]["target_pack_id"] = "OTHER.PACK"
        payload["policy"] = rehash_policy(payload["policy"])
        payload["policy_sha256"] = payload["policy"]["policy_sha256"]
    with pytest.raises(ValidationError):
        PublicationPolicyEvaluation.model_validate_json(
            json.dumps(rehash_evaluation(payload))
        )


def test_evaluation_hash_tampering_and_noncanonical_timestamp_are_rejected(
    tmp_path: Path,
) -> None:
    evaluation = evaluation_for(tmp_path)
    payload = evaluation.model_dump(mode="json")
    payload["policy_evaluation_sha256"] = "0" * 64
    with pytest.raises(ValidationError, match="hash mismatch"):
        PublicationPolicyEvaluation.model_validate_json(json.dumps(payload))
    payload = evaluation.model_dump(mode="json")
    payload["evaluated_at"] = "2026-07-31T12:00:00+00:00"
    with pytest.raises(ValidationError):
        PublicationPolicyEvaluation.model_validate_json(
            json.dumps(rehash_evaluation(payload))
        )


def test_satisfied_with_violation_and_not_satisfied_without_violation_are_rejected(
    tmp_path: Path,
) -> None:
    evaluation = evaluation_for(tmp_path)
    payload = evaluation.model_dump(mode="json")
    payload["violations"] = [
        {
            "reason_code": PublicationPolicyViolationCode.TEST_REPORT_NOT_PASSED.value,
            "message": "test report is not passed",
            "subject_id": None,
        }
    ]
    with pytest.raises(ValidationError):
        PublicationPolicyEvaluation.model_validate_json(
            json.dumps(rehash_evaluation(payload))
        )
    payload = evaluation.model_dump(mode="json")
    payload["decision"] = PublicationPolicyDecision.NOT_SATISFIED.value
    with pytest.raises(ValidationError):
        PublicationPolicyEvaluation.model_validate_json(
            json.dumps(rehash_evaluation(payload))
        )


def test_outcome_state_machine_and_static_blocking_finding(tmp_path: Path) -> None:
    evaluation = evaluation_for(tmp_path)
    code = PublicationPolicyBlockingReasonCode.INPUT_POLICY_INCOHERENT
    finding = PublicationPolicyBlockingFinding(reason_code=code, message=BLOCKING_MESSAGES[code])
    with pytest.raises(ValidationError):
        PublicationPolicyBlockingFinding(reason_code=code, message="dynamic input")
    with pytest.raises(ValidationError):
        PublicationPolicyOutcome(
            status=PublicationPolicyOutcomeStatus.COMPLETED,
            evaluation=None,
            blocking_findings=(),
        )
    with pytest.raises(ValidationError):
        PublicationPolicyOutcome(
            status=PublicationPolicyOutcomeStatus.BLOCKED,
            evaluation=evaluation,
            blocking_findings=(finding,),
        )


def test_closed_rule_and_aggregate_enums_are_used() -> None:
    policy = valid_publication_policy(
        required_direct_rule_states_per_rule=(RuleState.PASS,),
        required_direct_reason_codes_per_rule=(ReasonCode.PREDICATE_SATISFIED,),
        required_aggregate_states=(AggregateState.ELIGIBLE,),
    )
    assert policy.required_direct_rule_states_per_rule == (RuleState.PASS,)


def test_unordered_violations_and_evidence_are_rejected(tmp_path: Path) -> None:
    candidate = prepared_candidate(tmp_path / "unordered", second_rule=True)
    report = completed_test_report(candidate)
    policy = valid_publication_policy(
        minimum_direct_cases_per_rule=1,
        required_direct_rule_states_per_rule=(RuleState.FAIL,),
    )
    outcome = evaluate_publication_policy(
        candidate,
        report,
        policy,
        evaluation_id="evaluation-unordered",
        evaluated_at="2026-07-31T12:00:00Z",
        evaluated_by="reviewer-id",
    )
    assert outcome.evaluation is not None

    payload = outcome.evaluation.model_dump(mode="json")
    payload["violations"].reverse()
    with pytest.raises(ValidationError, match="unique and ordered"):
        PublicationPolicyEvaluation.model_validate_json(
            json.dumps(rehash_evaluation(payload))
        )

    payload = outcome.evaluation.model_dump(mode="json")
    payload["evidence"]["per_rule"].reverse()
    with pytest.raises(ValidationError, match="unique and ordered"):
        PublicationPolicyEvaluation.model_validate_json(
            json.dumps(rehash_evaluation(payload))
        )
