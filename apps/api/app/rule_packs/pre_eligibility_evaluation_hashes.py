from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from afos_api.rule_packs.canonical import canonicalize_semantic_projection

if TYPE_CHECKING:
    from afos_api.rule_packs.pre_eligibility_evaluation_models import PreEligibilityEvaluation


def pre_eligibility_evaluation_record_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values["schema_version"],
        "contract_version": values["contract_version"],
        "case_id": values["case_id"],
        "applicant_id": values["applicant_id"],
        "project_id": values["project_id"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "pack_id": values["pack_id"],
        "pack_version": values["pack_version"],
        "draft_pack_semantic_sha256": values["draft_pack_semantic_sha256"],
        "release_id": values["release_id"],
        "release_sha256": values["release_sha256"],
        "executable_rule_pack_sha256": values["executable_rule_pack_sha256"],
        "case_snapshot_sha256": values["case_snapshot_sha256"],
        "as_of": values["as_of"],
        "prepared_at": values["prepared_at"],
        "runtime_evaluation_report_sha256": values["runtime_evaluation_report_sha256"],
        "aggregate_state": values["aggregate_state"],
        "total_rules": values["total_rules"],
        "evaluated_rule_ids": values["evaluated_rule_ids"],
        "missing_fact_paths": values["missing_fact_paths"],
    }


def pre_eligibility_evaluation_record_sha256(**values: object) -> str:
    envelope = {
        "hash_contract": "afos.sha256/v0",
        "artifact_type": "pre-eligibility-evaluation",
        "schema_version": "afos.pre-eligibility-evaluation/v0",
        "payload": pre_eligibility_evaluation_record_projection(**values),
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def pre_eligibility_evaluation_sha256(evaluation: PreEligibilityEvaluation) -> str:
    return pre_eligibility_evaluation_record_sha256(
        schema_version=evaluation.schema_version,
        contract_version=evaluation.contract_version,
        case_id=evaluation.case_id,
        applicant_id=evaluation.applicant_id,
        project_id=evaluation.project_id,
        measure_id=evaluation.measure_id,
        measure_version=evaluation.measure_version,
        pack_id=evaluation.pack_id,
        pack_version=evaluation.pack_version,
        draft_pack_semantic_sha256=evaluation.draft_pack_semantic_sha256,
        release_id=evaluation.release_id,
        release_sha256=evaluation.release_sha256,
        executable_rule_pack_sha256=evaluation.executable_rule_pack_sha256,
        case_snapshot_sha256=evaluation.case_snapshot_sha256,
        as_of=evaluation.as_of,
        prepared_at=evaluation.prepared_at,
        runtime_evaluation_report_sha256=evaluation.runtime_evaluation_report_sha256,
        aggregate_state=evaluation.aggregate_state,
        total_rules=evaluation.total_rules,
        evaluated_rule_ids=evaluation.evaluated_rule_ids,
        missing_fact_paths=evaluation.missing_fact_paths,
    )
