from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from afos_api.rule_packs.canonical import canonicalize_semantic_projection

if TYPE_CHECKING:
    from afos_api.rule_packs.publication_policy_models import (
        PublicationPolicyEvaluation,
        PublicationPolicyV0,
    )

HASH_CONTRACT = "afos.sha256/v0"
POLICY_ARTIFACT_TYPE = "publication-policy"
EVALUATION_ARTIFACT_TYPE = "publication-policy-evaluation"


def publication_policy_record_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "policy_id": values["policy_id"],
        "policy_version": values["policy_version"],
        "candidate_contract_version": values["candidate_contract_version"],
        "runner_contract_version": values["runner_contract_version"],
        "rule_engine_contract_version": values["rule_engine_contract_version"],
        "require_test_report_passed": values["require_test_report_passed"],
        "minimum_direct_coverage_basis_points": values[
            "minimum_direct_coverage_basis_points"
        ],
        "minimum_execution_coverage_basis_points": values[
            "minimum_execution_coverage_basis_points"
        ],
        "minimum_direct_cases_per_rule": values["minimum_direct_cases_per_rule"],
        "minimum_aggregate_case_count": values["minimum_aggregate_case_count"],
        "required_direct_rule_states_per_rule": values[
            "required_direct_rule_states_per_rule"
        ],
        "required_direct_reason_codes_per_rule": values[
            "required_direct_reason_codes_per_rule"
        ],
        "required_aggregate_states": values["required_aggregate_states"],
        "required_aggregate_reason_codes": values["required_aggregate_reason_codes"],
        "target_pack_id": values["target_pack_id"],
        "target_pack_version": values["target_pack_version"],
        "target_measure_id": values["target_measure_id"],
        "target_measure_version": values["target_measure_version"],
    }


def publication_policy_projection(policy: PublicationPolicyV0) -> dict[str, object]:
    values = policy.model_dump(mode="python", exclude={"policy_sha256"})
    return publication_policy_record_projection(**values)


def _digest(*, artifact_type: str, schema_version: str, payload: object) -> str:
    envelope = {
        "hash_contract": HASH_CONTRACT,
        "artifact_type": artifact_type,
        "schema_version": schema_version,
        "payload": payload,
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def publication_policy_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type=POLICY_ARTIFACT_TYPE,
        schema_version=str(values["schema_version"]),
        payload=publication_policy_record_projection(**values),
    )


def publication_policy_sha256(policy: PublicationPolicyV0) -> str:
    return _digest(
        artifact_type=POLICY_ARTIFACT_TYPE,
        schema_version=policy.schema_version,
        payload=publication_policy_projection(policy),
    )


def publication_policy_evaluation_record_projection(
    **values: object,
) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "evaluator_contract_version": values["evaluator_contract_version"],
        "candidate_contract_version": values["candidate_contract_version"],
        "runner_contract_version": values["runner_contract_version"],
        "rule_engine_contract_version": values["rule_engine_contract_version"],
        "decision": values["decision"],
        "evaluation_id": values["evaluation_id"],
        "evaluated_at": values["evaluated_at"],
        "evaluated_by": values["evaluated_by"],
        "candidate_id": values["candidate_id"],
        "candidate_sha256": values["candidate_sha256"],
        "test_run_id": values["test_run_id"],
        "test_report_sha256": values["test_report_sha256"],
        "pack_id": values["pack_id"],
        "pack_version": values["pack_version"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "policy": values["policy"],
        "policy_sha256": values["policy_sha256"],
        "evidence": values["evidence"],
        "violations": values["violations"],
    }


def publication_policy_evaluation_projection(
    evaluation: PublicationPolicyEvaluation,
) -> dict[str, object]:
    values = evaluation.model_dump(mode="python", exclude={"policy_evaluation_sha256"})
    return publication_policy_evaluation_record_projection(**values)


def publication_policy_evaluation_record_sha256(**values: object) -> str:
    return _digest(
        artifact_type=EVALUATION_ARTIFACT_TYPE,
        schema_version=str(values["schema_version"]),
        payload=publication_policy_evaluation_record_projection(**values),
    )


def publication_policy_evaluation_sha256(
    evaluation: PublicationPolicyEvaluation,
) -> str:
    return _digest(
        artifact_type=EVALUATION_ARTIFACT_TYPE,
        schema_version=evaluation.schema_version,
        payload=publication_policy_evaluation_projection(evaluation),
    )
