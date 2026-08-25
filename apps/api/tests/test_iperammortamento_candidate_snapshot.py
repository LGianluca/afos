from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pytest

import app.rule_packs.iperammortamento_candidate_snapshot as workflow
import app.rule_packs.iperammortamento_candidate_snapshot_cli as cli_module
from app.models.candidate import (
    CandidateBoundaryStatus,
    CandidatePreparationOutcome,
    CandidatePreparationStatus,
    CandidateSuiteKind,
)
from app.models.rule_packs import IssueCode, SourceVerificationStatus
from app.models.rules import ExtractionMethod
from app.rule_packs import load_declared_candidate_documents, validate_draft_rule_pack
from app.rule_packs.iperammortamento_candidate_snapshot import (
    CandidateSnapshotInputCode,
    IperammortamentoCandidateSnapshotError,
    build_iperammortamento_candidate_snapshot,
)
from app.rule_packs.iperammortamento_candidate_snapshot_cli import (
    STATIC_ERROR,
)
from app.rule_packs.iperammortamento_candidate_snapshot_cli import (
    main as cli_main,
)
from app.rule_packs.loader import LoadedEditorialDocument

PACK_ROOT = (
    Path(__file__).resolve().parents[3]
    / "rule-packs"
    / "it"
    / "national"
    / "iperammortamento-2026-2028"
)
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
METADATA = {
    "candidate_id": "TEST.IT.NAT.IPERAMM2026.CANDIDATE.001",
    "created_at": "2026-08-17T10:00:00Z",
    "created_by": "TEST.OPERATOR",
}
EXPECTED_IDENTITY = (
    "IT.NAT.IPERAMM2026",
    "0.3.0",
    "IT.NAT.IPERAMM2026",
    "LEGAL_BASELINE_2026-07-20",
)
EXPECTED_MANIFEST_SHA256 = "3330aa449cb3cc0bb30a8ffe533d04da54407d6b59c114bb20104b1142f2dc02"
EXPECTED_PACK_SEMANTIC_SHA256 = "c2635d29f90af0940ce78ebf910e53e6f24993e4a8d91d4102fd227b6c5d6d90"
EXPECTED_REVIEWER = "YEPA_RESEARCH_LLM_REVIEWER"
EXPECTED_INTERPRETATIONS = {
    "IT.NAT.IPERAMM2026.INT.SUBJ.001": (
        "0.1.0",
        "d7c59f28ff12840b0243fae1b0c38d96a46af3d43463ca03a7db4ffd0a946958",
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.002": (
        "0.1.1",
        "79618f1b32b3124a0608b05d25d534b24e2574bfbe1e175ff23b0a77956d2121",
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.003": (
        "0.1.0",
        "5cf6ebab84cf9c60b6d7ab5876169aeea1ee1b8fce20477da753b335ee8fcbcb",
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.004": (
        "0.1.0",
        "2f3ff39adec3b136fa4f6b68f6b702ac20548d308c5569a75af41b9b21ba179e",
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.005": (
        "0.1.0",
        "42a3c4acde2f484507a3d19810bebff8f727fc45119092cbfdd1b3f6bf8af9e0",
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.006": (
        "0.1.1",
        "0264e7912edd4931bedb787675d4c3156a84056f2c05028ba4a2e3daafcbfd4c",
    ),
    "IT.NAT.IPERAMM2026.INT.INV.001": (
        "0.1.0",
        "4f000e995d5ef88c9244090a851585569481224eee0a49ed689b8458364146d1",
    ),
    "IT.NAT.IPERAMM2026.INT.INV.002": (
        "0.1.0",
        "35db2bc41a10a09d0274ea08f6c5fcbf2ae3a15b1264cc9c6bd6f06750fd1de4",
    ),
    "IT.NAT.IPERAMM2026.INT.INV.003": (
        "0.1.0",
        "68859ac42fec0b9f95f66e16fc4218a972dc83bc6cfa46d110c87020333a3f5d",
    ),
    "IT.NAT.IPERAMM2026.INT.INV.004": (
        "0.1.0",
        "abe995fdfbf79235bf4ab256e8d656253de27dfeea2d180f43d09865b0b8be0a",
    ),
    "IT.NAT.IPERAMM2026.INT.INV.005": (
        "0.1.0",
        "bd9dc5bdfa9a6834680ae49f6632f73dad0aa031df553d6273ba09d67b9420e0",
    ),
    "IT.NAT.IPERAMM2026.INT.TIME.001": (
        "0.1.1",
        "c1cfb2de6b2cf54f0dda4b734abc846f6de25de8ef816643aef207dbba3a11c6",
    ),
}
EXPECTED_RULE_MAPPING = {
    "IT.NAT.IPERAMM2026.INT.SUBJ.001": {"IT.NAT.IPERAMM2026.SUBJ.001"},
    "IT.NAT.IPERAMM2026.INT.SUBJ.002": {
        "IT.NAT.IPERAMM2026.SUBJ.002.STRUCTURE",
        "IT.NAT.IPERAMM2026.SUBJ.002.ITALY",
        "IT.NAT.IPERAMM2026.SUBJ.002.FER",
    },
    "IT.NAT.IPERAMM2026.INT.SUBJ.003": {
        "IT.NAT.IPERAMM2026.SUBJ.003.PROCEDURE",
        "IT.NAT.IPERAMM2026.SUBJ.003.PROCEEDING",
    },
    "IT.NAT.IPERAMM2026.INT.SUBJ.004": {"IT.NAT.IPERAMM2026.SUBJ.004"},
    "IT.NAT.IPERAMM2026.INT.SUBJ.005": {"IT.NAT.IPERAMM2026.SUBJ.005"},
    "IT.NAT.IPERAMM2026.INT.SUBJ.006": {"IT.NAT.IPERAMM2026.SUBJ.006"},
    "IT.NAT.IPERAMM2026.INT.INV.001": {"IT.NAT.IPERAMM2026.INV.001"},
    "IT.NAT.IPERAMM2026.INT.INV.002": {"IT.NAT.IPERAMM2026.INV.002"},
    "IT.NAT.IPERAMM2026.INT.INV.003": {"IT.NAT.IPERAMM2026.INV.003"},
    "IT.NAT.IPERAMM2026.INT.INV.004": {"IT.NAT.IPERAMM2026.INV.004"},
    "IT.NAT.IPERAMM2026.INT.INV.005": set(),
    "IT.NAT.IPERAMM2026.INT.TIME.001": {
        "IT.NAT.IPERAMM2026.TIME.001.TUIR",
        "IT.NAT.IPERAMM2026.TIME.001.FER",
        "IT.NAT.IPERAMM2026.TIME.001.START",
        "IT.NAT.IPERAMM2026.TIME.001.END",
    },
}
EXPECTED_QUALIFIED_PAIRS = (
    ("DOCUMENT", "HUMAN_VERIFIED"),
    ("OFFICIAL_REGISTRY", "HUMAN_VERIFIED"),
    ("OFFICIAL_REGISTRY", "REGISTRY_IMPORTED"),
)
EXPECTED_COUNTS = {
    "documents": 36,
    "sources": 8,
    "interpretations": 12,
    "rules": 17,
    "suites": 18,
    "rule_cases": 102,
    "aggregate_cases": 26,
    "cases": 128,
}
EXPECTED_WARNINGS = Counter(
    {
        IssueCode.PUBLICATION_GATE_NOT_EVALUATED: 1,
        IssueCode.TEST_VECTOR_CONTENT_NOT_EVALUATED: 1,
    }
)


def inputs():
    draft = validate_draft_rule_pack(PACK_ROOT)
    documents = load_declared_candidate_documents(PACK_ROOT, draft)
    return draft, documents


def build(**metadata: str) -> CandidatePreparationOutcome:
    draft, documents = inputs()
    return build_iperammortamento_candidate_snapshot(draft, documents, **{**METADATA, **metadata})


def cli_args(pack_root: Path = PACK_ROOT, **metadata: str) -> tuple[str, ...]:
    values = {**METADATA, **metadata}
    return (
        "--pack-root",
        str(pack_root),
        "--candidate-id",
        values["candidate_id"],
        "--created-at",
        values["created_at"],
        "--created-by",
        values["created_by"],
    )


def test_real_pack_produces_exact_ready_candidate() -> None:
    draft, documents = inputs()
    outcome = build_iperammortamento_candidate_snapshot(draft, documents, **METADATA)
    candidate = outcome.candidate
    assert outcome.report.status is CandidatePreparationStatus.READY
    assert candidate is not None
    assert candidate.status is CandidateBoundaryStatus.READY_FOR_TEST
    assert draft.manifest is not None
    assert (
        outcome.report.pack_id,
        outcome.report.pack_version,
        candidate.pack_id,
        candidate.pack_version,
        draft.manifest.pack_id,
        draft.manifest.pack_version,
    ) == (
        "IT.NAT.IPERAMM2026",
        "0.3.0",
        "IT.NAT.IPERAMM2026",
        "0.3.0",
        "IT.NAT.IPERAMM2026",
        "0.3.0",
    )
    assert (
        candidate.pack_id,
        candidate.pack_version,
        candidate.measure_id,
        candidate.measure_version,
    ) == EXPECTED_IDENTITY
    assert candidate.draft_pack_semantic_sha256 == EXPECTED_PACK_SEMANTIC_SHA256
    assert len(documents) == len(candidate.artifacts) == EXPECTED_COUNTS["documents"]
    assert len(candidate.rules) == EXPECTED_COUNTS["rules"]
    assert len(candidate.test_suites) == EXPECTED_COUNTS["suites"]
    assert sum(len(item.test_cases) for item in candidate.test_suites) == (EXPECTED_COUNTS["cases"])
    assert Counter(item.kind for item in candidate.test_suites) == Counter(
        {CandidateSuiteKind.RULE: 17, CandidateSuiteKind.AGGREGATE: 1}
    )
    assert (
        sum(
            len(item.test_cases)
            for item in candidate.test_suites
            if item.kind is CandidateSuiteKind.RULE
        )
        == EXPECTED_COUNTS["rule_cases"]
    )
    assert (
        sum(
            len(item.test_cases)
            for item in candidate.test_suites
            if item.kind is CandidateSuiteKind.AGGREGATE
        )
        == EXPECTED_COUNTS["aggregate_cases"]
    )
    manifest = next(item for item in candidate.artifacts if item.source_file == "manifest.yaml")
    assert manifest.source_sha256 == EXPECTED_MANIFEST_SHA256
    assert hashlib.sha256((PACK_ROOT / "manifest.yaml").read_bytes()).hexdigest() == (
        EXPECTED_MANIFEST_SHA256
    )


def test_golden_review_provenance_mapping_versions_and_evidence_policy() -> None:
    draft, _ = inputs()
    manifest = draft.manifest
    assert manifest is not None
    assert len(manifest.normative_sources) == EXPECTED_COUNTS["sources"]
    assert all(item.verification_status.value == "VERIFIED" for item in manifest.normative_sources)
    actual_interpretations = {
        item.interpretation_id: (item.interpretation_version, item.decision_record_id)
        for item in manifest.interpretations
        if item.status.value == "APPROVED" and item.reviewed_by == EXPECTED_REVIEWER
    }
    assert actual_interpretations == EXPECTED_INTERPRETATIONS
    mapping: defaultdict[str, set[str]] = defaultdict(set)
    for compiled in draft.compiled_rules:
        mapping[compiled.interpretation_id].add(compiled.rule.id)
        assert compiled.rule.rule_version == "0.1.0"
        assert compiled.rule.requirement_evidence_policy is not None
        assert (
            tuple(
                item.key
                for item in compiled.rule.requirement_evidence_policy.allowed_qualifications
            )
            == EXPECTED_QUALIFIED_PAIRS
        )
        assert compiled.rule.normative_references
    assert {key: mapping.get(key, set()) for key in EXPECTED_INTERPRETATIONS} == (
        EXPECTED_RULE_MAPPING
    )


def test_warning_catalog_is_exact() -> None:
    draft, _ = inputs()
    assert Counter(item.issue_code for item in draft.report.issues) == EXPECTED_WARNINGS
    assert draft.report.warning_count == 2
    assert draft.report.error_count == 0


def test_boundary_is_deterministic_and_revalidates_outcome() -> None:
    first = build()
    second = build()
    assert first == second
    assert first.model_dump_json() == second.model_dump_json()
    assert CandidatePreparationOutcome.model_validate_json(first.model_dump_json()) == first


@pytest.mark.parametrize(
    ("field", "changed"),
    (
        ("candidate_id", "TEST.IT.NAT.IPERAMM2026.CANDIDATE.002"),
        ("created_at", "2026-08-17T10:00:01Z"),
        ("created_by", "TEST.OTHER.OPERATOR"),
    ),
)
def test_each_metadata_field_changes_candidate_hash(field: str, changed: str) -> None:
    baseline = build().candidate
    modified = build(**{field: changed}).candidate
    assert baseline is not None and modified is not None
    assert baseline.candidate_sha256 != modified.candidate_sha256


@pytest.mark.parametrize(
    "changes",
    (
        {"candidate_id": ""},
        {"candidate_id": "invalid/value"},
        {"candidate_id": "X" * 101},
        {"created_by": ""},
        {"created_by": "operator with spaces"},
        {"created_at": ""},
        {"created_at": "2026-08-17T10:00:00"},
        {"created_at": "2026-08-17T12:00:00+02:00"},
    ),
)
def test_invalid_metadata_fails_closed(changes: dict[str, str]) -> None:
    with pytest.raises(IperammortamentoCandidateSnapshotError) as raised:
        build(**changes)
    assert raised.value.code is CandidateSnapshotInputCode.METADATA_INVALID


def assert_preflight_blocks(
    monkeypatch,
    draft,
    documents: tuple[LoadedEditorialDocument, ...],
) -> CandidateSnapshotInputCode:
    calls = 0

    def forbidden_candidate(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise AssertionError("candidate core must not be called")

    monkeypatch.setattr(workflow, "prepare_candidate", forbidden_candidate)
    with pytest.raises(IperammortamentoCandidateSnapshotError) as raised:
        build_iperammortamento_candidate_snapshot(draft, documents, **METADATA)
    assert calls == 0
    return raised.value.code


@pytest.mark.parametrize("field", ("pack_id", "pack_version"))
def test_report_manifest_identity_mismatch_blocks_before_candidate(monkeypatch, field: str) -> None:
    draft, documents = inputs()
    changed_report = draft.report.model_copy(update={field: "OTHER.VALUE"})
    changed = draft.model_copy(update={"report": changed_report})
    assert assert_preflight_blocks(monkeypatch, changed, documents) is (
        CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH
    )


def test_non_verified_source_blocks_before_candidate(monkeypatch) -> None:
    draft, documents = inputs()
    assert draft.manifest is not None
    first = draft.manifest.normative_sources[0].model_copy(
        update={"verification_status": SourceVerificationStatus.PENDING}
    )
    manifest = draft.manifest.model_copy(
        update={"normative_sources": (first, *draft.manifest.normative_sources[1:])}
    )
    changed = draft.model_copy(update={"manifest": manifest})
    assert assert_preflight_blocks(monkeypatch, changed, documents) is (
        CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH
    )


def test_changed_reviewer_blocks_before_candidate(monkeypatch) -> None:
    draft, documents = inputs()
    assert draft.manifest is not None
    first = draft.manifest.interpretations[0].model_copy(update={"reviewed_by": "OTHER_REVIEWER"})
    manifest = draft.manifest.model_copy(
        update={"interpretations": (first, *draft.manifest.interpretations[1:])}
    )
    changed = draft.model_copy(update={"manifest": manifest})
    assert assert_preflight_blocks(monkeypatch, changed, documents) is (
        CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH
    )


@pytest.mark.parametrize("interpretation_id", tuple(EXPECTED_INTERPRETATIONS))
def test_each_changed_decision_record_blocks_before_candidate(
    monkeypatch, interpretation_id: str
) -> None:
    draft, documents = inputs()
    assert draft.manifest is not None
    interpretations = tuple(
        item.model_copy(update={"decision_record_id": "0" * 64})
        if item.interpretation_id == interpretation_id
        else item
        for item in draft.manifest.interpretations
    )
    changed = draft.model_copy(
        update={"manifest": draft.manifest.model_copy(update={"interpretations": interpretations})}
    )
    assert assert_preflight_blocks(monkeypatch, changed, documents) is (
        CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH
    )


@pytest.mark.parametrize("interpretation_id", tuple(EXPECTED_INTERPRETATIONS))
def test_each_changed_interpretation_version_blocks_before_candidate(
    monkeypatch, interpretation_id: str
) -> None:
    draft, documents = inputs()
    assert draft.manifest is not None
    interpretations = tuple(
        item.model_copy(update={"interpretation_version": "9.9.9"})
        if item.interpretation_id == interpretation_id
        else item
        for item in draft.manifest.interpretations
    )
    changed = draft.model_copy(
        update={"manifest": draft.manifest.model_copy(update={"interpretations": interpretations})}
    )
    assert assert_preflight_blocks(monkeypatch, changed, documents) is (
        CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH
    )


@pytest.mark.parametrize("pair_index", range(3))
def test_each_changed_evidence_pair_blocks_before_candidate(monkeypatch, pair_index: int) -> None:
    draft, documents = inputs()
    compiled = draft.compiled_rules[0]
    policy = compiled.rule.requirement_evidence_policy
    assert policy is not None
    qualifications = list(policy.allowed_qualifications)
    qualifications[pair_index] = qualifications[pair_index].model_copy(
        update={"extraction_method": ExtractionMethod.DOCUMENT_EXTRACTED}
    )
    changed_policy = type(policy)(allowed_qualifications=tuple(qualifications))
    changed_rule = compiled.rule.model_copy(update={"requirement_evidence_policy": changed_policy})
    changed_compiled = compiled.model_copy(update={"rule": changed_rule})
    changed = draft.model_copy(
        update={"compiled_rules": (changed_compiled, *draft.compiled_rules[1:])}
    )
    assert assert_preflight_blocks(monkeypatch, changed, documents) is (
        CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH
    )


def replace_document(
    documents: tuple[LoadedEditorialDocument, ...],
    target_file: str,
    **changes: object,
) -> tuple[LoadedEditorialDocument, ...]:
    return tuple(
        LoadedEditorialDocument(
            source_file=str(changes.get("source_file", item.source_file)),
            content=changes.get("content", item.content),  # type: ignore[arg-type]
            source_sha256=str(changes.get("source_sha256", item.source_sha256)),
        )
        if item.source_file == target_file
        else item
        for item in documents
    )


def test_hash_tampering_fails_closed() -> None:
    draft, documents = inputs()
    tampered = replace_document(documents, "manifest.yaml", source_sha256="0" * 64)
    with pytest.raises(IperammortamentoCandidateSnapshotError) as raised:
        build_iperammortamento_candidate_snapshot(draft, tampered, **METADATA)
    assert raised.value.code is CandidateSnapshotInputCode.DOCUMENT_CATALOG_INCOHERENT


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("pack_id", "IT.NAT.OTHER"),
        ("pack_version", "9.9.9"),
        ("measure_id", "IT.NAT.OTHER"),
        ("measure_version", "OTHER_BASELINE"),
    ),
)
def test_identity_and_version_tampering_fails_closed(field: str, value: str) -> None:
    draft, documents = inputs()
    assert draft.manifest is not None
    changed_manifest = draft.manifest.model_copy(update={field: value})
    changed = draft.model_copy(update={"manifest": changed_manifest})
    with pytest.raises(IperammortamentoCandidateSnapshotError) as raised:
        build_iperammortamento_candidate_snapshot(changed, documents, **METADATA)
    assert raised.value.code is CandidateSnapshotInputCode.SCOPE_MISMATCH


def test_mapping_tampering_blocks_before_candidate(monkeypatch) -> None:
    draft, documents = inputs()
    first = draft.compiled_rules[0]
    changed_first = first.model_copy(
        update={"interpretation_id": "IT.NAT.IPERAMM2026.INT.SUBJ.002"}
    )
    changed = draft.model_copy(
        update={"compiled_rules": (changed_first, *draft.compiled_rules[1:])}
    )
    assert assert_preflight_blocks(monkeypatch, changed, documents) is (
        CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH
    )


@pytest.mark.parametrize(
    "field",
    (
        "normative_sources",
        "interpretations",
        "rule_files",
        "test_vector_files",
        "compiled_rules",
        "artifact_digests",
    ),
)
def test_each_golden_count_tampering_blocks_before_candidate(monkeypatch, field: str) -> None:
    draft, documents = inputs()
    assert draft.manifest is not None
    if field == "compiled_rules":
        changed = draft.model_copy(update={field: (*draft.compiled_rules, draft.compiled_rules[0])})
    elif field == "artifact_digests":
        changed_report = draft.report.model_copy(update={field: draft.report.artifact_digests[:-1]})
        changed = draft.model_copy(update={"report": changed_report})
    else:
        values = getattr(draft.manifest, field)
        changed_manifest = draft.manifest.model_copy(update={field: (*values, values[0])})
        changed = draft.model_copy(update={"manifest": changed_manifest})
    assert assert_preflight_blocks(monkeypatch, changed, documents) is (
        CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH
    )


def test_missing_warning_blocks_before_candidate(monkeypatch) -> None:
    draft, documents = inputs()
    report = draft.report
    missing_report = report.model_copy(update={"issues": report.issues[:-1], "warning_count": 1})
    assert Counter(item.issue_code for item in missing_report.issues) != EXPECTED_WARNINGS
    changed = draft.model_copy(update={"report": missing_report})
    assert assert_preflight_blocks(monkeypatch, changed, documents) is (
        CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH
    )


def test_additional_warning_blocks_before_candidate(monkeypatch) -> None:
    draft, documents = inputs()
    report = draft.report
    extra_issue = report.issues[-1].model_copy(update={"issue_code": IssueCode.YAML_MALFORMED})
    extra_report = report.model_copy(
        update={"issues": (*report.issues, extra_issue), "warning_count": 3}
    )
    assert Counter(item.issue_code for item in extra_report.issues) != EXPECTED_WARNINGS
    changed = draft.model_copy(update={"report": extra_report})
    assert assert_preflight_blocks(monkeypatch, changed, documents) is (
        CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH
    )


def test_missing_added_and_renamed_document_fail_closed() -> None:
    draft, documents = inputs()
    variants = (
        documents[:-1],
        (*documents, documents[-1]),
        replace_document(documents, "manifest.yaml", source_file="renamed.yaml"),
    )
    for variant in variants:
        with pytest.raises(IperammortamentoCandidateSnapshotError) as raised:
            build_iperammortamento_candidate_snapshot(draft, variant, **METADATA)
        assert raised.value.code is CandidateSnapshotInputCode.DOCUMENT_CATALOG_INCOHERENT


def test_candidate_core_is_called_once_and_runner_is_never_called(monkeypatch) -> None:
    calls = {"candidate": 0, "runner": 0}
    real_prepare = workflow.prepare_candidate

    def counted_prepare(*args, **kwargs):
        calls["candidate"] += 1
        return real_prepare(*args, **kwargs)

    def forbidden_runner(*args, **kwargs):
        calls["runner"] += 1
        raise AssertionError("runner must not be called")

    import app.rule_packs.runner as runner_module

    monkeypatch.setattr(workflow, "prepare_candidate", counted_prepare)
    monkeypatch.setattr(runner_module, "run_candidate_tests", forbidden_runner)
    build()
    assert calls == {"candidate": 1, "runner": 0}


def test_incoherent_candidate_target_is_rejected(monkeypatch) -> None:
    draft, documents = inputs()
    real_prepare = workflow.prepare_candidate

    def tampered_prepare(*args, **kwargs):
        outcome = real_prepare(*args, **kwargs)
        assert outcome.candidate is not None
        suite = outcome.candidate.test_suites[0]
        payload = suite.suite.model_dump(mode="json")
        payload["pack_id"] = "IT.NAT.OTHER"
        hostile_suite = type(suite.suite).model_construct(**payload)
        hostile_snapshot = suite.model_construct(**{**suite.__dict__, "suite": hostile_suite})
        hostile_candidate = outcome.candidate.model_construct(
            **{
                **outcome.candidate.__dict__,
                "test_suites": (hostile_snapshot, *outcome.candidate.test_suites[1:]),
            }
        )
        return CandidatePreparationOutcome.model_construct(
            report=outcome.report, candidate=hostile_candidate
        )

    monkeypatch.setattr(workflow, "prepare_candidate", tampered_prepare)
    with pytest.raises(IperammortamentoCandidateSnapshotError) as raised:
        build_iperammortamento_candidate_snapshot(draft, documents, **METADATA)
    assert raised.value.code is CandidateSnapshotInputCode.CANDIDATE_OUTCOME_INCOHERENT


def test_cli_is_byte_deterministic_and_stdout_is_clean(capsysbinary) -> None:
    assert cli_main(cli_args()) == 0
    first = capsysbinary.readouterr()
    assert first.err == b""
    assert first.out.endswith(b"\n")
    payload = json.loads(first.out)
    assert payload["candidate"]["status"] == "READY_FOR_TEST"

    assert cli_main(cli_args()) == 0
    second = capsysbinary.readouterr()
    assert second.err == b""
    assert second.out == first.out


def test_cli_runs_as_real_module_subprocess() -> None:
    environment = dict(os.environ)
    api_root = str(REPOSITORY_ROOT / "apps" / "api")
    environment["PYTHONPATH"] = os.pathsep.join(
        item for item in (api_root, environment.get("PYTHONPATH", "")) if item
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.rule_packs.iperammortamento_candidate_snapshot_cli",
            *cli_args(),
        ],
        cwd=REPOSITORY_ROOT,
        env=environment,
        capture_output=True,
        check=False,
        timeout=60,
    )
    assert completed.returncode == 0
    assert completed.stderr == b""
    payload = json.loads(completed.stdout)
    assert payload["candidate"]["status"] == "READY_FOR_TEST"
    assert completed.stdout.endswith(b"\n")


@pytest.mark.parametrize("mutation", ("orphan", "modified", "removed"))
def test_cli_double_observation_blocks_real_filesystem_change(
    tmp_path: Path, monkeypatch, capsysbinary, mutation: str
) -> None:
    copied_root = tmp_path / "pack"
    shutil.copytree(PACK_ROOT, copied_root)
    real_load = cli_module.load_declared_candidate_documents
    boundary_calls = 0

    def load_then_mutate(root, draft):
        documents = real_load(root, draft)
        if mutation == "orphan":
            (root / "orphan.txt").write_text("untrusted", encoding="utf-8")
        else:
            target = root / "rules" / "SUBJ-001.yaml"
            if mutation == "modified":
                target.write_bytes(target.read_bytes() + b"\n")
            else:
                target.unlink()
        return documents

    def forbidden_boundary(*args, **kwargs):
        nonlocal boundary_calls
        boundary_calls += 1
        raise AssertionError("candidate boundary must not be reached")

    monkeypatch.setattr(cli_module, "load_declared_candidate_documents", load_then_mutate)
    monkeypatch.setattr(cli_module, "build_iperammortamento_candidate_snapshot", forbidden_boundary)
    assert cli_module.main(cli_args(copied_root)) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (STATIC_ERROR + "\n").encode()
    assert boundary_calls == 0


class _RecordingBuffer:
    def __init__(self, mode: str) -> None:
        self.mode = mode
        self.calls = 0

    def write(self, payload: bytes) -> int:
        self.calls += 1
        if self.mode == "exception":
            raise OSError("synthetic transport failure")
        if self.mode == "short":
            return len(payload) - 1
        return len(payload)

    def flush(self) -> None:
        pass


class _BinaryStdout:
    def __init__(self, buffer: _RecordingBuffer) -> None:
        self.buffer = buffer


@pytest.mark.parametrize("mode", ("exception", "short"))
def test_stdout_transport_detects_failure_with_one_write(monkeypatch, mode: str) -> None:
    buffer = _RecordingBuffer(mode)
    monkeypatch.setattr(cli_module.sys, "stdout", _BinaryStdout(buffer))
    with pytest.raises(OSError):
        cli_module._write_stdout(b"{}\n")
    assert buffer.calls == 1


def test_main_transport_failure_reports_static_stderr_once(monkeypatch, capsysbinary) -> None:
    calls = 0

    def failing_stdout(payload: bytes) -> None:
        nonlocal calls
        calls += 1
        raise OSError("SENSITIVE path C:/customer")

    monkeypatch.setattr(cli_module, "_write_stdout", failing_stdout)
    assert cli_module.main(cli_args()) == 1
    captured = capsysbinary.readouterr()
    assert calls == 1
    assert captured.out == b""
    assert captured.err == (STATIC_ERROR + "\n").encode()
    assert b"SENSITIVE" not in captured.err


def test_main_transport_failure_tolerates_unavailable_stderr(monkeypatch) -> None:
    class UnavailableStderr:
        def write(self, value: str) -> int:
            raise OSError("stderr unavailable")

    def failing_stdout(payload: bytes) -> None:
        raise OSError("stdout unavailable")

    monkeypatch.setattr(cli_module, "_write_stdout", failing_stdout)
    monkeypatch.setattr(cli_module.sys, "stderr", UnavailableStderr())
    assert cli_module.main(cli_args()) == 1


@pytest.mark.parametrize("failure", (KeyboardInterrupt, SystemExit))
def test_main_does_not_intercept_process_control_exceptions(monkeypatch, failure) -> None:
    def interrupted_stdout(payload: bytes) -> None:
        raise failure()

    monkeypatch.setattr(cli_module, "_write_stdout", interrupted_stdout)
    with pytest.raises(failure):
        cli_module.main(cli_args())


@pytest.mark.parametrize(
    "args",
    (
        (),
        ("--pack-root", "C:/SECRET/customer", "--candidate-id", "BAD/VALUE"),
        cli_args(candidate_id=""),
        cli_args(created_at="2026-08-17T10:00:00"),
    ),
)
def test_cli_errors_are_static_and_do_not_leak_inputs(args, capsysbinary) -> None:
    assert cli_main(args) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (STATIC_ERROR + "\n").encode()
    assert b"SECRET" not in captured.err
    assert str(PACK_ROOT).encode() not in captured.err


def test_boundary_and_cli_do_not_write_pack_artifacts(capsysbinary) -> None:
    before = {
        path.relative_to(PACK_ROOT): (path.stat().st_mtime_ns, path.read_bytes())
        for path in PACK_ROOT.rglob("*")
        if path.is_file()
    }
    build()
    assert cli_main(cli_args()) == 0
    capsysbinary.readouterr()
    after = {
        path.relative_to(PACK_ROOT): (path.stat().st_mtime_ns, path.read_bytes())
        for path in PACK_ROOT.rglob("*")
        if path.is_file()
    }
    assert after == before
