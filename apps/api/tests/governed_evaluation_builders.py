from __future__ import annotations

import json
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

import test_iperammortamento_governed_registry_runtime as pr49_tests

from app.models.governed_evaluation import (
    EvidenceFactAssertionV1,
    EvidenceProvenanceV1,
    EvidenceSourceV1,
    EvidenceVerificationV1,
    GovernedEvidenceItemV1,
    GovernedEvidenceSnapshotV1,
    GovernedResolutionProofV1,
    VerificationStatus,
)
from app.models.rules import FactSet
from app.api.rule_packs.governed_evaluation_hashes import (
    governed_evidence_snapshot_record_sha256,
)
from app.api.rule_packs.iperammortamento_governed_evaluation import (
    EXPECTED_ACTIVATED_ENTRY_SHA256,
    EXPECTED_ACTIVATED_REGISTRY_SHA256,
    EXPECTED_ACTIVATION_RECORD_SHA256,
    EXPECTED_EXECUTABLE_CATALOG_SHA256,
    EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
    EXPECTED_RELEASE_SHA256,
    EXPECTED_RESOLUTION_RECORD_SHA256,
    IperammortamentoGovernedEvaluationInputV1,
)
from app.api.rule_packs.release_registry_resolution_v2 import (
    RulePackReleaseResolutionRecordV2,
    resolution_record_v2_sha256,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
AGGREGATE_PATH = (
    REPOSITORY_ROOT
    / "rule-packs"
    / "it"
    / "national"
    / "iperammortamento-2026-2028"
    / "tests"
    / "AGGREGATE.yaml"
)
RESOLUTION_AS_OF = datetime(2026, 8, 20, tzinfo=UTC)


@cache
def authentic_resolution():
    _, _, _, source = pr49_tests.governed_runtime_chain.__wrapped__()
    activation = pr49_tests._activate(source)
    return pr49_tests._resolve(activation, "2026-08-20T00:00:00Z")


@cache
def aggregate_fact_set(case_id: str = "AGG.ELIGIBLE.MATERIAL") -> FactSet:
    payload = json.loads(AGGREGATE_PATH.read_text(encoding="utf-8"))
    case = next(item for item in payload["cases"] if item["test_case_id"] == case_id)
    return FactSet.model_validate_json(json.dumps(case["facts"]))


def evidence_snapshot_from_facts(
    facts: FactSet,
    *,
    verification_status: VerificationStatus = VerificationStatus.VERIFIED,
) -> GovernedEvidenceSnapshotV1:
    items = tuple(
        GovernedEvidenceItemV1(
            evidence_id=observation.evidence.evidence_id,
            fact_assertion=EvidenceFactAssertionV1(
                fact_path=fact.path,
                value=observation.value,
                effective_from=datetime(2026, 1, 1, tzinfo=UTC),
                effective_to=None,
            ),
            source=EvidenceSourceV1(
                source_id=observation.evidence.source_id,
                source_type=observation.evidence.source_type,
                document_id=observation.evidence.document_id,
                document_version=observation.evidence.document_version,
                page=observation.evidence.page,
                locator=observation.evidence.locator,
            ),
            provenance=EvidenceProvenanceV1(
                extraction_method=observation.evidence.extraction_method,
                observed_at=datetime(2026, 8, 11, 10, tzinfo=UTC),
                observation_version=observation.observation_version,
            ),
            verification=EvidenceVerificationV1(
                verification_status=verification_status,
                verified_at=(
                    datetime(2026, 8, 11, 11, tzinfo=UTC)
                    if verification_status is VerificationStatus.VERIFIED
                    else None
                ),
                valid_from=datetime(2026, 8, 11, tzinfo=UTC),
                valid_until=None,
            ),
        )
        for fact in facts.facts
        for observation in fact.observations
    )
    return build_evidence_snapshot(items)


def eligible_evidence_snapshot() -> GovernedEvidenceSnapshotV1:
    return evidence_snapshot_from_facts(aggregate_fact_set())


def build_evidence_snapshot(
    items: tuple[GovernedEvidenceItemV1, ...],
) -> GovernedEvidenceSnapshotV1:
    ordered = tuple(
        sorted(items, key=lambda item: (item.fact_assertion.fact_path, item.evidence_id))
    )
    digest = governed_evidence_snapshot_record_sha256(ordered)
    return GovernedEvidenceSnapshotV1(
        evidence_items=items,
        evidence_snapshot_sha256=digest,
    )


def replace_item(
    snapshot: GovernedEvidenceSnapshotV1,
    evidence_id: str,
    replacement: GovernedEvidenceItemV1 | None,
) -> GovernedEvidenceSnapshotV1:
    items = tuple(
        candidate
        for item in snapshot.evidence_items
        for candidate in (() if item.evidence_id == evidence_id else (item,))
    )
    if replacement is not None:
        items += (replacement,)
    return build_evidence_snapshot(items)


def proof_from_authorized(resolved=None) -> GovernedResolutionProofV1:
    outcome = authentic_resolution() if resolved is None else resolved
    assert outcome.resolution_record is not None
    assert outcome.executable_rule_pack is not None
    record = outcome.resolution_record
    return GovernedResolutionProofV1(
        activation_record_id=outcome.activation_record_id,
        activation_record_sha256=outcome.activation_record_sha256,
        registry_id=outcome.registry_id,
        registry_sha256=outcome.registry_sha256,
        registry_entry_id=record.registry_entry_id,
        registry_entry_sha256=record.registry_entry_sha256,
        resolution_record=record,
        executable_rule_pack=outcome.executable_rule_pack,
    )


def future_proof(proof: GovernedResolutionProofV1) -> GovernedResolutionProofV1:
    record = proof.resolution_record
    values = record.model_dump(mode="python", exclude={"resolution_sha256"})
    values["as_of"] = datetime(2030, 1, 1, tzinfo=UTC)
    changed = RulePackReleaseResolutionRecordV2(
        **values,
        resolution_sha256=resolution_record_v2_sha256(**values),
    )
    return GovernedResolutionProofV1(
        activation_record_id=proof.activation_record_id,
        activation_record_sha256=proof.activation_record_sha256,
        registry_id=proof.registry_id,
        registry_sha256=proof.registry_sha256,
        registry_entry_id=proof.registry_entry_id,
        registry_entry_sha256=proof.registry_entry_sha256,
        resolution_record=changed,
        executable_rule_pack=proof.executable_rule_pack,
    )


def wrapper(resolved=None, evidence=None) -> IperammortamentoGovernedEvaluationInputV1:
    return IperammortamentoGovernedEvaluationInputV1(
        authorized_resolution_outcome=(authentic_resolution() if resolved is None else resolved),
        evidence_snapshot=(eligible_evidence_snapshot() if evidence is None else evidence),
    )


def anchors() -> dict[str, str]:
    return {
        "expected_activation_record_sha256": EXPECTED_ACTIVATION_RECORD_SHA256,
        "expected_activated_registry_sha256": EXPECTED_ACTIVATED_REGISTRY_SHA256,
        "expected_activated_registry_entry_sha256": EXPECTED_ACTIVATED_ENTRY_SHA256,
        "expected_resolution_record_sha256": EXPECTED_RESOLUTION_RECORD_SHA256,
        "expected_release_sha256": EXPECTED_RELEASE_SHA256,
        "expected_executable_catalog_sha256": EXPECTED_EXECUTABLE_CATALOG_SHA256,
        "expected_executable_rule_pack_sha256": EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
    }
