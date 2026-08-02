from __future__ import annotations

from pathlib import Path

from afos_api.rule_packs import (
    load_declared_candidate_documents,
    parse_editorial_yaml,
    validate_draft_rule_pack,
)
from afos_api.rule_packs.piemonte_publication_readiness import (
    build_piemonte_publication_readiness,
)
from afos_api.rule_packs.publication_readiness_hashes import (
    draft_artifact_source_catalog_projection,
    draft_artifact_source_catalog_sha256,
    publication_readiness_bundle_projection,
    publication_readiness_bundle_record_sha256,
    publication_readiness_bundle_sha256,
)
from afos_api.rule_packs.test_models import EditorialRuleTestSuiteV0

PACK_ROOT = (
    Path(__file__).resolve().parents[3]
    / "rule-packs"
    / "it"
    / "piemonte"
    / "voucher-digitalizzazione-pmi-2026"
)


def readiness_inputs():
    draft = validate_draft_rule_pack(PACK_ROOT)
    documents = load_declared_candidate_documents(PACK_ROOT, draft)
    by_path = {item.source_file: item.content for item in documents}
    assert draft.manifest is not None
    suites = tuple(
        EditorialRuleTestSuiteV0.model_validate(
            parse_editorial_yaml(by_path[item.path], source_file=item.path)
        )
        for item in draft.manifest.test_vector_files
    )
    return draft, documents, suites


def build_bundle():
    draft, documents, suites = readiness_inputs()
    return build_piemonte_publication_readiness(
        draft,
        documents,
        suites,
        candidate_id="PIEMONTE.VDPMI2026.CANDIDATE.001",
        candidate_created_at="2026-08-02T10:00:00Z",
        candidate_created_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
        run_id="PIEMONTE.VDPMI2026.RUN.001",
        executed_at="2026-08-02T10:05:00Z",
        executed_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
        evaluation_id="PIEMONTE.VDPMI2026.POLICY-EVALUATION.001",
        evaluated_at="2026-08-02T10:10:00Z",
        evaluated_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
    ).bundle


def test_draft_artifact_source_catalog_projection_is_explicit_and_ordered() -> None:
    _, documents, _ = readiness_inputs()
    projection = draft_artifact_source_catalog_projection(tuple(reversed(documents)))
    assert len(projection) == 25
    assert tuple(item["source_file"] for item in projection) == tuple(
        sorted(item.source_file for item in documents)
    )
    assert set(projection[0]) == {"source_file", "source_sha256"}


def test_draft_artifact_source_catalog_golden_hash() -> None:
    _, documents, _ = readiness_inputs()
    assert draft_artifact_source_catalog_sha256(documents) == (
        "7de7c5ed94f9c2c7b122381eb65052c75148a9ef09d801dd4c0769e50ecf789b"
    )
    assert draft_artifact_source_catalog_sha256(tuple(reversed(documents))) == (
        draft_artifact_source_catalog_sha256(documents)
    )


def test_readiness_projection_is_explicit_and_excludes_only_own_hash() -> None:
    bundle = build_bundle()
    projection = publication_readiness_bundle_projection(bundle)
    assert set(projection) == set(type(bundle).model_fields) - {"readiness_bundle_sha256"}
    assert "readiness_bundle_sha256" not in projection


def test_real_blocked_bundle_golden_hash() -> None:
    bundle = build_bundle()
    assert bundle.readiness_bundle_sha256 == (
        "7888de620081d46be67e323288eaa52b7c96bef9c0a58a47658ddf57de6aea6b"
    )
    assert publication_readiness_bundle_sha256(bundle) == bundle.readiness_bundle_sha256


def test_every_semantic_bundle_field_is_hash_bound() -> None:
    bundle = build_bundle()
    values = bundle.model_dump(mode="python", exclude={"readiness_bundle_sha256"})
    baseline = publication_readiness_bundle_record_sha256(**values)
    changes = {
        "manifest_source_sha256": "a" * 64,
        "draft_pack_semantic_sha256": "b" * 64,
        "declared_case_count": 47,
        "status": "READY_FOR_HUMAN_REVIEW",
    }
    for field, value in changes.items():
        changed = {**values, field: value}
        assert publication_readiness_bundle_record_sha256(**changed) != baseline
