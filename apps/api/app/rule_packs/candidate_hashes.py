from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from pydantic import BaseModel

from afos_api.rule_packs.canonical import canonicalize_semantic_projection
from afos_api.rule_packs.test_models import (
    EditorialAggregateTestCase,
    EditorialFactSet,
    EditorialRuleTestCase,
    EditorialRuleTestSuiteV0,
    EditorialTestSuite,
)

if TYPE_CHECKING:
    from afos_api.rule_packs.candidate_models import (
        CandidateArtifactRef,
        PublicationCandidate,
    )

HASH_CONTRACT = "afos.sha256/v0"


def source_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def domain_sha256(*, artifact_type: str, schema_version: str, payload: object) -> str:
    envelope = {
        "hash_contract": HASH_CONTRACT,
        "artifact_type": artifact_type,
        "schema_version": schema_version,
        "payload": payload,
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def facts_projection(facts: EditorialFactSet) -> dict[str, object]:
    return {
        "facts": tuple(
            {
                "path": fact.path,
                "observations": tuple(
                    observation.model_dump(mode="python")
                    for observation in sorted(
                        fact.observations,
                        key=lambda item: item.evidence.evidence_id,
                    )
                ),
            }
            for fact in sorted(facts.facts, key=lambda item: item.path)
        )
    }


def _expected_rule_projection(expected: BaseModel) -> dict[str, object]:
    payload = expected.model_dump(mode="python")
    for field in (
        "applicability_evidence_ids",
        "used_evidence_ids",
        "conflicting_evidence_ids",
    ):
        payload[field] = tuple(sorted(payload[field]))
    payload["normative_references"] = tuple(
        sorted(
            payload["normative_references"],
            key=lambda item: (
                item["source_id"],
                item["source_version"],
                item["locator"],
            ),
        )
    )
    return payload


def _expected_aggregate_projection(expected: BaseModel) -> dict[str, object]:
    payload = expected.model_dump(mode="python")
    for field in (
        "evaluated_rule_ids",
        "blocking_rule_ids",
        "unknown_rule_ids",
        "conflicting_rule_ids",
        "applicable_rule_ids",
    ):
        payload[field] = tuple(sorted(payload[field]))
    return payload


def test_case_projection(
    case: EditorialRuleTestCase | EditorialAggregateTestCase,
    *,
    kind: str,
    pack_id: str,
    pack_version: str,
    include_test_case_id: bool,
) -> dict[str, object]:
    context_payload = case.evaluation_context.model_dump(mode="python")
    payload: dict[str, object] = {
        "kind": kind,
        "pack_id": pack_id,
        "pack_version": pack_version,
        "evaluation_context": context_payload,
        "facts": facts_projection(case.facts),
    }
    if include_test_case_id:
        payload["test_case_id"] = case.test_case_id
    if isinstance(case, EditorialRuleTestCase):
        payload["rule_id"] = case.rule_id
        payload["rule_version"] = case.rule_version
        expected_payload = _expected_rule_projection(case.expected_result)
    else:
        expected_payload = _expected_aggregate_projection(case.expected_result)
    if not include_test_case_id:
        context_payload = dict(context_payload)
        context_payload.pop("evaluation_id")
        payload["evaluation_context"] = context_payload
        expected_payload = dict(expected_payload)
        expected_payload.pop("evaluation_id")
    payload["expected_result"] = expected_payload
    return payload


def test_case_semantic_sha256(
    case: EditorialRuleTestCase | EditorialAggregateTestCase,
    *,
    kind: str,
    pack_id: str,
    pack_version: str,
) -> str:
    return domain_sha256(
        artifact_type="test-case",
        schema_version="afos.test-case/v0",
        payload=test_case_projection(
            case,
            kind=kind,
            pack_id=pack_id,
            pack_version=pack_version,
            include_test_case_id=False,
        ),
    )


def test_suite_projection(suite: EditorialTestSuite) -> dict[str, object]:
    kind = "RULE" if isinstance(suite, EditorialRuleTestSuiteV0) else "AGGREGATE"
    return {
        "suite_id": suite.suite_id,
        "pack_id": suite.pack_id,
        "pack_version": suite.pack_version,
        "cases": tuple(
            test_case_projection(
                case,
                kind=kind,
                pack_id=suite.pack_id,
                pack_version=suite.pack_version,
                include_test_case_id=True,
            )
            for case in sorted(suite.cases, key=lambda item: item.test_case_id)
        ),
    }


def test_suite_semantic_sha256(suite: EditorialTestSuite) -> str:
    artifact_type = (
        "rule-test-suite" if isinstance(suite, EditorialRuleTestSuiteV0) else "aggregate-test-suite"
    )
    return domain_sha256(
        artifact_type=artifact_type,
        schema_version=suite.schema_version,
        payload=test_suite_projection(suite),
    )


def artifact_set_projection(
    artifacts: tuple[CandidateArtifactRef, ...],
) -> tuple[dict[str, object], ...]:
    return tuple(
        {
            "artifact_kind": artifact.artifact_kind,
            "source_file": artifact.source_file,
            "source_sha256": artifact.source_sha256,
            "semantic_sha256": artifact.semantic_sha256,
        }
        for artifact in sorted(
            artifacts, key=lambda item: (item.artifact_kind.value, item.source_file)
        )
    )


def artifact_set_sha256(artifacts: tuple[CandidateArtifactRef, ...]) -> str:
    return domain_sha256(
        artifact_type="candidate-artifact-set",
        schema_version="afos.candidate-artifact-set/v0",
        payload=artifact_set_projection(artifacts),
    )


def candidate_record_projection(
    *,
    schema_version: object,
    candidate_contract_version: object,
    status: object,
    candidate_id: object,
    created_at: object,
    created_by: object,
    pack_id: object,
    pack_version: object,
    measure_id: object,
    measure_version: object,
    draft_pack_semantic_sha256: object,
    artifact_set_sha256_value: object,
    rules: tuple[BaseModel, ...],
    test_suites: tuple[BaseModel, ...],
) -> dict[str, object]:
    return {
        "schema_version": schema_version,
        "candidate_contract_version": candidate_contract_version,
        "status": status,
        "candidate_id": candidate_id,
        "created_at": created_at,
        "created_by": created_by,
        "pack_id": pack_id,
        "pack_version": pack_version,
        "measure_id": measure_id,
        "measure_version": measure_version,
        "draft_pack_semantic_sha256": draft_pack_semantic_sha256,
        "artifact_set_sha256": artifact_set_sha256_value,
        "rules": tuple(
            rule.model_dump(mode="python")
            for rule in sorted(rules, key=lambda item: (item.rule.id, item.rule.rule_version))
        ),
        "test_suites": tuple(
            suite.model_dump(mode="python")
            for suite in sorted(
                test_suites,
                key=lambda item: (item.kind.value, item.suite.suite_id, item.source_file),
            )
        ),
    }


def candidate_projection(candidate: PublicationCandidate) -> dict[str, object]:
    return candidate_record_projection(
        schema_version=candidate.schema_version,
        candidate_contract_version=candidate.candidate_contract_version,
        status=candidate.status,
        candidate_id=candidate.candidate_id,
        created_at=candidate.created_at,
        created_by=candidate.created_by,
        pack_id=candidate.pack_id,
        pack_version=candidate.pack_version,
        measure_id=candidate.measure_id,
        measure_version=candidate.measure_version,
        draft_pack_semantic_sha256=candidate.draft_pack_semantic_sha256,
        artifact_set_sha256_value=candidate.artifact_set_sha256,
        rules=candidate.rules,
        test_suites=candidate.test_suites,
    )


def candidate_record_sha256(**values: object) -> str:
    return domain_sha256(
        artifact_type="publication-candidate-record",
        schema_version=str(values["schema_version"]),
        payload=candidate_record_projection(**values),  # type: ignore[arg-type]
    )


def candidate_sha256(candidate: PublicationCandidate) -> str:
    return domain_sha256(
        artifact_type="publication-candidate-record",
        schema_version=candidate.schema_version,
        payload=candidate_projection(candidate),
    )
