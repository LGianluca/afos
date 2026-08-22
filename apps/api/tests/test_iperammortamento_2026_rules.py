from __future__ import annotations

import hashlib
from pathlib import Path

import yaml

from app.models.rules import RuleState
from app.api.rule_packs import (
    load_declared_candidate_documents,
    prepare_candidate,
    run_candidate_tests,
    validate_draft_rule_pack,
)
from app.api.rule_packs.canonical import pack_projection, semantic_sha256

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
PACK_ROOT = (
    REPOSITORY_ROOT
    / "rule-packs"
    / "it"
    / "national"
    / "iperammortamento-2026-2028"
)
MANIFEST_PATH = PACK_ROOT / "manifest.yaml"

MANIFEST_RAW_SHA256 = "3330aa449cb3cc0bb30a8ffe533d04da54407d6b59c114bb20104b1142f2dc02"
PACK_SEMANTIC_SHA256 = "c2635d29f90af0940ce78ebf910e53e6f24993e4a8d91d4102fd227b6c5d6d90"

EXPECTED_RULES = {
    "IT.NAT.IPERAMM2026.SUBJ.001": (
        "IT.NAT.IPERAMM2026.INT.SUBJ.001",
        "0.1.0",
        "applicant.business_income_holder_is_qualified",
        "equals",
        {"type": "boolean", "value": True},
        None,
    ),
    "IT.NAT.IPERAMM2026.SUBJ.002.STRUCTURE": (
        "IT.NAT.IPERAMM2026.INT.SUBJ.002",
        "0.1.1",
        "production_structure.definition_is_satisfied",
        "equals",
        {"type": "boolean", "value": True},
        None,
    ),
    "IT.NAT.IPERAMM2026.SUBJ.002.ITALY": (
        "IT.NAT.IPERAMM2026.INT.SUBJ.002",
        "0.1.1",
        "production_structure.is_located_in_italy",
        "equals",
        {"type": "boolean", "value": True},
        None,
    ),
    "IT.NAT.IPERAMM2026.SUBJ.002.FER": (
        "IT.NAT.IPERAMM2026.INT.SUBJ.002",
        "0.1.1",
        "investment.fer_siting_is_qualified",
        "equals",
        {"type": "boolean", "value": True},
        "FER",
    ),
    "IT.NAT.IPERAMM2026.SUBJ.003.PROCEDURE": (
        "IT.NAT.IPERAMM2026.INT.SUBJ.003",
        "0.1.0",
        "applicant.has_disqualifying_insolvency_procedure",
        "equals",
        {"type": "boolean", "value": False},
        None,
    ),
    "IT.NAT.IPERAMM2026.SUBJ.003.PROCEEDING": (
        "IT.NAT.IPERAMM2026.INT.SUBJ.003",
        "0.1.0",
        "applicant.has_disqualifying_insolvency_proceeding",
        "equals",
        {"type": "boolean", "value": False},
        None,
    ),
    "IT.NAT.IPERAMM2026.SUBJ.004": (
        "IT.NAT.IPERAMM2026.INT.SUBJ.004",
        "0.1.0",
        "applicant.has_applicable_interdictive_sanction_231",
        "equals",
        {"type": "boolean", "value": False},
        None,
    ),
    "IT.NAT.IPERAMM2026.SUBJ.005": (
        "IT.NAT.IPERAMM2026.INT.SUBJ.005",
        "0.1.0",
        "applicant.workplace_safety_compliance_is_qualified",
        "equals",
        {"type": "boolean", "value": True},
        None,
    ),
    "IT.NAT.IPERAMM2026.SUBJ.006": (
        "IT.NAT.IPERAMM2026.INT.SUBJ.006",
        "0.1.1",
        "applicant.worker_social_contribution_compliance_is_qualified",
        "equals",
        {"type": "boolean", "value": True},
        None,
    ),
    "IT.NAT.IPERAMM2026.INV.001": (
        "IT.NAT.IPERAMM2026.INT.INV.001",
        "0.1.0",
        "investment.asset_is_new",
        "equals",
        {"type": "boolean", "value": True},
        None,
    ),
    "IT.NAT.IPERAMM2026.INV.002": (
        "IT.NAT.IPERAMM2026.INT.INV.002",
        "0.1.0",
        "investment.asset_is_instrumental_to_business",
        "equals",
        {"type": "boolean", "value": True},
        None,
    ),
    "IT.NAT.IPERAMM2026.INV.003": (
        "IT.NAT.IPERAMM2026.INT.INV.003",
        "0.1.0",
        "investment.destination_to_italian_production_structure_is_qualified",
        "equals",
        {"type": "boolean", "value": True},
        None,
    ),
    "IT.NAT.IPERAMM2026.INV.004": (
        "IT.NAT.IPERAMM2026.INT.INV.004",
        "0.1.0",
        "investment.normative_branch",
        "in",
        [
            {"type": "string", "value": "MATERIAL_ALLEGATO_IV"},
            {"type": "string", "value": "IMMATERIAL_ALLEGATO_V"},
            {"type": "string", "value": "FER"},
        ],
        None,
    ),
    "IT.NAT.IPERAMM2026.TIME.001.TUIR": (
        "IT.NAT.IPERAMM2026.INT.TIME.001",
        "0.1.1",
        "investment.completion_qualification_method",
        "equals",
        {"type": "string", "value": "TUIR_ARTICLE_109"},
        ("MATERIAL_ALLEGATO_IV", "IMMATERIAL_ALLEGATO_V"),
    ),
    "IT.NAT.IPERAMM2026.TIME.001.FER": (
        "IT.NAT.IPERAMM2026.INT.TIME.001",
        "0.1.1",
        "investment.completion_qualification_method",
        "equals",
        {"type": "string", "value": "FER_END_OF_WORKS"},
        "FER",
    ),
    "IT.NAT.IPERAMM2026.TIME.001.START": (
        "IT.NAT.IPERAMM2026.INT.TIME.001",
        "0.1.1",
        "investment.qualified_completion_date",
        "gte",
        {"type": "date", "value": "2026-01-01"},
        None,
    ),
    "IT.NAT.IPERAMM2026.TIME.001.END": (
        "IT.NAT.IPERAMM2026.INT.TIME.001",
        "0.1.1",
        "investment.qualified_completion_date",
        "lte",
        {"type": "date", "value": "2028-09-30"},
        None,
    ),
}

QUALIFIED_PAIRS = (
    ("DOCUMENT", "HUMAN_VERIFIED"),
    ("OFFICIAL_REGISTRY", "HUMAN_VERIFIED"),
    ("OFFICIAL_REGISTRY", "REGISTRY_IMPORTED"),
)


def _validation():
    validation = validate_draft_rule_pack(PACK_ROOT)
    assert validation.report.is_structurally_valid
    assert validation.manifest is not None
    return validation


def _candidate_and_report():
    validation = _validation()
    documents = load_declared_candidate_documents(PACK_ROOT, validation)
    outcome = prepare_candidate(
        validation,
        documents,
        candidate_id="iperammortamento-pr41-candidate",
        created_at="2026-08-11T12:00:00Z",
        created_by="pr41-test",
    )
    assert outcome.report.status.value == "READY"
    assert outcome.candidate is not None
    report_outcome = run_candidate_tests(
        outcome.candidate,
        run_id="iperammortamento-pr41-run",
        executed_at="2026-08-11T12:01:00Z",
        executed_by="pr41-test",
    )
    assert report_outcome.status.value == "COMPLETED"
    assert report_outcome.test_report is not None
    return outcome.candidate, report_outcome.test_report


def _applicability_route(rule) -> str | tuple[str, ...] | None:
    if rule.applicability.mode == "always":
        return None
    expected = rule.applicability.expected
    if isinstance(expected, tuple):
        return tuple(item.value for item in expected)
    assert expected is not None
    return expected.value


def test_exact_rule_mapping_versions_and_generic_routing() -> None:
    validation = _validation()
    actual = {}
    for compiled in validation.compiled_rules:
        rule = compiled.rule
        expected = rule.model_dump(mode="json")["expected"]
        actual[rule.id] = (
            compiled.interpretation_id,
            compiled.interpretation_version,
            rule.fact_path,
            rule.operator.value,
            expected,
            _applicability_route(rule),
        )
        assert rule.rule_version == "0.1.0"

    assert actual == EXPECTED_RULES
    assert all(
        "country_of_production" not in item.rule.fact_path
        for item in validation.compiled_rules
    )
    assert not any("INV.005" in item.rule.id for item in validation.compiled_rules)


def test_every_qualified_fact_has_exact_fail_closed_policy() -> None:
    validation = _validation()
    for compiled in validation.compiled_rules:
        rule = compiled.rule
        assert rule.requirement_evidence_policy is not None
        assert tuple(
            item.key
            for item in rule.requirement_evidence_policy.allowed_qualifications
        ) == QUALIFIED_PAIRS
        if rule.applicability.mode == "predicate":
            assert rule.applicability.fact_path == "investment.normative_branch"
            assert rule.applicability_evidence_policy is not None
            assert tuple(
                item.key for item in rule.applicability_evidence_policy.allowed_qualifications
            ) == QUALIFIED_PAIRS
        else:
            assert rule.applicability_evidence_policy is None


def test_candidate_runner_has_17_rules_18_suites_and_full_coverage() -> None:
    candidate, report = _candidate_and_report()
    assert candidate.status.value == "READY_FOR_TEST"
    assert len(candidate.rules) == 17
    assert len(candidate.test_suites) == 18
    assert len(report.rule_case_results) == 102
    assert len(report.aggregate_case_results) == 26
    assert report.status.value == "PASSED"
    assert all(item.status.value == "PASSED" for item in report.rule_case_results)
    assert all(item.status.value == "PASSED" for item in report.aggregate_case_results)
    assert report.coverage.summary.direct_coverage_basis_points == 10_000
    assert report.coverage.summary.execution_coverage_basis_points == 10_000

    for coverage in report.coverage.per_rule:
        assert coverage.direct_case_count >= 5
        assert {"PASS", "FAIL", "UNKNOWN", "CONFLICT"}.issubset(
            state.value for state in coverage.actual_rule_states
        )


def test_direct_suites_reject_declarations_and_cover_conditional_transitions() -> None:
    _, report = _candidate_and_report()
    by_id = {item.test_case_id: item for item in report.rule_case_results}
    unqualified = [item for case_id, item in by_id.items() if case_id.endswith(".UNQUALIFIED")]
    assert len(unqualified) == 17
    assert all(item.actual_result.state is RuleState.UNKNOWN for item in unqualified)
    assert all(
        item.actual_result.reason_code.value == "EVIDENCE_NOT_QUALIFIED"
        for item in unqualified
    )
    assert all(len(item.actual_result.used_evidence_ids) >= 2 for item in unqualified)

    conditional_prefixes = ("SUBJ-002-FER", "TIME-001-TUIR", "TIME-001-FER")
    for prefix in conditional_prefixes:
        assert by_id[f"{prefix}.NOT-APPLICABLE"].actual_result.reason_code.value == (
            "APPLICABILITY_NOT_MET"
        )
        assert by_id[f"{prefix}.APPLICABILITY-MISSING"].actual_result.reason_code.value == (
            "APPLICABILITY_UNDETERMINED"
        )
        assert by_id[f"{prefix}.APPLICABILITY-CONFLICT"].actual_result.state.value == (
            "CONFLICT"
        )
        assert by_id[
            f"{prefix}.APPLICABILITY-UNQUALIFIED"
        ].actual_result.reason_code.value == "EVIDENCE_NOT_QUALIFIED"


def test_aggregate_suite_covers_routes_isolated_failures_and_unresolved_results() -> None:
    _, report = _candidate_and_report()
    by_id = {item.test_case_id: item.actual_result for item in report.aggregate_case_results}
    assert len(by_id) == 26
    for branch in ("MATERIAL", "IMMATERIAL", "FER"):
        result = by_id[f"AGG.ELIGIBLE.{branch}"]
        assert result.aggregate_state.value == "ELIGIBLE"
        assert result.aggregate_reason_code.value == "ALL_APPLICABLE_RULES_PASSED"

    failures = [result for case_id, result in by_id.items() if case_id.startswith("AGG.FAIL.")]
    assert len(failures) == 17
    assert all(result.aggregate_state.value == "NOT_ELIGIBLE" for result in failures)
    assert all(result.aggregate_reason_code.value == "HARD_FAIL_PRESENT" for result in failures)
    assert all(result.counts.failed == 1 for result in failures)

    unresolved_ids = {
        "AGG.MISSING.SAFETY",
        "AGG.MISSING.DATE",
        "AGG.MISSING.BRANCH",
        "AGG.UNQUALIFIED.SAFETY",
        "AGG.CONFLICT.BRANCH",
        "AGG.CONFLICT.DATE",
    }
    assert unresolved_ids <= by_id.keys()
    assert all(by_id[item].aggregate_state.value == "NOT_DETERMINABLE" for item in unresolved_ids)
    assert all(
        by_id[item].aggregate_reason_code.value == "UNRESOLVED_RULE_RESULTS"
        for item in unresolved_ids
    )


def test_hashes_are_golden_policy_sensitive_and_order_canonical() -> None:
    validation = _validation()
    manifest_digest = next(
        item.source_sha256
        for item in validation.report.artifact_digests
        if item.source_file == "manifest.yaml"
    )
    assert manifest_digest == MANIFEST_RAW_SHA256
    assert hashlib.sha256(MANIFEST_PATH.read_bytes()).hexdigest() == MANIFEST_RAW_SHA256
    assert validation.report.pack_semantic_sha256 == PACK_SEMANTIC_SHA256

    compiled = validation.compiled_rules[0]
    policy = compiled.rule.requirement_evidence_policy
    assert policy is not None
    changed_policy = policy.model_copy(
        update={"allowed_qualifications": policy.allowed_qualifications[:1]}
    )
    changed_rule = compiled.rule.model_copy(update={"requirement_evidence_policy": changed_policy})
    changed_compiled = compiled.model_copy(update={"rule": changed_rule})
    changed_rules = (changed_compiled, *validation.compiled_rules[1:])
    assert semantic_sha256(pack_projection(validation.manifest, changed_rules)) != (
        PACK_SEMANTIC_SHA256
    )

    source = (PACK_ROOT / compiled.source_file).read_bytes()
    assert hashlib.sha256(source.replace(b"HUMAN_VERIFIED", b"HUMAN_DECLARED", 1)).hexdigest() != (
        compiled.source_sha256
    )

    reversed_policy = policy.model_copy(
        update={"allowed_qualifications": tuple(reversed(policy.allowed_qualifications))}
    )
    reordered_rule = compiled.rule.model_copy(
        update={"requirement_evidence_policy": reversed_policy}
    )
    reordered_compiled = compiled.model_copy(update={"rule": reordered_rule})
    reordered_rules = (reordered_compiled, *validation.compiled_rules[1:])
    assert semantic_sha256(pack_projection(validation.manifest, reordered_rules)) == (
        PACK_SEMANTIC_SHA256
    )


def test_inventory_is_exact_and_has_no_orphan_yaml() -> None:
    manifest = _validation().manifest
    assert manifest is not None
    declared = {item.path for item in manifest.rule_files} | {
        item.path for item in manifest.test_vector_files
    }
    actual = {
        path.relative_to(PACK_ROOT).as_posix()
        for directory in (PACK_ROOT / "rules", PACK_ROOT / "tests")
        for path in directory.glob("*.yaml")
    }
    assert declared == actual
    assert len(manifest.rule_files) == 17
    assert len(manifest.test_vector_files) == 18


def test_guardrail_documentation_and_aggregate_vectors_are_explicit() -> None:
    architecture = " ".join(
        (
            REPOSITORY_ROOT
            / "docs"
            / "architecture"
            / "iperammortamento-2026-rules-v0.md"
        )
        .read_text(encoding="utf-8")
        .split()
    )
    for statement in (
        "non diventa un requisito assoluto",
        "localizzazione FER resta un fatto separato",
        "data commerciale non la sostituisce",
        "metodo temporale incompatibile",
        "origine extra UE/SEE non è ostativa",
        "DURC può essere evidenza, non amplia il requisito",
        "assenza di evidenza sulla sicurezza produce `UNKNOWN`",
        "Procedure e procedimenti concorsuali restano due fatti",
        "progetto misto deve essere scomposto",
    ):
        assert statement in architecture

    aggregate = yaml.safe_load((PACK_ROOT / "tests" / "AGGREGATE.yaml").read_text("utf-8"))
    case_ids = {item["test_case_id"] for item in aggregate["cases"]}
    assert {"AGG.FAIL.TIME-001-START", "AGG.FAIL.TIME-001-END"} <= case_ids
    assert {"AGG.FAIL.TIME-001-TUIR", "AGG.FAIL.TIME-001-FER"} <= case_ids
    assert "AGG.FAIL.INV-004" in case_ids
