from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from afos_api.rule_packs.canonical import canonicalize_semantic_projection

if TYPE_CHECKING:
    from afos_api.rule_packs.runner_models import TestRunReport

HASH_CONTRACT = "afos.sha256/v0"
REPORT_HASH_ARTIFACT_TYPE = "deterministic-test-run-report"


def test_report_record_projection(**values: object) -> dict[str, object]:
    """Return the explicit semantic projection, excluding the digest itself."""
    return {
        "schema_version": values["schema_version"],
        "runner_contract_version": values["runner_contract_version"],
        "rule_engine_contract_version": values["rule_engine_contract_version"],
        "status": values["status"],
        "run_id": values["run_id"],
        "executed_at": values["executed_at"],
        "executed_by": values["executed_by"],
        "candidate_id": values["candidate_id"],
        "candidate_sha256": values["candidate_sha256"],
        "pack_id": values["pack_id"],
        "pack_version": values["pack_version"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "candidate_rules": values["candidate_rules"],
        "candidate_suites": values["candidate_suites"],
        "total_case_count": values["total_case_count"],
        "passed_case_count": values["passed_case_count"],
        "failed_case_count": values["failed_case_count"],
        "rule_case_results": values["rule_case_results"],
        "aggregate_case_results": values["aggregate_case_results"],
        "coverage": values["coverage"],
    }


def test_report_projection(report: TestRunReport) -> dict[str, object]:
    payload = report.model_dump(mode="python", exclude={"test_report_sha256"})
    return test_report_record_projection(**payload)


def _digest(*, schema_version: str, payload: object) -> str:
    envelope = {
        "hash_contract": HASH_CONTRACT,
        "artifact_type": REPORT_HASH_ARTIFACT_TYPE,
        "schema_version": schema_version,
        "payload": payload,
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def test_report_record_sha256(**values: object) -> str:
    return _digest(
        schema_version=str(values["schema_version"]),
        payload=test_report_record_projection(**values),
    )


def test_report_sha256(report: TestRunReport) -> str:
    return _digest(
        schema_version=report.schema_version,
        payload=test_report_projection(report),
    )
