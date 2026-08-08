from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

import afos_api.rule_packs.piemonte_publication_readiness as workflow
import afos_api.rule_packs.piemonte_publication_readiness_cli as cli_module
from afos_api.rule_packs import (
    load_declared_candidate_documents,
    parse_editorial_yaml,
    validate_draft_rule_pack,
)
from afos_api.rule_packs.candidate_models import CandidatePreparationOutcome
from afos_api.rule_packs.loader import LoadedEditorialDocument
from afos_api.rule_packs.piemonte_publication_readiness import (
    PublicationReadinessInputCode,
    PublicationReadinessInputError,
    build_piemonte_publication_policy,
    build_piemonte_publication_readiness,
)
from afos_api.rule_packs.piemonte_publication_readiness_cli import main as cli_main
from afos_api.rule_packs.publication_policy_models import PublicationPolicyOutcome
from afos_api.rule_packs.publication_readiness_models import (
    HumanReviewChecklistCode,
    PublicationReadinessStatus,
    ReadinessFindingCode,
    ReadinessWarningCode,
)
from afos_api.rule_packs.runner_models import TestRunOutcome
from afos_api.rule_packs.test_models import EditorialRuleTestSuiteV0

PACK_ROOT = (
    Path(__file__).resolve().parents[3]
    / "rule-packs"
    / "it"
    / "piemonte"
    / "voucher-digitalizzazione-pmi-2026"
)
METADATA = {
    "candidate_id": "PIEMONTE.VDPMI2026.CANDIDATE.001",
    "candidate_created_at": "2026-08-02T10:00:00Z",
    "candidate_created_by": "YEPA_RESEARCH_GIANLUCA_LAMMINO",
    "run_id": "PIEMONTE.VDPMI2026.RUN.001",
    "executed_at": "2026-08-02T10:05:00Z",
    "executed_by": "YEPA_RESEARCH_GIANLUCA_LAMMINO",
    "evaluation_id": "PIEMONTE.VDPMI2026.POLICY-EVALUATION.001",
    "evaluated_at": "2026-08-02T10:10:00Z",
    "evaluated_by": "YEPA_RESEARCH_GIANLUCA_LAMMINO",
}


def load_inputs(root: Path = PACK_ROOT):
    draft = validate_draft_rule_pack(root)
    documents = load_declared_candidate_documents(root, draft)
    by_path = {item.source_file: item.content for item in documents}
    assert draft.manifest is not None
    suites = tuple(
        EditorialRuleTestSuiteV0.model_validate(
            parse_editorial_yaml(by_path[item.path], source_file=item.path)
        )
        for item in draft.manifest.test_vector_files
    )
    return draft, documents, suites


def reviewed_inputs(tmp_path: Path):
    root = tmp_path / "reviewed-piemonte-pack"
    shutil.copytree(PACK_ROOT, root)
    manifest_path = root / "manifest.yaml"
    manifest = parse_editorial_yaml(manifest_path.read_bytes(), source_file="manifest.yaml")
    assert isinstance(manifest, dict)
    for index, interpretation in enumerate(manifest["interpretations"], start=1):
        interpretation["status"] = "APPROVED"
        interpretation["reviewed_by"] = "SYNTHETIC.INDEPENDENT.REVIEWER"
        interpretation["decision_record_id"] = f"SYNTHETIC.INTERPRETATION.{index:03d}"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return load_inputs(root)


def replace_document(
    documents: tuple[LoadedEditorialDocument, ...],
    source_file: str,
    content: bytes,
) -> tuple[LoadedEditorialDocument, ...]:
    return tuple(
        LoadedEditorialDocument(
            source_file=item.source_file,
            content=content,
            source_sha256=hashlib.sha256(content).hexdigest(),
        )
        if item.source_file == source_file
        else item
        for item in documents
    )


def authentic_ready_chain(tmp_path: Path):
    draft, documents, suites = reviewed_inputs(tmp_path)
    candidate_outcome = workflow.prepare_candidate(
        draft,
        documents,
        candidate_id=METADATA["candidate_id"],
        created_at=METADATA["candidate_created_at"],
        created_by=METADATA["candidate_created_by"],
    )
    assert candidate_outcome.candidate is not None
    candidate = candidate_outcome.candidate
    run_outcome = workflow.run_candidate_tests(
        candidate,
        run_id=METADATA["run_id"],
        executed_at=METADATA["executed_at"],
        executed_by=METADATA["executed_by"],
    )
    assert run_outcome.test_report is not None
    policy = build_piemonte_publication_policy()
    policy_outcome = workflow.evaluate_publication_policy(
        candidate,
        run_outcome.test_report,
        policy,
        evaluation_id=METADATA["evaluation_id"],
        evaluated_at=METADATA["evaluated_at"],
        evaluated_by=METADATA["evaluated_by"],
    )
    assert policy_outcome.evaluation is not None
    return (
        draft,
        documents,
        suites,
        candidate_outcome,
        run_outcome,
        policy_outcome,
    )


def cli_args(root: Path = PACK_ROOT) -> tuple[str, ...]:
    return (
        "--pack-root",
        str(root),
        "--candidate-id",
        METADATA["candidate_id"],
        "--candidate-created-at",
        METADATA["candidate_created_at"],
        "--candidate-created-by",
        METADATA["candidate_created_by"],
        "--run-id",
        METADATA["run_id"],
        "--executed-at",
        METADATA["executed_at"],
        "--executed-by",
        METADATA["executed_by"],
        "--evaluation-id",
        METADATA["evaluation_id"],
        "--evaluated-at",
        METADATA["evaluated_at"],
        "--evaluated-by",
        METADATA["evaluated_by"],
    )


def test_piemonte_policy_matches_the_required_golden() -> None:
    policy = build_piemonte_publication_policy()
    assert policy.policy_sha256 == (
        "f63147e23df41367e18068d7ef5a948521b0be2f82e849ce510f404300680602"
    )
    assert policy.minimum_direct_coverage_basis_points == 10_000
    assert policy.minimum_execution_coverage_basis_points == 10_000
    assert policy.minimum_direct_cases_per_rule == 4
    assert policy.minimum_aggregate_case_count == 0


def test_real_pack_reaches_runner_after_editorial_approval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    draft, documents, suites = load_inputs()
    calls = {"candidate": 0, "runner": 0, "policy": 0}
    real_prepare = workflow.prepare_candidate

    def counted_candidate(*args, **kwargs):
        calls["candidate"] += 1
        return real_prepare(*args, **kwargs)

    def failing_runner(*args, **kwargs):
        calls["runner"] += 1
        raise RuntimeError("synthetic runner failure")

    def forbidden_policy(*args, **kwargs):
        calls["policy"] += 1
        raise AssertionError("policy evaluator must not be called")

    monkeypatch.setattr(workflow, "prepare_candidate", counted_candidate)
    monkeypatch.setattr(workflow, "run_candidate_tests", failing_runner)
    monkeypatch.setattr(workflow, "evaluate_publication_policy", forbidden_policy)
    bundle = build_piemonte_publication_readiness(
        draft, documents, suites, **METADATA
    ).bundle

    assert bundle.status is PublicationReadinessStatus.BLOCKED
    assert tuple(item.reason_code for item in bundle.findings) == (
        ReadinessFindingCode.TEST_RUN_BLOCKED,
    )
    assert calls == {"candidate": 1, "runner": 1, "policy": 0}
    assert bundle.candidate_sha256 is not None
    assert bundle.test_report_sha256 is None
    assert bundle.test_report_passed is None
    assert bundle.policy_evaluation_sha256 is None
    assert (
        bundle.official_completed_case_count,
        bundle.official_passed_case_count,
        bundle.official_failed_case_count,
        bundle.official_blocked_case_count,
        bundle.official_direct_coverage_basis_points,
        bundle.official_execution_coverage_basis_points,
    ) == (None, None, None, None, None, None)


def test_real_pack_catalogs_are_exact_and_sanitized() -> None:
    draft, documents, suites = load_inputs()
    bundle = build_piemonte_publication_readiness(
        draft, documents, suites, **METADATA
    ).bundle
    assert (
        bundle.declared_rule_count,
        bundle.declared_suite_count,
        bundle.declared_case_count,
    ) == (12, 12, 49)
    assert tuple((item.warning_code, item.count) for item in bundle.warning_summary) == (
        (ReadinessWarningCode.PUBLICATION_GATE_NOT_EVALUATED, 1),
        (ReadinessWarningCode.TEST_VECTOR_CONTENT_NOT_EVALUATED, 1),
    )
    assert len(bundle.interpretation_review_catalog) == 12
    assert all(
        item.reviewed_by == "YEPA_RESEARCH_LLM_REVIEWER"
        and item.decision_record_id
        == (
            "IT.PIE.VDPMI2026.EDITORIAL-DECISION.002.SUBJ."
            f"{index:03d}"
        )
        for index, item in enumerate(bundle.interpretation_review_catalog, start=1)
    )
    checklist_codes = tuple(item.checklist_code for item in bundle.human_review_checklist)
    assert checklist_codes == tuple(HumanReviewChecklistCode)
    serialized = bundle.model_dump_json()
    assert str(PACK_ROOT) not in serialized
    assert "manifest.yaml" not in serialized
    assert "rationale" not in serialized
    assert ".pdf" not in serialized.casefold()


@pytest.mark.parametrize(
    "variant", ["list", "missing", "duplicate", "changed", "added"]
)
def test_incoherent_suite_inputs_are_rejected(variant: str) -> None:
    draft, documents, suites = load_inputs()
    supplied: object
    if variant == "list":
        supplied = list(suites)
    elif variant == "missing":
        supplied = suites[:-1]
    elif variant == "duplicate":
        supplied = (*suites[:-1], suites[0])
    elif variant == "changed":
        payload = json.loads(suites[0].model_dump_json())
        payload["suite_id"] = "IT.PIE.VDPMI2026.CHANGED.SUITE"
        supplied = (EditorialRuleTestSuiteV0.model_validate(payload), *suites[1:])
    else:
        payload = json.loads(suites[0].model_dump_json())
        payload["suite_id"] = "IT.PIE.VDPMI2026.ADDED.SUITE"
        supplied = (*suites, EditorialRuleTestSuiteV0.model_validate(payload))
    with pytest.raises(PublicationReadinessInputError) as captured:
        build_piemonte_publication_readiness(
            draft, documents, supplied, **METADATA  # type: ignore[arg-type]
        )
    assert captured.value.code is PublicationReadinessInputCode.TEST_SUITE_CATALOG_INCOHERENT


def test_suite_referred_to_unknown_rule_is_rejected() -> None:
    draft, documents, suites = load_inputs()
    payload = json.loads(suites[0].model_dump_json())
    for case in payload["cases"]:
        case["rule_id"] = "IT.PIE.VDPMI2026.SUBJ.999"
        case["expected_result"]["rule_id"] = "IT.PIE.VDPMI2026.SUBJ.999"
    wrong_suite = EditorialRuleTestSuiteV0.model_validate(payload)
    content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    target_path = "tests/SUBJ-001.yaml"
    changed_documents = replace_document(documents, target_path, content)
    with pytest.raises(PublicationReadinessInputError) as captured:
        build_piemonte_publication_readiness(
            draft,
            changed_documents,
            (wrong_suite, *suites[1:]),
            **METADATA,
        )
    assert captured.value.code is PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT


@pytest.mark.parametrize("source_file", ["rules/SUBJ-001.yaml", "tests/SUBJ-001.yaml"])
def test_modified_document_with_recalculated_hash_is_rejected(source_file: str) -> None:
    draft, documents, suites = load_inputs()
    original = next(item.content for item in documents if item.source_file == source_file)
    changed = replace_document(documents, source_file, original + b"\n# SECRET-MARKER\n")
    with pytest.raises(PublicationReadinessInputError) as captured:
        build_piemonte_publication_readiness(draft, changed, suites, **METADATA)
    assert captured.value.code is PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT
    assert captured.value.__cause__ is None
    assert str(captured.value) == "declared document catalog is not coherent"
    assert "SECRET-MARKER" not in str(captured.value)


@pytest.mark.parametrize("change", ["textual", "semantic"])
def test_incompatible_manifest_document_is_rejected(change: str) -> None:
    draft, documents, suites = load_inputs()
    manifest_document = next(
        item for item in documents if item.source_file == "manifest.yaml"
    )
    if change == "textual":
        content = manifest_document.content + b"\n"
    else:
        payload = parse_editorial_yaml(
            manifest_document.content, source_file="manifest.yaml"
        )
        assert isinstance(payload, dict)
        payload["title"] = "SEMANTICALLY INCOMPATIBLE SECRET TITLE"
        content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    changed = replace_document(documents, "manifest.yaml", content)
    with pytest.raises(PublicationReadinessInputError) as captured:
        build_piemonte_publication_readiness(draft, changed, suites, **METADATA)
    assert captured.value.code is PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT
    assert captured.value.__cause__ is None
    assert "SECRET" not in str(captured.value)


@pytest.mark.parametrize("variant", ["missing", "added", "duplicate", "oversized"])
def test_document_catalog_cardinality_and_uniqueness_are_fail_closed(variant: str) -> None:
    draft, documents, suites = load_inputs()
    if variant == "missing":
        supplied = documents[:-1]
    elif variant == "duplicate":
        supplied = (*documents[:-1], documents[0])
    else:
        extra_count = 1 if variant == "added" else 10
        supplied = (
            *documents,
            *(
                LoadedEditorialDocument(
                    source_file=f"tests/EXTRA-{index:03d}.yaml",
                    content=b"{}",
                    source_sha256=hashlib.sha256(b"{}").hexdigest(),
                )
                for index in range(extra_count)
            ),
        )
    with pytest.raises(PublicationReadinessInputError) as captured:
        build_piemonte_publication_readiness(draft, supplied, suites, **METADATA)
    assert captured.value.code is PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT
    assert captured.value.__cause__ is None


def test_oversized_suite_catalog_is_rejected_before_serializing_items() -> None:
    draft, documents, suites = load_inputs()

    class HostileSuite:
        def model_dump_json(self):
            raise AssertionError("SECRET-SERIALIZATION-MARKER")

    supplied = (*suites, HostileSuite())
    with pytest.raises(PublicationReadinessInputError) as captured:
        build_piemonte_publication_readiness(  # type: ignore[arg-type]
            draft, documents, supplied, **METADATA
        )
    assert captured.value.code is PublicationReadinessInputCode.TEST_SUITE_CATALOG_INCOHERENT
    assert "SECRET" not in str(captured.value)


def test_incoherent_document_and_draft_inputs_are_rejected() -> None:
    draft, documents, suites = load_inputs()
    with pytest.raises(PublicationReadinessInputError) as captured:
        build_piemonte_publication_readiness(
            draft, documents[:-1], suites, **METADATA
        )
    assert captured.value.code is PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT
    with pytest.raises(PublicationReadinessInputError) as captured:
        build_piemonte_publication_readiness(  # type: ignore[arg-type]
            object(), documents, suites, **METADATA
        )
    assert captured.value.code is PublicationReadinessInputCode.INPUT_DRAFT_INCOHERENT


@pytest.mark.parametrize("variant", ["subclass", "foreign", "constructed", "hostile"])
def test_untrusted_draft_shapes_are_rejected_before_property_access(variant: str) -> None:
    draft, documents, suites = load_inputs()

    class DraftSubclass(type(draft)):
        pass

    class HostileDraft:
        @property
        def report(self):
            raise AssertionError("SECRET-PROPERTY-MARKER")

    if variant == "subclass":
        supplied = DraftSubclass.model_validate_json(draft.model_dump_json())
    elif variant == "foreign":
        supplied = object()
    elif variant == "constructed":
        supplied = type(draft).model_construct(report=object(), manifest=object())
    else:
        supplied = HostileDraft()
    with pytest.raises(PublicationReadinessInputError) as captured:
        build_piemonte_publication_readiness(  # type: ignore[arg-type]
            supplied, documents, suites, **METADATA
        )
    assert captured.value.code is PublicationReadinessInputCode.INPUT_DRAFT_INCOHERENT
    assert captured.value.__cause__ is None
    assert "SECRET" not in str(captured.value)


@pytest.mark.parametrize("variant", ["missing", "added", "duplicate", "oversized"])
def test_compiled_catalog_cardinality_is_fail_closed(variant: str) -> None:
    draft, documents, suites = load_inputs()
    payload = json.loads(draft.model_dump_json())
    compiled = payload["compiled_rules"]
    if variant == "missing":
        payload["compiled_rules"] = compiled[:-1]
    elif variant == "duplicate":
        payload["compiled_rules"] = [*compiled[:-1], compiled[0]]
    else:
        count = 1 if variant == "added" else 20
        payload["compiled_rules"] = [*compiled, *(compiled[0] for _ in range(count))]
    supplied = type(draft).model_validate_json(json.dumps(payload))
    with pytest.raises(PublicationReadinessInputError) as captured:
        build_piemonte_publication_readiness(supplied, documents, suites, **METADATA)
    expected = (
        PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT
        if variant == "duplicate"
        else PublicationReadinessInputCode.DRAFT_NOT_STRUCTURALLY_VALID
    )
    assert captured.value.code is expected
    assert captured.value.__cause__ is None


def test_cli_is_deterministic_stdout_only_and_returns_ready(
    capsys: pytest.CaptureFixture[str],
) -> None:
    before = tuple(sorted(path.relative_to(PACK_ROOT) for path in PACK_ROOT.rglob("*")))
    first_code = cli_main(cli_args())
    first = capsys.readouterr()
    second_code = cli_main(cli_args())
    second = capsys.readouterr()
    after = tuple(sorted(path.relative_to(PACK_ROOT) for path in PACK_ROOT.rglob("*")))
    assert first_code == second_code == 0
    assert first.err == second.err == ""
    assert first.out == second.out
    assert json.loads(first.out)["status"] == "READY_FOR_HUMAN_REVIEW"
    assert before == after


def test_cli_returns_one_and_static_stderr_for_cli_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli_main(()) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "piemonte publication readiness input error\n"


def test_cli_sanitizes_any_operational_exception(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def sensitive_failure(*args, **kwargs):
        raise RuntimeError("SECRET-TRACEBACK-MARKER")

    monkeypatch.setattr(cli_module, "validate_draft_rule_pack", sensitive_failure)
    assert cli_module.main(cli_args()) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "piemonte publication readiness input error\n"
    assert "SECRET" not in captured.err
    assert "Traceback" not in captured.err


def test_cli_sanitizes_serialization_exception(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class HostileBundle:
        def model_dump(self, *args, **kwargs):
            raise RuntimeError("SECRET-SERIALIZATION-TRACEBACK")

    class HostileOutcome:
        bundle = HostileBundle()

    monkeypatch.setattr(
        cli_module,
        "build_piemonte_publication_readiness",
        lambda *args, **kwargs: HostileOutcome(),
    )
    assert cli_module.main(cli_args()) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "piemonte publication readiness input error\n"


@pytest.mark.parametrize("variant", ["subclass", "foreign", "constructed", "hostile"])
def test_untrusted_candidate_outcomes_fail_closed(
    variant: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    draft, documents, suites = load_inputs()
    authentic = workflow.prepare_candidate(
        draft,
        documents,
        candidate_id=METADATA["candidate_id"],
        created_at=METADATA["candidate_created_at"],
        created_by=METADATA["candidate_created_by"],
    )

    class OutcomeSubclass(CandidatePreparationOutcome):
        pass

    class HostileOutcome:
        @property
        def candidate(self):
            raise AssertionError("SECRET-CANDIDATE-PROPERTY")

        @property
        def report(self):
            raise AssertionError("SECRET-REPORT-PROPERTY")

    if variant == "subclass":
        supplied = OutcomeSubclass.model_validate_json(authentic.model_dump_json())
    elif variant == "foreign":
        supplied = object()
    elif variant == "constructed":
        supplied = CandidatePreparationOutcome.model_construct(
            report=object(), candidate=object()
        )
    else:
        supplied = HostileOutcome()
    calls = {"candidate": 0, "runner": 0, "policy": 0}

    def candidate_boundary(*args, **kwargs):
        calls["candidate"] += 1
        return supplied

    def forbidden_runner(*args, **kwargs):
        calls["runner"] += 1
        raise AssertionError("runner must not be called")

    def forbidden_policy(*args, **kwargs):
        calls["policy"] += 1
        raise AssertionError("policy must not be called")

    monkeypatch.setattr(workflow, "prepare_candidate", candidate_boundary)
    monkeypatch.setattr(workflow, "run_candidate_tests", forbidden_runner)
    monkeypatch.setattr(workflow, "evaluate_publication_policy", forbidden_policy)
    bundle = build_piemonte_publication_readiness(
        draft, documents, suites, **METADATA
    ).bundle
    assert calls == {"candidate": 1, "runner": 0, "policy": 0}
    assert bundle.candidate_sha256 is None
    assert ReadinessFindingCode.CANDIDATE_PREPARATION_BLOCKED in {
        item.reason_code for item in bundle.findings
    }
    assert "SECRET" not in bundle.model_dump_json()


@pytest.mark.parametrize("variant", ["subclass", "foreign", "constructed", "hostile"])
def test_untrusted_runner_outcomes_fail_closed(
    variant: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    draft, documents, suites, candidate_outcome, run_outcome, _ = (
        authentic_ready_chain(tmp_path)
    )

    class OutcomeSubclass(TestRunOutcome):
        pass

    class HostileOutcome:
        @property
        def test_report(self):
            raise AssertionError("SECRET-TEST-REPORT-PROPERTY")

        @property
        def status(self):
            raise AssertionError("SECRET-STATUS-PROPERTY")

    if variant == "subclass":
        supplied = OutcomeSubclass.model_validate_json(run_outcome.model_dump_json())
    elif variant == "foreign":
        supplied = object()
    elif variant == "constructed":
        supplied = TestRunOutcome.model_construct(
            status="COMPLETED", test_report=object(), blocking_findings=()
        )
    else:
        supplied = HostileOutcome()
    calls = {"candidate": 0, "runner": 0, "policy": 0}

    def candidate_boundary(*args, **kwargs):
        calls["candidate"] += 1
        return candidate_outcome

    def runner_boundary(*args, **kwargs):
        calls["runner"] += 1
        return supplied

    def forbidden_policy(*args, **kwargs):
        calls["policy"] += 1
        raise AssertionError("policy must not be called")

    monkeypatch.setattr(workflow, "prepare_candidate", candidate_boundary)
    monkeypatch.setattr(workflow, "run_candidate_tests", runner_boundary)
    monkeypatch.setattr(workflow, "evaluate_publication_policy", forbidden_policy)
    bundle = build_piemonte_publication_readiness(
        draft, documents, suites, **METADATA
    ).bundle
    assert calls == {"candidate": 1, "runner": 1, "policy": 0}
    assert bundle.candidate_sha256 is not None
    assert bundle.test_report_sha256 is None
    assert bundle.test_report_passed is None
    assert bundle.official_completed_case_count is None
    assert tuple(item.reason_code for item in bundle.findings) == (
        ReadinessFindingCode.TEST_RUN_BLOCKED,
    )


@pytest.mark.parametrize("variant", ["subclass", "foreign", "constructed", "hostile"])
def test_untrusted_policy_outcomes_fail_closed(
    variant: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    draft, documents, suites, candidate_outcome, run_outcome, policy_outcome = (
        authentic_ready_chain(tmp_path)
    )

    class OutcomeSubclass(PublicationPolicyOutcome):
        pass

    class HostileOutcome:
        @property
        def evaluation(self):
            raise AssertionError("SECRET-EVALUATION-PROPERTY")

        @property
        def status(self):
            raise AssertionError("SECRET-POLICY-STATUS-PROPERTY")

    if variant == "subclass":
        supplied = OutcomeSubclass.model_validate_json(policy_outcome.model_dump_json())
    elif variant == "foreign":
        supplied = object()
    elif variant == "constructed":
        supplied = PublicationPolicyOutcome.model_construct(
            status="COMPLETED", evaluation=object(), blocking_findings=()
        )
    else:
        supplied = HostileOutcome()
    calls = {"candidate": 0, "runner": 0, "policy": 0}

    def candidate_boundary(*args, **kwargs):
        calls["candidate"] += 1
        return candidate_outcome

    def runner_boundary(*args, **kwargs):
        calls["runner"] += 1
        return run_outcome

    def policy_boundary(*args, **kwargs):
        calls["policy"] += 1
        return supplied

    monkeypatch.setattr(workflow, "prepare_candidate", candidate_boundary)
    monkeypatch.setattr(workflow, "run_candidate_tests", runner_boundary)
    monkeypatch.setattr(workflow, "evaluate_publication_policy", policy_boundary)
    bundle = build_piemonte_publication_readiness(
        draft, documents, suites, **METADATA
    ).bundle
    assert calls == {"candidate": 1, "runner": 1, "policy": 1}
    assert bundle.test_report_sha256 is not None
    assert bundle.test_report_passed is True
    assert bundle.policy_evaluation_sha256 is None
    assert bundle.publication_policy_satisfied is None
    assert tuple(item.reason_code for item in bundle.findings) == (
        ReadinessFindingCode.PUBLICATION_POLICY_BLOCKED,
    )


@pytest.mark.parametrize("boundary", ["candidate", "runner", "policy"])
def test_sensitive_boundary_exceptions_are_static_and_fail_closed(
    boundary: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if boundary == "candidate":
        draft, documents, suites = load_inputs()
    else:
        draft, documents, suites, candidate_outcome, run_outcome, _ = (
            authentic_ready_chain(tmp_path)
        )
        monkeypatch.setattr(
            workflow, "prepare_candidate", lambda *args, **kwargs: candidate_outcome
        )
        if boundary == "policy":
            monkeypatch.setattr(
                workflow, "run_candidate_tests", lambda *args, **kwargs: run_outcome
            )

    def sensitive_failure(*args, **kwargs):
        raise RuntimeError("SECRET-BOUNDARY-EXCEPTION")

    if boundary == "candidate":
        monkeypatch.setattr(workflow, "prepare_candidate", sensitive_failure)
    elif boundary == "runner":
        monkeypatch.setattr(workflow, "run_candidate_tests", sensitive_failure)
    else:
        monkeypatch.setattr(workflow, "evaluate_publication_policy", sensitive_failure)
    bundle = build_piemonte_publication_readiness(
        draft, documents, suites, **METADATA
    ).bundle
    assert bundle.status is PublicationReadinessStatus.BLOCKED
    assert "SECRET" not in bundle.model_dump_json()


def test_future_reviewed_snapshot_reaches_ready_through_public_boundaries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    draft, documents, suites = reviewed_inputs(tmp_path)
    real_candidate = workflow.prepare_candidate
    real_runner = workflow.run_candidate_tests
    real_policy = workflow.evaluate_publication_policy
    calls = {"candidate": 0, "runner": 0, "policy": 0}

    def counted_candidate(*args, **kwargs):
        calls["candidate"] += 1
        return real_candidate(*args, **kwargs)

    def counted_runner(*args, **kwargs):
        calls["runner"] += 1
        return real_runner(*args, **kwargs)

    def counted_policy(*args, **kwargs):
        calls["policy"] += 1
        return real_policy(*args, **kwargs)

    monkeypatch.setattr(workflow, "prepare_candidate", counted_candidate)
    monkeypatch.setattr(workflow, "run_candidate_tests", counted_runner)
    monkeypatch.setattr(workflow, "evaluate_publication_policy", counted_policy)
    bundle = build_piemonte_publication_readiness(
        draft, documents, suites, **METADATA
    ).bundle
    assert calls == {"candidate": 1, "runner": 1, "policy": 1}
    assert bundle.status is PublicationReadinessStatus.READY_FOR_HUMAN_REVIEW
    assert bundle.findings == ()
    assert bundle.candidate_sha256 is not None
    assert bundle.test_report_sha256 is not None
    assert bundle.test_report_passed is True
    assert bundle.policy_evaluation_sha256 is not None
    assert bundle.publication_policy_satisfied is True
    assert (
        bundle.official_completed_case_count,
        bundle.official_passed_case_count,
        bundle.official_failed_case_count,
        bundle.official_blocked_case_count,
        bundle.official_direct_coverage_basis_points,
        bundle.official_execution_coverage_basis_points,
    ) == (49, 49, 0, 0, 10_000, 10_000)


def test_workflow_has_no_approval_release_runtime_or_registry_entry_points() -> None:
    forbidden = (
        "evaluate_approval_record",
        "build_publication_release",
        "evaluate_executable_rule_pack",
        "resolve_executable_rule_pack",
    )
    assert all(not hasattr(workflow, name) for name in forbidden)
