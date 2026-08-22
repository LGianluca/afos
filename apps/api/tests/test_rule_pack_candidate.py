from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from rule_pack_builders import (
    approved_interpretation,
    completed_approval_record,
    completed_policy_evaluation,
    completed_publication_release,
    completed_test_report,
    prepared_candidate,
    runtime_evaluation_context,
    runtime_fact_set,
    valid_aggregate_test_suite,
    valid_publication_policy,
    valid_rule,
    valid_rule_test_case,
    valid_rule_test_suite,
    write_pack,
)

import app.api.rule_packs.release as release_module
from app.models.candidate import (
    CandidateArtifactRef,
    CandidatePreparationOutcome,
    CandidatePreparationReport,
    CandidateSuiteSnapshot,
    CandidateTestCaseRef,
    PublicationCandidate,
)
from app.api.models.rule_packs import (
    CompiledEditorialRule,
    DraftRulePackValidation,
)
from app.models.rules import BindingLevel, FactSet, LifecycleStatus, Rule
from app.api.rule_packs import (
    CandidatePreparationReasonCode,
    CandidatePreparationStatus,
    evaluate_executable_rule_pack,
    load_declared_candidate_documents,
    prepare_candidate,
    validate_draft_rule_pack,
)
from app.api.rule_packs.candidate_hashes import (
    artifact_set_sha256,
    candidate_record_sha256,
)
from app.api.rule_packs.candidate_hashes import (
    test_case_semantic_sha256 as case_semantic_sha256,
)
from app.api.rule_packs.candidate_hashes import (
    test_suite_semantic_sha256 as suite_semantic_sha256,
)
from app.api.rule_packs.loader import LoadedEditorialDocument, LoaderLimits


def encode(payload: object) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()


def ready_pack(
    root: Path,
    *,
    suites: dict[str, dict[str, object]] | None = None,
) -> tuple[Path, DraftRulePackValidation, tuple[LoadedEditorialDocument, ...]]:
    suite_payloads = suites or {"rules.yaml": valid_rule_test_suite()}
    pack = write_pack(
        root,
        manifest_changes={"interpretations": [approved_interpretation()]},
        test_vectors={name: encode(payload) for name, payload in suite_payloads.items()},
    )
    draft = validate_draft_rule_pack(pack)
    documents = load_declared_candidate_documents(pack, draft)
    return pack, draft, documents


def ready_two_rule_pack(
    root: Path,
) -> tuple[DraftRulePackValidation, tuple[LoadedEditorialDocument, ...]]:
    pack, _, _ = ready_pack(root)
    second_rule = valid_rule()
    second_rule.update(id="IT.PIE.TEST.002", title="Second synthetic rule")
    second_content = encode(second_rule)
    second_path = pack / "rules" / "RULE-002.yaml"
    second_path.write_bytes(second_content)
    manifest_path = pack / "manifest.yaml"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["rule_files"].append(
        {
            "path": "rules/RULE-002.yaml",
            "rule_id": "IT.PIE.TEST.002",
            "rule_version": "1.0.0",
            "source_sha256": hashlib.sha256(second_content).hexdigest(),
        }
    )
    manifest_path.write_bytes(encode(manifest))
    draft = validate_draft_rule_pack(pack)
    return draft, load_declared_candidate_documents(pack, draft)


def prepare_ready(
    draft: DraftRulePackValidation,
    documents: tuple[LoadedEditorialDocument, ...],
):
    return prepare_candidate(
        draft,
        documents,
        candidate_id="candidate-001",
        created_at="2026-07-31T10:00:00Z",
        created_by="owner-id",
    )


def codes(outcome) -> set[CandidatePreparationReasonCode]:
    return {item.reason_code for item in outcome.report.findings}


def rebuild_draft(draft: DraftRulePackValidation, mutate) -> DraftRulePackValidation:
    payload = draft.model_dump(mode="json")
    mutate(payload)
    return DraftRulePackValidation.model_validate_json(json.dumps(payload))


def rebuild_suite_snapshot(
    snapshot: CandidateSuiteSnapshot, payload: dict
) -> CandidateSuiteSnapshot:
    suite = type(snapshot.suite).model_validate(payload)
    case_refs = tuple(
        CandidateTestCaseRef(
            test_case_id=case.test_case_id,
            semantic_sha256=case_semantic_sha256(
                case,
                kind=snapshot.kind.value,
                pack_id=suite.pack_id,
                pack_version=suite.pack_version,
            ),
        )
        for case in suite.cases
    )
    return CandidateSuiteSnapshot(
        kind=snapshot.kind,
        source_file=snapshot.source_file,
        source_sha256=snapshot.source_sha256,
        semantic_sha256=suite_semantic_sha256(suite),
        suite=suite,
        test_cases=case_refs,
    )


def rehashed_candidate_payload(
    candidate: PublicationCandidate,
    *,
    suites: tuple[CandidateSuiteSnapshot, ...] | None = None,
    pack_id: str | None = None,
    pack_version: str | None = None,
    measure_id: str | None = None,
) -> dict[str, object]:
    candidate_suites = suites or candidate.test_suites
    suite_by_path = {item.source_file: item for item in candidate_suites}
    artifacts = tuple(
        sorted(
            [
                CandidateArtifactRef(
                    artifact_kind=item.artifact_kind,
                    source_file=item.source_file,
                    source_sha256=item.source_sha256,
                    semantic_sha256=suite_by_path[item.source_file].semantic_sha256,
                )
                if item.source_file in suite_by_path
                else item
                for item in candidate.artifacts
            ],
            key=lambda item: (item.artifact_kind.value, item.source_file),
        )
    )
    artifact_hash = artifact_set_sha256(artifacts)
    values = {
        "schema_version": candidate.schema_version,
        "candidate_contract_version": candidate.candidate_contract_version,
        "status": candidate.status,
        "candidate_id": candidate.candidate_id,
        "created_at": candidate.created_at,
        "created_by": candidate.created_by,
        "pack_id": pack_id or candidate.pack_id,
        "pack_version": pack_version or candidate.pack_version,
        "measure_id": measure_id or candidate.measure_id,
        "measure_version": candidate.measure_version,
        "draft_pack_semantic_sha256": candidate.draft_pack_semantic_sha256,
        "artifact_set_sha256_value": artifact_hash,
        "rules": candidate.rules,
        "test_suites": candidate_suites,
    }
    candidate_hash = candidate_record_sha256(**values)
    return {
        "schema_version": values["schema_version"],
        "candidate_contract_version": values["candidate_contract_version"],
        "status": values["status"],
        "candidate_id": values["candidate_id"],
        "created_at": values["created_at"],
        "created_by": values["created_by"],
        "pack_id": values["pack_id"],
        "pack_version": values["pack_version"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "draft_pack_semantic_sha256": values["draft_pack_semantic_sha256"],
        "artifact_set_sha256": artifact_hash,
        "rules": values["rules"],
        "test_suites": values["test_suites"],
        "artifacts": artifacts,
        "candidate_sha256": candidate_hash,
    }


def test_prepares_non_executable_hash_bound_candidate(tmp_path: Path) -> None:
    _, draft, documents = ready_pack(tmp_path / "pack")
    outcome = prepare_ready(draft, documents)
    assert outcome.report.status is CandidatePreparationStatus.READY
    assert outcome.candidate is not None
    candidate = outcome.candidate
    assert candidate.status == "READY_FOR_TEST"
    assert candidate.measure_id == draft.manifest.measure_id  # type: ignore[union-attr]
    assert candidate.measure_version == draft.manifest.measure_version  # type: ignore[union-attr]
    assert candidate.rules
    assert all(
        item.rule.lifecycle_status is LifecycleStatus.DRAFT
        and item.rule.binding_level is BindingLevel.UNVALIDATED
        and not item.rule.is_executable
        for item in candidate.rules
    )
    assert candidate.candidate_sha256 == (
        "2be65527df95479b35a207d96782018de846f7b33f22a9c532e568c5a02ff0d5"
    )


def test_supports_optional_aggregate_suite(tmp_path: Path) -> None:
    suites = {
        "rules.yaml": valid_rule_test_suite(),
        "aggregate.yaml": valid_aggregate_test_suite(),
    }
    _, draft, documents = ready_pack(tmp_path / "pack", suites=suites)
    outcome = prepare_ready(draft, documents)
    assert outcome.report.status is CandidatePreparationStatus.READY
    assert len(outcome.candidate.test_suites) == 2  # type: ignore[union-attr]


def test_revalidates_draft_through_json_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, draft, documents = ready_pack(tmp_path / "pack")

    def forbidden_python_dump(*args, **kwargs):
        raise AssertionError("python dump must not be the revalidation boundary")

    monkeypatch.setattr(DraftRulePackValidation, "model_dump", forbidden_python_dump)
    assert prepare_ready(draft, documents).report.status is CandidatePreparationStatus.READY


def test_model_construct_draft_cannot_cross_boundary(tmp_path: Path) -> None:
    _, draft, documents = ready_pack(tmp_path / "pack")
    compiled = draft.compiled_rules[0]
    invalid_rule = Rule.model_construct(
        **{
            **compiled.rule.__dict__,
            "lifecycle_status": LifecycleStatus.APPROVED,
            "binding_level": BindingLevel.VALIDATED,
        }
    )
    invalid_compiled = CompiledEditorialRule.model_construct(
        **{**compiled.__dict__, "rule": invalid_rule}
    )
    invalid_draft = DraftRulePackValidation.model_construct(
        report=draft.report,
        manifest=draft.manifest,
        compiled_rules=(invalid_compiled,),
    )
    outcome = prepare_ready(invalid_draft, documents)
    assert outcome.report.status is CandidatePreparationStatus.BLOCKED
    assert CandidatePreparationReasonCode.INPUT_MODEL_INCOHERENT in codes(outcome)


def test_compiled_rule_missing_source_path_is_blocked_without_leak(tmp_path: Path) -> None:
    _, draft, documents = ready_pack(tmp_path / "pack")
    hostile_path = "rules/MISSING.yaml"
    changed = rebuild_draft(
        draft,
        lambda payload: payload["compiled_rules"][0].update(source_file=hostile_path),
    )
    outcome = prepare_ready(changed, documents)
    assert outcome.report.status is CandidatePreparationStatus.BLOCKED
    assert CandidatePreparationReasonCode.RULE_DECLARATION_MISMATCH in codes(outcome)
    assert CandidatePreparationReasonCode.ARTIFACT_MISSING in codes(outcome)
    assert hostile_path not in outcome.report.model_dump_json()


def test_compiled_rule_cannot_claim_another_declared_source(tmp_path: Path) -> None:
    draft, documents = ready_two_rule_pack(tmp_path / "pack")

    def swap_source(payload) -> None:
        payload["compiled_rules"][0]["source_file"] = payload["compiled_rules"][1]["source_file"]

    outcome = prepare_ready(rebuild_draft(draft, swap_source), documents)
    assert outcome.report.status is CandidatePreparationStatus.BLOCKED
    assert CandidatePreparationReasonCode.RULE_DECLARATION_MISMATCH in codes(outcome)


def test_missing_compiled_artifact_digest_is_blocked(tmp_path: Path) -> None:
    _, draft, documents = ready_pack(tmp_path / "pack")

    def remove_rule_artifact(payload) -> None:
        payload["report"]["artifact_digests"] = [
            item
            for item in payload["report"]["artifact_digests"]
            if item["source_file"] != "rules/RULE-001.yaml"
        ]

    outcome = prepare_ready(rebuild_draft(draft, remove_rule_artifact), documents)
    assert outcome.report.status is CandidatePreparationStatus.BLOCKED
    assert CandidatePreparationReasonCode.ARTIFACT_MISSING in codes(outcome)


@pytest.mark.parametrize(
    ("field", "value", "reason_code"),
    (
        (
            "measure_id",
            "IT.PIE.OTHER",
            CandidatePreparationReasonCode.RULE_DECLARATION_MISMATCH,
        ),
        (
            "interpretation_id",
            "INT.MISSING.001",
            CandidatePreparationReasonCode.PROVENANCE_CHAIN_INCOMPLETE,
        ),
        (
            "interpretation_version",
            "9.9.9",
            CandidatePreparationReasonCode.PROVENANCE_CHAIN_INCOMPLETE,
        ),
    ),
)
def test_compiled_wrapper_identity_must_match_manifest(
    tmp_path: Path,
    field: str,
    value: str,
    reason_code: CandidatePreparationReasonCode,
) -> None:
    _, draft, documents = ready_pack(tmp_path / f"pack-{field}")
    changed = rebuild_draft(
        draft,
        lambda payload: payload["compiled_rules"][0].update({field: value}),
    )
    outcome = prepare_ready(changed, documents)
    assert outcome.report.status is CandidatePreparationStatus.BLOCKED
    assert reason_code in codes(outcome)


def test_loaded_document_digest_and_content_are_revalidated(tmp_path: Path) -> None:
    _, draft, documents = ready_pack(tmp_path / "pack")
    first = documents[0]
    false_digest = LoadedEditorialDocument(
        source_file=first.source_file,
        content=first.content,
        source_sha256="0" * 64,
    )
    outcome = prepare_ready(draft, (false_digest, *documents[1:]))
    assert CandidatePreparationReasonCode.ARTIFACT_SOURCE_HASH_MISMATCH in codes(outcome)

    invalid_content = LoadedEditorialDocument(
        source_file=first.source_file,
        content="not-bytes",  # type: ignore[arg-type]
        source_sha256=first.source_sha256,
    )
    outcome = prepare_ready(draft, (invalid_content, *documents[1:]))
    assert CandidatePreparationReasonCode.ARTIFACT_CONTENT_INVALID in codes(outcome)


@pytest.mark.parametrize(
    ("limit_field", "reason_code"),
    (
        ("manifest_bytes", CandidatePreparationReasonCode.ARTIFACT_SIZE_LIMIT_EXCEEDED),
        ("rule_bytes", CandidatePreparationReasonCode.ARTIFACT_SIZE_LIMIT_EXCEEDED),
        ("test_vector_bytes", CandidatePreparationReasonCode.ARTIFACT_SIZE_LIMIT_EXCEEDED),
        ("pack_bytes", CandidatePreparationReasonCode.ARTIFACT_PACK_SIZE_LIMIT_EXCEEDED),
        ("max_files", CandidatePreparationReasonCode.ARTIFACT_COUNT_LIMIT_EXCEEDED),
    ),
)
def test_prepare_candidate_reapplies_document_limits(
    tmp_path: Path,
    limit_field: str,
    reason_code: CandidatePreparationReasonCode,
) -> None:
    _, draft, documents = ready_pack(tmp_path / f"pack-{limit_field}")
    limits = LoaderLimits(**{limit_field: 1})
    outcome = prepare_candidate(
        draft,
        documents,
        candidate_id="candidate-001",
        created_at="2026-07-31T10:00:00Z",
        created_by="owner-id",
        limits=limits,
    )
    assert outcome.report.status is CandidatePreparationStatus.BLOCKED
    assert reason_code in codes(outcome)


@pytest.mark.parametrize("path", ("../manifest.yaml", "C:/manifest.yaml", "/manifest.yaml"))
def test_loaded_document_rejects_unsafe_path_without_leak(tmp_path: Path, path: str) -> None:
    _, draft, documents = ready_pack(tmp_path / "pack")
    first = documents[0]
    unsafe = LoadedEditorialDocument(
        source_file=path,
        content=first.content,
        source_sha256=first.source_sha256,
    )
    outcome = prepare_ready(draft, (unsafe, *documents[1:]))
    assert CandidatePreparationReasonCode.ARTIFACT_PATH_INVALID in codes(outcome)
    serialized = outcome.report.model_dump_json()
    assert path not in serialized
    assert str(tmp_path) not in serialized


def test_rejects_duplicate_collision_extra_and_missing_documents(tmp_path: Path) -> None:
    _, draft, documents = ready_pack(tmp_path / "pack")
    duplicate = prepare_ready(draft, (*documents, documents[-1]))
    assert CandidatePreparationReasonCode.ARTIFACT_DUPLICATE in codes(duplicate)

    collision = LoadedEditorialDocument(
        source_file="tests/"
        + documents[-1].source_file.removeprefix("tests/").removesuffix(".yaml").upper()
        + ".yaml",
        content=documents[-1].content,
        source_sha256=documents[-1].source_sha256,
    )
    collided = prepare_ready(draft, (*documents, collision))
    assert CandidatePreparationReasonCode.ARTIFACT_PATH_COLLISION in codes(collided)

    extra = LoadedEditorialDocument(
        source_file="tests/extra.yaml",
        content=b"value: extra\n",
        source_sha256="f" * 64,
    )
    extra_outcome = prepare_ready(draft, (*documents, extra))
    assert CandidatePreparationReasonCode.ARTIFACT_UNDECLARED in codes(extra_outcome)

    missing = prepare_ready(draft, documents[:-1])
    assert CandidatePreparationReasonCode.ARTIFACT_MISSING in codes(missing)


def test_rejects_pending_test_hash_and_unsafe_yaml(tmp_path: Path) -> None:
    pack, _, _ = ready_pack(tmp_path / "pending")
    manifest_path = pack / "manifest.yaml"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["test_vector_files"][0]["source_sha256"] = "PENDING"
    manifest_path.write_bytes(encode(manifest))
    draft = validate_draft_rule_pack(pack)
    documents = load_declared_candidate_documents(pack, draft)
    pending = prepare_ready(draft, documents)
    assert CandidatePreparationReasonCode.ARTIFACT_SOURCE_HASH_PENDING in codes(pending)

    unsafe_pack = write_pack(
        tmp_path / "unsafe",
        manifest_changes={"interpretations": [approved_interpretation()]},
        test_vectors={"unsafe.yaml": b"value: !!python/object:builtins.object {}\n"},
    )
    unsafe_draft = validate_draft_rule_pack(unsafe_pack)
    unsafe_docs = load_declared_candidate_documents(unsafe_pack, unsafe_draft)
    unsafe = prepare_ready(unsafe_draft, unsafe_docs)
    assert CandidatePreparationReasonCode.TEST_FILE_UNSAFE in codes(unsafe)


@pytest.mark.parametrize(
    ("schema_version", "reason_code"),
    (
        ([], CandidatePreparationReasonCode.TEST_SCHEMA_INVALID),
        ({}, CandidatePreparationReasonCode.TEST_SCHEMA_INVALID),
        (1, CandidatePreparationReasonCode.TEST_SCHEMA_INVALID),
        (True, CandidatePreparationReasonCode.TEST_SCHEMA_INVALID),
        (None, CandidatePreparationReasonCode.TEST_SCHEMA_INVALID),
        ("afos.unknown/v0", CandidatePreparationReasonCode.TEST_SCHEMA_UNSUPPORTED),
    ),
)
def test_schema_version_values_fail_closed_without_exception(
    tmp_path: Path,
    schema_version: object,
    reason_code: CandidatePreparationReasonCode,
) -> None:
    suite = valid_rule_test_suite()
    suite["schema_version"] = schema_version
    _, draft, documents = ready_pack(
        tmp_path / f"schema-{reason_code.value}-{type(schema_version).__name__}",
        suites={"rules.yaml": suite},
    )
    outcome = prepare_ready(draft, documents)
    assert outcome.report.status is CandidatePreparationStatus.BLOCKED
    assert reason_code in codes(outcome)


def test_rejects_missing_rule_suite_target_and_incoherent_expected(tmp_path: Path) -> None:
    _, draft, documents = ready_pack(
        tmp_path / "aggregate-only",
        suites={"aggregate.yaml": valid_aggregate_test_suite()},
    )
    assert CandidatePreparationReasonCode.RULE_TEST_SUITE_MISSING in codes(
        prepare_ready(draft, documents)
    )

    target_suite = valid_rule_test_suite()
    target_suite["cases"][0]["rule_id"] = "IT.PIE.MISSING.001"  # type: ignore[index]
    _, draft, documents = ready_pack(
        tmp_path / "missing-target", suites={"rules.yaml": target_suite}
    )
    assert CandidatePreparationReasonCode.TEST_TARGET_NOT_FOUND in codes(
        prepare_ready(draft, documents)
    )

    expected_suite = valid_rule_test_suite()
    expected_suite["cases"][0]["expected_result"]["rule_id"] = "IT.PIE.OTHER.001"  # type: ignore[index]
    _, draft, documents = ready_pack(
        tmp_path / "bad-expected", suites={"rules.yaml": expected_suite}
    )
    assert CandidatePreparationReasonCode.EXPECTED_RESULT_INCOHERENT in codes(
        prepare_ready(draft, documents)
    )

    cross_pack_suite = valid_rule_test_suite()
    cross_pack_suite["pack_id"] = "OTHER.PACK"
    _, draft, documents = ready_pack(
        tmp_path / "cross-pack", suites={"rules.yaml": cross_pack_suite}
    )
    assert CandidatePreparationReasonCode.TEST_SCHEMA_INVALID in codes(
        prepare_ready(draft, documents)
    )


def test_rejects_duplicate_suite_case_and_renamed_semantic_copy(tmp_path: Path) -> None:
    first = valid_rule_test_suite()
    second = copy.deepcopy(first)
    second["suite_id"] = "other-suite"
    _, draft, documents = ready_pack(
        tmp_path / "duplicate-case",
        suites={"one.yaml": first, "two.yaml": second},
    )
    outcome = prepare_ready(draft, documents)
    assert CandidatePreparationReasonCode.DUPLICATE_TEST_CASE_ID in codes(outcome)
    assert CandidatePreparationReasonCode.DUPLICATE_TEST_CASE_SEMANTICS in codes(outcome)

    renamed = copy.deepcopy(first)
    renamed["suite_id"] = "renamed-suite"
    renamed["cases"][0]["test_case_id"] = "renamed-case"  # type: ignore[index]
    renamed["cases"][0]["evaluation_context"]["evaluation_id"] = "renamed-case"  # type: ignore[index]
    renamed["cases"][0]["expected_result"]["evaluation_id"] = "renamed-case"  # type: ignore[index]
    _, draft, documents = ready_pack(
        tmp_path / "renamed-case",
        suites={"one.yaml": first, "two.yaml": renamed},
    )
    assert CandidatePreparationReasonCode.DUPLICATE_TEST_CASE_SEMANTICS in codes(
        prepare_ready(draft, documents)
    )


def test_disallowed_draft_warning_blocks_candidate(tmp_path: Path) -> None:
    pack = write_pack(
        tmp_path / "pack",
        test_vectors={"rules.yaml": encode(valid_rule_test_suite())},
    )
    draft = validate_draft_rule_pack(pack)
    documents = load_declared_candidate_documents(pack, draft)
    outcome = prepare_ready(draft, documents)
    assert CandidatePreparationReasonCode.UNRESOLVED_DRAFT_WARNING in codes(outcome)


def test_manual_report_outcome_and_candidate_contradictions_are_rejected(
    tmp_path: Path,
) -> None:
    _, draft, documents = ready_pack(tmp_path / "pack")
    ready = prepare_ready(draft, documents)
    assert ready.candidate is not None
    candidate_payload = ready.candidate.model_dump()
    candidate_payload["candidate_sha256"] = "0" * 64
    with pytest.raises(ValidationError, match="candidate hash mismatch"):
        PublicationCandidate.model_validate(candidate_payload)

    blocked_report = CandidatePreparationReport.model_construct(
        status=CandidatePreparationStatus.BLOCKED,
        error_count=1,
        info_count=0,
        findings=(),
    )
    with pytest.raises(ValidationError):
        CandidatePreparationOutcome(
            report=blocked_report,
            candidate=ready.candidate,
        )


@pytest.mark.parametrize(
    "attack",
    (
        "suite-pack",
        "suite-version",
        "target-id",
        "target-version",
        "expected-rule",
        "expected-as-of",
        "expected-operand",
        "normative-reference",
        "missing-evidence",
    ),
)
def test_hash_coherent_candidate_rejects_cross_snapshot_rule_attacks(
    tmp_path: Path, attack: str
) -> None:
    _, draft, documents = ready_pack(tmp_path / f"pack-{attack}")
    candidate = prepare_ready(draft, documents).candidate
    assert candidate is not None
    original = candidate.test_suites[0]
    suite = original.suite.model_dump(mode="json")
    case = suite["cases"][0]
    if attack == "suite-pack":
        suite["pack_id"] = "OTHER.PACK"
    elif attack == "suite-version":
        suite["pack_version"] = "9.9.9"
    elif attack == "target-id":
        case["rule_id"] = "IT.PIE.MISSING.001"
    elif attack == "target-version":
        case["rule_version"] = "9.9.9"
        case["expected_result"]["rule_version"] = "9.9.9"
    elif attack == "expected-rule":
        case["expected_result"]["rule_id"] = "IT.PIE.OTHER.001"
    elif attack == "expected-as-of":
        case["expected_result"]["as_of"] = "2026-07-30"
    elif attack == "expected-operand":
        case["expected_result"]["expected"]["value"] = "IT-99"
    elif attack == "normative-reference":
        case["expected_result"]["normative_references"][0]["locator"] = "article 2"
    else:
        case["expected_result"]["used_evidence_ids"] = ["missing-evidence"]
    changed = rebuild_suite_snapshot(original, suite)
    payload = rehashed_candidate_payload(candidate, suites=(changed,))
    with pytest.raises(ValidationError, match="cross-snapshot"):
        PublicationCandidate.model_validate(payload)


def test_hash_coherent_candidate_rejects_incomplete_aggregate_rule_set(
    tmp_path: Path,
) -> None:
    suites = {
        "rules.yaml": valid_rule_test_suite(),
        "aggregate.yaml": valid_aggregate_test_suite(),
    }
    _, draft, documents = ready_pack(tmp_path / "pack", suites=suites)
    candidate = prepare_ready(draft, documents).candidate
    assert candidate is not None
    aggregate = next(item for item in candidate.test_suites if item.kind.value == "AGGREGATE")
    payload = aggregate.suite.model_dump(mode="json")
    expected = payload["cases"][0]["expected_result"]
    expected["total_rules"] = 0
    expected["counts"]["passed"] = 0
    expected["evaluated_rule_ids"] = []
    expected["applicable_rule_ids"] = []
    changed = rebuild_suite_snapshot(aggregate, payload)
    candidate_suites = tuple(
        changed if item is aggregate else item for item in candidate.test_suites
    )
    with pytest.raises(ValidationError, match="cross-snapshot"):
        PublicationCandidate.model_validate(
            rehashed_candidate_payload(candidate, suites=candidate_suites)
        )


def test_hash_coherent_candidate_rejects_measure_mismatch(tmp_path: Path) -> None:
    _, draft, documents = ready_pack(tmp_path / "pack")
    candidate = prepare_ready(draft, documents).candidate
    assert candidate is not None
    with pytest.raises(ValidationError, match="cross-snapshot"):
        PublicationCandidate.model_validate(
            rehashed_candidate_payload(candidate, measure_id="IT.PIE.OTHER")
        )


@pytest.mark.parametrize("field", ("candidate_id", "pack_id", "pack_version"))
def test_ready_report_requires_complete_identity(tmp_path: Path, field: str) -> None:
    _, draft, documents = ready_pack(tmp_path / f"pack-null-{field}")
    report = prepare_ready(draft, documents).report
    payload = report.model_dump(mode="json")
    payload[field] = None
    with pytest.raises(ValidationError, match="requires candidate and pack identity"):
        CandidatePreparationReport.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("candidate_id", "candidate-other"),
        ("pack_id", "OTHER.PACK"),
        ("pack_version", "9.9.9"),
    ),
)
def test_ready_outcome_requires_report_candidate_identity_match(
    tmp_path: Path, field: str, value: str
) -> None:
    _, draft, documents = ready_pack(tmp_path / f"pack-mismatch-{field}")
    ready = prepare_ready(draft, documents)
    assert ready.candidate is not None
    payload = ready.report.model_dump(mode="json")
    payload[field] = value
    report = CandidatePreparationReport.model_validate_json(json.dumps(payload))
    with pytest.raises(ValidationError, match="identity must match"):
        CandidatePreparationOutcome(report=report, candidate=ready.candidate)


def test_candidate_and_models_are_immutable(tmp_path: Path) -> None:
    _, draft, documents = ready_pack(tmp_path / "pack")
    candidate = prepare_ready(draft, documents).candidate
    assert candidate is not None
    with pytest.raises(ValidationError):
        candidate.candidate_id = "changed"  # type: ignore[misc]


def test_case_order_changes_source_artifact_and_candidate_hash_only(tmp_path: Path) -> None:
    cases = [
        valid_rule_test_case("case-b", evidence_id="ev-b"),
        valid_rule_test_case("case-a", evidence_id="ev-a"),
    ]
    first_suite = valid_rule_test_suite(cases)
    second_suite = valid_rule_test_suite(list(reversed(copy.deepcopy(cases))))
    _, first_draft, first_docs = ready_pack(tmp_path / "first", suites={"rules.yaml": first_suite})
    _, second_draft, second_docs = ready_pack(
        tmp_path / "second", suites={"rules.yaml": second_suite}
    )
    first = prepare_ready(first_draft, first_docs).candidate
    second = prepare_ready(second_draft, second_docs).candidate
    assert first is not None and second is not None
    assert first.test_suites[0].semantic_sha256 == second.test_suites[0].semantic_sha256
    assert first.test_suites[0].source_sha256 != second.test_suites[0].source_sha256
    assert first.artifact_set_sha256 != second.artifact_set_sha256
    assert first.candidate_sha256 != second.candidate_sha256


@pytest.mark.parametrize(("count", "ready"), ((1_000, True), (1_001, False)))
def test_candidate_global_case_limit(tmp_path: Path, count: int, ready: bool) -> None:
    suites: dict[str, dict[str, object]] = {}
    remaining = count
    suite_index = 0
    case_index = 0
    while remaining:
        size = min(64, remaining)
        cases = []
        for _ in range(size):
            cases.append(
                valid_rule_test_case(f"case-{case_index:04}", evidence_id=f"ev-{case_index:04}")
            )
            case_index += 1
        suite = valid_rule_test_suite(cases)
        suite["suite_id"] = f"suite-{suite_index:03}"
        suites[f"suite-{suite_index:03}.yaml"] = suite
        suite_index += 1
        remaining -= size
    _, draft, documents = ready_pack(tmp_path / f"pack-{count}", suites=suites)
    outcome = prepare_ready(draft, documents)
    assert (outcome.report.status is CandidatePreparationStatus.READY) is ready
    if not ready:
        assert CandidatePreparationReasonCode.CANDIDATE_CASE_LIMIT_EXCEEDED in codes(outcome)


QUALIFIED_HUMAN_DECLARATION_POLICY = {
    "allowed_qualifications": [
        {
            "source_type": "HUMAN_DECLARATION",
            "extraction_method": "HUMAN_DECLARED",
        }
    ]
}
QUALIFIED_DOCUMENT_POLICY = {
    "allowed_qualifications": [{"source_type": "DOCUMENT", "extraction_method": "HUMAN_VERIFIED"}]
}


def test_candidate_snapshot_preserves_each_policy_and_changes_hash(tmp_path: Path) -> None:
    baseline = prepared_candidate(tmp_path / "baseline")
    requirement = prepared_candidate(
        tmp_path / "requirement",
        rule_changes={"requirement_evidence_policy": QUALIFIED_HUMAN_DECLARATION_POLICY},
    )
    applicability = prepared_candidate(
        tmp_path / "applicability",
        rule_changes={
            "applicability": {
                "mode": "predicate",
                "fact_path": "operating_unit.region_code",
                "operator": "equals",
                "expected": {"type": "string", "value": "IT-21"},
            },
            "applicability_evidence_policy": QUALIFIED_HUMAN_DECLARATION_POLICY,
        },
    )
    assert requirement.rules[0].rule.requirement_evidence_policy is not None
    assert applicability.rules[0].rule.applicability_evidence_policy is not None
    assert PublicationCandidate.model_validate_json(requirement.model_dump_json()) == requirement
    assert (
        len(
            {
                baseline.candidate_sha256,
                requirement.candidate_sha256,
                applicability.candidate_sha256,
            }
        )
        == 3
    )


def _document_qualified_suite() -> dict[str, object]:
    suite = valid_rule_test_suite()
    case = suite["cases"][0]  # type: ignore[index]
    evidence = case["facts"]["facts"][0]["observations"][0]["evidence"]  # type: ignore[index]
    evidence.update(  # type: ignore[union-attr]
        source_type="DOCUMENT",
        document_id="document-001",
        document_version="v1",
        page=1,
        extraction_method="HUMAN_VERIFIED",
    )
    applicability_fact = json.loads(json.dumps(case["facts"]["facts"][0]))  # type: ignore[index]
    applicability_fact["path"] = "company.active"
    applicability_fact["observations"][0]["value"] = {"type": "boolean", "value": True}
    applicability_fact["observations"][0]["evidence"]["evidence_id"] = "ev-app-001"
    case["facts"]["facts"].append(applicability_fact)  # type: ignore[index]
    expected = case["expected_result"]  # type: ignore[index]
    expected["applicability_evidence_ids"] = ["ev-app-001"]  # type: ignore[index]
    expected["used_evidence_ids"] = ["ev-001", "ev-app-001"]  # type: ignore[index]
    return suite


def _released_policy_pack(
    tmp_path: Path,
    *,
    requirement_policy: dict[str, object] = QUALIFIED_DOCUMENT_POLICY,
):
    tmp_path.mkdir(parents=True, exist_ok=True)
    candidate = prepared_candidate(
        tmp_path / "qualified",
        suites={"rules.yaml": _document_qualified_suite()},
        rule_changes={
            "applicability": {
                "mode": "predicate",
                "fact_path": "company.active",
                "operator": "equals",
                "expected": {"type": "boolean", "value": True},
            },
            "requirement_evidence_policy": requirement_policy,
            "applicability_evidence_policy": QUALIFIED_DOCUMENT_POLICY,
        },
    )
    report = completed_test_report(candidate)
    publication_policy = valid_publication_policy()
    evaluation = completed_policy_evaluation(candidate, report, publication_policy)
    approval = completed_approval_record(candidate, report, publication_policy, evaluation)
    outcome = completed_publication_release(
        candidate, report, publication_policy, evaluation, approval
    )
    assert outcome.rule_pack_release is not None
    assert outcome.executable_rule_pack is not None
    return candidate, outcome


def test_release_and_executable_hashes_are_policy_sensitive_end_to_end(
    tmp_path: Path,
) -> None:
    first_policy: dict[str, object] = {
        "allowed_qualifications": [
            {
                "source_type": "DOCUMENT",
                "extraction_method": "HUMAN_VERIFIED",
            },
            {
                "source_type": "OFFICIAL_REGISTRY",
                "extraction_method": "REGISTRY_IMPORTED",
            },
        ]
    }
    changed_policy = copy.deepcopy(first_policy)
    changed_policy["allowed_qualifications"][1] = {  # type: ignore[index]
        "source_type": "HUMAN_DECLARATION",
        "extraction_method": "HUMAN_DECLARED",
    }
    first_candidate, first = _released_policy_pack(
        tmp_path / "first", requirement_policy=first_policy
    )
    changed_candidate, changed = _released_policy_pack(
        tmp_path / "changed", requirement_policy=changed_policy
    )
    first_release = first.rule_pack_release
    changed_release = changed.rule_pack_release
    first_pack = first.executable_rule_pack
    changed_pack = changed.executable_rule_pack
    assert all(
        item is not None
        for item in (
            first_release,
            changed_release,
            first_pack,
            changed_pack,
        )
    )
    assert first_candidate.candidate_sha256 != changed_candidate.candidate_sha256
    assert first_release.release_sha256 != changed_release.release_sha256  # type: ignore[union-attr]
    assert first_pack.entries[0].executable_rule_sha256 != (  # type: ignore[union-attr]
        changed_pack.entries[0].executable_rule_sha256  # type: ignore[union-attr]
    )
    assert first_pack.executable_rule_pack_sha256 != (  # type: ignore[union-attr]
        changed_pack.executable_rule_pack_sha256  # type: ignore[union-attr]
    )


def test_promotion_release_and_executable_entry_preserve_all_rule_fields(
    tmp_path: Path,
) -> None:
    candidate, outcome = _released_policy_pack(tmp_path)
    runtime_rule = outcome.executable_rule_pack.entries[0].rule  # type: ignore[union-attr]
    source = candidate.rules[0].rule.model_dump(mode="json")
    promoted = runtime_rule.model_dump(mode="json")
    promoted["lifecycle_status"] = source["lifecycle_status"]
    promoted["binding_level"] = source["binding_level"]
    assert promoted == source
    assert runtime_rule.requirement_evidence_policy is not None
    assert runtime_rule.applicability_evidence_policy is not None
    assert outcome.rule_pack_release.executable_catalog_sha256 == (  # type: ignore[union-attr]
        outcome.executable_rule_pack.executable_catalog_sha256  # type: ignore[union-attr]
    )


@pytest.mark.parametrize("tamper", ["added", "removed", "modified", "swapped"])
def test_promotion_rejects_any_evidence_policy_tampering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tamper: str
) -> None:
    if tamper == "added":
        candidate = prepared_candidate(tmp_path / tamper)
    else:
        candidate = prepared_candidate(
            tmp_path / tamper,
            suites={"rules.yaml": _document_qualified_suite()},
            rule_changes={
                "applicability": {
                    "mode": "predicate",
                    "fact_path": "company.active",
                    "operator": "equals",
                    "expected": {"type": "boolean", "value": True},
                },
                "requirement_evidence_policy": QUALIFIED_DOCUMENT_POLICY,
                "applicability_evidence_policy": QUALIFIED_HUMAN_DECLARATION_POLICY,
            },
        )
    actual_rule = Rule

    class TamperingRule:
        @classmethod
        def model_validate_json(cls, raw: str) -> Rule:
            payload = json.loads(raw)
            if tamper == "added":
                payload["requirement_evidence_policy"] = QUALIFIED_DOCUMENT_POLICY
            elif tamper == "removed":
                payload.pop("requirement_evidence_policy")
            elif tamper == "modified":
                payload["requirement_evidence_policy"]["allowed_qualifications"][0][
                    "extraction_method"
                ] = "HUMAN_DECLARED"
            else:
                requirement = payload["requirement_evidence_policy"]
                payload["requirement_evidence_policy"] = payload["applicability_evidence_policy"]
                payload["applicability_evidence_policy"] = requirement
            return actual_rule.model_validate_json(json.dumps(payload))

    monkeypatch.setattr(release_module, "Rule", TamperingRule)
    with pytest.raises(ValueError, match="promoted rule invariants"):
        release_module._promote_rule(candidate.rules[0])


def test_released_runtime_enforces_promoted_policy_for_unknown_pass_and_fail(
    tmp_path: Path,
) -> None:
    _, outcome = _released_policy_pack(tmp_path)
    pack = outcome.executable_rule_pack
    assert pack is not None

    def document_facts(value: str, *, qualified: bool = True) -> FactSet:
        payload = runtime_fact_set(value=value).model_dump(mode="json")
        evidence = payload["facts"][0]["observations"][0]["evidence"]
        if qualified:
            evidence.update(
                source_type="DOCUMENT",
                document_id="runtime-document-001",
                document_version="v1",
                page=1,
                extraction_method="HUMAN_VERIFIED",
            )
        applicability = json.loads(json.dumps(payload["facts"][0]))
        applicability["path"] = "company.active"
        applicability["observations"][0]["value"] = {
            "type": "boolean",
            "value": True,
        }
        applicability["observations"][0]["evidence"]["evidence_id"] = "runtime-app-evidence-001"
        payload["facts"].append(applicability)
        return FactSet.model_validate_json(json.dumps(payload))

    unqualified = evaluate_executable_rule_pack(
        pack, document_facts("IT-21", qualified=False), runtime_evaluation_context()
    )
    assert unqualified.report is not None
    unknown = unqualified.report.rule_results[0]
    assert unknown.state.value == "UNKNOWN"
    assert unknown.reason_code.value == "EVIDENCE_NOT_QUALIFIED"

    passed = evaluate_executable_rule_pack(
        pack, document_facts("IT-21"), runtime_evaluation_context()
    )
    failed = evaluate_executable_rule_pack(
        pack, document_facts("IT-99"), runtime_evaluation_context()
    )
    assert passed.report is not None and passed.report.rule_results[0].state.value == "PASS"
    assert failed.report is not None and failed.report.rule_results[0].state.value == "FAIL"
