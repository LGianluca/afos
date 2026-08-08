from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from afos_api.rule_packs import (
    IssueCode,
    IssueSeverity,
    inspect_rule_pack_root,
    parse_editorial_yaml,
    validate_draft_rule_pack,
)
from afos_api.rule_packs.test_models import EditorialRuleTestSuiteV0
from afos_api.rules import (
    BindingLevel,
    EvaluationContext,
    FactSet,
    LifecycleStatus,
    ReasonCode,
    Rule,
    RuleEvaluationStage,
    RuleState,
    Severity,
    evaluate_rule,
)

PACK_ROOT = (
    Path(__file__).resolve().parents[3]
    / "rule-packs"
    / "it"
    / "piemonte"
    / "voucher-digitalizzazione-pmi-2026"
)
EXPECTED_RULE_IDS = {
    f"IT.PIE.VDPMI2026.SUBJ.{index:03d}" for index in range(1, 13)
}
REQUIRED_VECTOR_STATES = {
    RuleState.PASS,
    RuleState.FAIL,
    RuleState.UNKNOWN,
    RuleState.CONFLICT,
}
EXPECTED_WARNING_COUNTS = Counter(
    {
        IssueCode.PUBLICATION_GATE_NOT_EVALUATED: 1,
        IssueCode.TEST_VECTOR_CONTENT_NOT_EVALUATED: 1,
    }
)


def _load_with_restricted_safe_loader(relative_path: str) -> object:
    return parse_editorial_yaml(
        (PACK_ROOT / relative_path).read_bytes(), source_file=relative_path
    )


def _as_executable_test_rule(rule: Rule) -> Rule:
    payload = json.loads(rule.model_dump_json())
    payload["lifecycle_status"] = "APPROVED"
    payload["binding_level"] = "VALIDATED"
    return Rule.model_validate_json(json.dumps(payload))


def _qualified_boolean_facts(
    fact_path: str, values: tuple[bool, ...], scenario: str
) -> FactSet:
    facts: list[dict[str, object]] = []
    if values:
        observations = []
        for index, value in enumerate(values, start=1):
            observations.append(
                {
                    "value": {"type": "boolean", "value": value},
                    "evidence": {
                        "evidence_id": f"EV.SCENARIO.{scenario}.{index:03d}",
                        "source_id": "SYNTHETIC.TEST.SCENARIO",
                        "source_type": "HUMAN_DECLARATION",
                        "document_id": None,
                        "document_version": None,
                        "page": None,
                        "locator": scenario,
                        "extraction_method": "HUMAN_DECLARED",
                    },
                    "observed_at": "2026-10-22T10:00:00Z",
                    "effective_date": "2026-10-22",
                    "observation_version": "synthetic-v1",
                }
            )
        facts.append({"path": fact_path, "observations": observations})
    return FactSet.model_validate_json(json.dumps({"facts": facts}))


def test_real_pack_is_a_structurally_valid_non_executable_draft() -> None:
    raw_manifest = _load_with_restricted_safe_loader("manifest.yaml")
    assert isinstance(raw_manifest, dict)

    result = validate_draft_rule_pack(PACK_ROOT)
    assert result.report.is_structurally_valid
    assert result.report.error_count == 0
    assert result.report.warning_count == 2
    assert Counter(issue.issue_code for issue in result.report.issues) == (
        EXPECTED_WARNING_COUNTS
    )
    assert all(issue.severity is IssueSeverity.WARNING for issue in result.report.issues)
    assert not result.report.publication_gate_evaluated
    assert not result.report.is_publishable
    assert not result.report.is_executable
    assert len(result.compiled_rules) == 12
    assert {item.rule.id for item in result.compiled_rules} == EXPECTED_RULE_IDS
    assert all(
        item.rule.lifecycle_status is LifecycleStatus.DRAFT
        and item.rule.binding_level is BindingLevel.UNVALIDATED
        and item.rule.severity is Severity.HARD
        and item.rule.effective_from == date(2026, 10, 22)
        and item.rule.effective_to == date(2026, 12, 15)
        and not item.rule.is_executable
        for item in result.compiled_rules
    )


def test_source_interpretation_rule_chain_and_inventory_are_complete() -> None:
    result = validate_draft_rule_pack(PACK_ROOT)
    manifest = result.manifest
    assert manifest is not None
    assert manifest.effective_from == date(2026, 10, 22)
    assert manifest.effective_to == date(2026, 12, 15)

    sources = {
        (source.source_id, source.source_version) for source in manifest.normative_sources
    }
    interpretations = {
        (item.interpretation_id, item.interpretation_version): item
        for item in manifest.interpretations
    }
    declared_test_paths = {item.path for item in manifest.test_vector_files}
    inventory = set(inspect_rule_pack_root(PACK_ROOT).files)
    assert declared_test_paths == {
        f"tests/SUBJ-{index:03d}.yaml" for index in range(1, 13)
    }
    assert inventory == {
        "README.md",
        "manifest.yaml",
        *{f"rules/SUBJ-{index:03d}.yaml" for index in range(1, 13)},
        *declared_test_paths,
    }
    assert IssueCode.FILE_ORPHAN not in {
        issue.issue_code for issue in result.report.issues
    }

    for compiled in result.compiled_rules:
        rule = compiled.rule
        assert rule.normative_references
        assert all(reference.locator.strip() for reference in rule.normative_references)
        interpretation = interpretations[
            (compiled.interpretation_id, compiled.interpretation_version)
        ]
        interpretation_refs = {
            (reference.source_id, reference.source_version, reference.locator)
            for reference in interpretation.source_refs
        }
        assert interpretation.status is LifecycleStatus.APPROVED
        assert interpretation.reviewed_by == "YEPA_RESEARCH_LLM_REVIEWER"
        suffix = interpretation.interpretation_id.rsplit(".", 1)[-1]
        assert interpretation.decision_record_id == (
            f"IT.PIE.VDPMI2026.EDITORIAL-DECISION.002.SUBJ.{suffix}"
        )
        for reference in rule.normative_references:
            assert (reference.source_id, reference.source_version) in sources
            assert (
                reference.source_id,
                reference.source_version,
                reference.locator,
            ) in interpretation_refs


def test_editorial_review_findings_v0_are_scoped_and_versioned() -> None:
    result = validate_draft_rule_pack(PACK_ROOT)
    manifest = result.manifest
    assert manifest is not None
    assert manifest.pack_version == "0.2.1"

    changed_suffixes = {"001", "002", "003", "008"}
    interpretation_versions = {
        item.interpretation_id.rsplit(".", 1)[-1]: item.interpretation_version
        for item in manifest.interpretations
    }
    rule_versions = {
        item.rule.id.rsplit(".", 1)[-1]: item.rule.rule_version
        for item in result.compiled_rules
    }
    assert interpretation_versions == {
        f"{index:03d}": "0.2.0" if f"{index:03d}" in changed_suffixes else "0.1.0"
        for index in range(1, 13)
    }
    assert rule_versions == interpretation_versions

    rules = {item.rule.id: item.rule for item in result.compiled_rules}
    subj_001 = rules["IT.PIE.VDPMI2026.SUBJ.001"]
    assert "determinata o verificata secondo la definizione UE" in (
        subj_001.messages.pass_message
    )
    assert "dichiarata" not in " ".join(
        (subj_001.messages.pass_message, subj_001.messages.fail)
    )

    expected_locators = {
        "002": (
            "Art. 4, comma 1, lettera b), localizzazione della sede legale e/o "
            "unità locale operativa di intervento",
            "Art. 5, possibilità di coinvolgere più unità locali operative purché "
            "tutte localizzate in Piemonte",
        ),
        "003": (
            "Art. 4, comma 1, lettera b), attività e produttività della sede legale "
            "e/o unità locale operativa di intervento",
            "Art. 5, contesto dei progetti che coinvolgono più unità locali operative",
        ),
        "008": (
            "Art. 11, verifica della regolarità degli adempimenti previdenziali e assistenziali",
            "Art. 4, comma 1, lettera h), assenza di violazioni contributive ostative "
            "al rilascio del DURC",
            "Art. 8, Allegato G richiesto ai soggetti privi di posizione INPS/INAIL",
        ),
    }
    interpretations = {
        item.interpretation_id.rsplit(".", 1)[-1]: item
        for item in manifest.interpretations
    }
    for suffix in ("002", "003"):
        rule = rules[f"IT.PIE.VDPMI2026.SUBJ.{suffix}"]
        assert tuple(ref.locator for ref in rule.normative_references) == (
            expected_locators[suffix]
        )
        assert tuple(ref.locator for ref in interpretations[suffix].source_refs) == (
            expected_locators[suffix]
        )
        assert "sede" in " ".join(
            (
                rule.title,
                rule.messages.pass_message,
                rule.messages.fail,
                rule.messages.unknown,
                rule.messages.conflict,
            )
        ).casefold()
    assert "sede legale" not in expected_locators["002"][1].casefold()
    assert "attività" not in expected_locators["003"][1].casefold()
    assert "produttività" not in expected_locators["003"][1].casefold()

    subj_008 = rules["IT.PIE.VDPMI2026.SUBJ.008"]
    assert subj_008.fact_path == "applicant.contribution_requirement_is_satisfied"
    assert tuple(ref.locator for ref in subj_008.normative_references) == (
        expected_locators["008"]
    )
    assert tuple(ref.locator for ref in interpretations["008"].source_refs) == (
        expected_locators["008"]
    )

    for suffix, locators in expected_locators.items():
        raw = _load_with_restricted_safe_loader(f"tests/SUBJ-{suffix}.yaml")
        suite = EditorialRuleTestSuiteV0.model_validate(raw)
        assert all(
            tuple(ref.locator for ref in case.expected_result.normative_references)
            == locators
            for case in suite.cases
        )


def test_subj_008_covers_durc_and_allegato_g_qualification_paths() -> None:
    raw = _load_with_restricted_safe_loader("tests/SUBJ-008.yaml")
    suite = EditorialRuleTestSuiteV0.model_validate(raw)
    pass_cases = {
        case.test_case_id: case
        for case in suite.cases
        if case.expected_result.state is RuleState.PASS
    }
    assert set(pass_cases) == {"SUBJ.008.PASS", "SUBJ.008.PASS.ALLEGATO_G"}
    assert "DURC regolare" in pass_cases["SUBJ.008.PASS"].facts.facts[
        0
    ].observations[0].evidence.locator
    allegato_evidence = pass_cases[
        "SUBJ.008.PASS.ALLEGATO_G"
    ].facts.facts[0].observations[0].evidence
    normalized_locator = allegato_evidence.locator.casefold()
    for required_text in (
        "esito upstream qualificato e validato",
        "soggetto effettivamente privo di posizione inps/inail",
        "allegato g acquisito e validato",
        "esito complessivo true",
    ):
        assert required_text in normalized_locator
    assert allegato_evidence.source_type.value == "DOCUMENT"
    assert allegato_evidence.extraction_method.value == "DOCUMENT_EXTRACTED"


def test_all_real_suites_validate_convert_and_match_their_target_rules() -> None:
    result = validate_draft_rule_pack(PACK_ROOT)
    rules = {item.rule.id: item.rule for item in result.compiled_rules}
    global_case_ids: set[str] = set()
    global_evidence_ids: set[str] = set()

    for index in range(1, 13):
        raw = _load_with_restricted_safe_loader(f"tests/SUBJ-{index:03d}.yaml")
        suite = EditorialRuleTestSuiteV0.model_validate(raw)
        target_id = f"IT.PIE.VDPMI2026.SUBJ.{index:03d}"
        rule = rules[target_id]
        executable_rule = _as_executable_test_rule(rule)

        assert suite.pack_id == "IT.PIE.VDPMI2026"
        assert suite.pack_version == "0.2.1"
        assert len(suite.cases) == (5 if index == 8 else 4)
        assert {case.expected_result.state for case in suite.cases} == (
            REQUIRED_VECTOR_STATES
        )

        for case in suite.cases:
            assert case.test_case_id not in global_case_ids
            global_case_ids.add(case.test_case_id)
            assert case.rule_id == target_id
            assert case.rule_version == rule.rule_version
            assert case.expected_result.rule_id == target_id
            assert case.expected_result.rule_version == rule.rule_version
            assert case.expected_result.severity is rule.severity
            assert case.evaluation_context.as_of == "2026-10-22"
            assert case.expected_result.as_of == "2026-10-22"

            engine_context = case.evaluation_context.to_engine()
            engine_facts = case.facts.to_engine()
            engine_expected = case.expected_result.to_engine()
            case_evidence_ids = set(case.facts.evidence_ids)
            assert len(case_evidence_ids) == len(case.facts.evidence_ids)
            assert not global_evidence_ids.intersection(case_evidence_ids)
            global_evidence_ids.update(case_evidence_ids)
            assert engine_expected.expected == rule.expected
            assert engine_expected.normative_references == rule.normative_references
            expected_message = {
                RuleState.PASS: rule.messages.pass_message,
                RuleState.FAIL: rule.messages.fail,
                RuleState.UNKNOWN: rule.messages.unknown,
                RuleState.CONFLICT: rule.messages.conflict,
            }[engine_expected.state]
            assert engine_expected.message == expected_message
            assert evaluate_rule(executable_rule, engine_facts, engine_context) == (
                engine_expected
            )

            if engine_expected.state in {RuleState.PASS, RuleState.FAIL}:
                assert engine_expected.observed is not None
                assert case_evidence_ids
                assert set(engine_expected.used_evidence_ids) == case_evidence_ids
            elif engine_expected.state is RuleState.UNKNOWN:
                assert case.facts.facts == ()
                assert engine_expected.observed is None
                assert engine_expected.used_evidence_ids == ()
                assert engine_expected.conflicting_evidence_ids == ()
            elif engine_expected.state is RuleState.CONFLICT:
                assert len(case_evidence_ids) == 2
                assert set(engine_expected.used_evidence_ids) == case_evidence_ids
                assert set(engine_expected.conflicting_evidence_ids) == case_evidence_ids

            assert all(fact.path == rule.fact_path for fact in case.facts.facts)

    assert len(global_case_ids) == 49


def test_legacy_custom_vector_format_is_not_a_rule_test_suite() -> None:
    legacy = parse_editorial_yaml(
        b"rule_id: IT.PIE.VDPMI2026.SUBJ.001\nvectors: []\n",
        source_file="tests/legacy.yaml",
    )
    with pytest.raises(ValidationError):
        EditorialRuleTestSuiteV0.model_validate(legacy)


def test_rules_are_not_applicable_before_or_after_the_declared_period() -> None:
    result = validate_draft_rule_pack(PACK_ROOT)
    for compiled in result.compiled_rules:
        executable_rule = _as_executable_test_rule(compiled.rule)
        for as_of in (date(2026, 10, 21), date(2026, 12, 16)):
            outcome = evaluate_rule(
                executable_rule,
                FactSet(facts=()),
                EvaluationContext(
                    evaluation_id=f"TEMPORAL.{compiled.rule.id}.{as_of.isoformat()}",
                    as_of=as_of,
                ),
            )
            assert outcome.state is RuleState.NOT_APPLICABLE
            assert outcome.reason_code is ReasonCode.RULE_OUTSIDE_EFFECTIVE_PERIOD
            assert outcome.evaluation_stage is RuleEvaluationStage.TEMPORAL
            assert outcome.message == compiled.rule.messages.not_applicable
            assert outcome.used_evidence_ids == ()


@pytest.mark.parametrize(
    ("scenario", "rule_suffix", "values", "expected_state"),
    (
        ("ONE.UNIT.VALID", "002", (True,), RuleState.PASS),
        ("MULTIPLE.UNITS.ALL.VALID", "002", (True,), RuleState.PASS),
        ("ONE.UNIT.OUTSIDE.PIEMONTE", "002", (False,), RuleState.FAIL),
        ("ONE.UNIT.NOT.ACTIVE.PRODUCTIVE", "003", (False,), RuleState.FAIL),
        ("UNITS.INFORMATION.MISSING", "002", (), RuleState.UNKNOWN),
        ("UNITS.EVIDENCE.CONFLICT", "002", (True, False), RuleState.CONFLICT),
    ),
)
def test_qualified_project_unit_fact_scenarios(
    scenario: str,
    rule_suffix: str,
    values: tuple[bool, ...],
    expected_state: RuleState,
) -> None:
    result = validate_draft_rule_pack(PACK_ROOT)
    rule = next(
        item.rule
        for item in result.compiled_rules
        if item.rule.id == f"IT.PIE.VDPMI2026.SUBJ.{rule_suffix}"
    )
    outcome = evaluate_rule(
        _as_executable_test_rule(rule),
        _qualified_boolean_facts(rule.fact_path, values, scenario),
        EvaluationContext(evaluation_id=f"SCENARIO.{scenario}", as_of=date(2026, 10, 22)),
    )
    assert outcome.state is expected_state


def test_requirement_matrix_has_only_atomic_approved_dsl_scope() -> None:
    readme = (PACK_ROOT / "README.md").read_text(encoding="utf-8")
    normalized_readme = " ".join(readme.split())
    requirement_ids = re.findall(r"\| (RDR-[0-9]{3}) \|", readme)
    assert requirement_ids == [f"RDR-{index:03d}" for index in range(1, 51)]
    for required_text in (
        "Allegato 1 non è stato acquisito, sottoposto a hash, modellato o revisionato",
        "incremento di 5 punti percentuali",
        "premialità del 10%",
        "Nessuna delle due letture è codificata",
        "EvaluationContext.as_of",
        "data effettiva o pianificata",
        "nuova fonte e una nuova versione del pack",
        "fuori dal controllo snapshot",
        "Backlog editoriale non modellato come RDR",
    ):
        assert required_text in normalized_readme

    result = validate_draft_rule_pack(PACK_ROOT)
    rules = {item.rule.id: item.rule for item in result.compiled_rules}
    assert rules["IT.PIE.VDPMI2026.SUBJ.002"].fact_path == (
        "project.all_intervention_locations_are_in_piemonte"
    )
    assert rules["IT.PIE.VDPMI2026.SUBJ.003"].fact_path == (
        "project.all_intervention_locations_are_active_and_productive"
    )
    assert rules["IT.PIE.VDPMI2026.SUBJ.008"].fact_path == (
        "applicant.contribution_requirement_is_satisfied"
    )
    compiled_scope = " ".join(
        f"{rule.id} {rule.title} {rule.fact_path}" for rule in rules.values()
    ).casefold()
    assert not any(
        excluded in compiled_scope
        for excluded in ("ateco", "premial", "import", "spes", "collabor")
    )
