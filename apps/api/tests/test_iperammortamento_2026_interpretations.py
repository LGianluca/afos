from __future__ import annotations

from pathlib import Path

from app.rule_packs import DraftRulePackValidation, validate_draft_rule_pack

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
PACK_ROOT = (
    REPOSITORY_ROOT
    / "rule-packs"
    / "it"
    / "national"
    / "iperammortamento-2026-2028"
)
README_PATH = PACK_ROOT / "README.md"
ARCHITECTURE_PATH = (
    REPOSITORY_ROOT
    / "docs"
    / "architecture"
    / "iperammortamento-2026-interpretations-v0.md"
)

LAW_KEY = (
    "IT.NAT.IPERAMM2026.L199.COMMI427-436",
    "GU_25G00212_30.12.2025_COMMI_427-436",
)
AMENDMENT_KEY = (
    "IT.NAT.IPERAMM2026.DL38-L88.ART7",
    "GU_26A02590_22.05.2026_ARTICOLO_7",
)
DECREE_KEY = (
    "IT.NAT.IPERAMM2026.DI.2026-05-07",
    "MIMIT_07.05.2026_CC_778",
)

EXPECTED_INTERPRETATIONS: dict[str, tuple[str, ...]] = {
    "IT.NAT.IPERAMM2026.INT.SUBJ.001": ("SUBJ.001",),
    "IT.NAT.IPERAMM2026.INT.SUBJ.002": ("SUBJ.002",),
    "IT.NAT.IPERAMM2026.INT.SUBJ.003": ("SUBJ.003",),
    "IT.NAT.IPERAMM2026.INT.SUBJ.004": ("SUBJ.004",),
    "IT.NAT.IPERAMM2026.INT.SUBJ.005": ("SUBJ.005",),
    "IT.NAT.IPERAMM2026.INT.SUBJ.006": ("SUBJ.006",),
    "IT.NAT.IPERAMM2026.INT.INV.001": ("INV.001",),
    "IT.NAT.IPERAMM2026.INT.INV.002": ("INV.002",),
    "IT.NAT.IPERAMM2026.INT.INV.003": ("INV.003",),
    "IT.NAT.IPERAMM2026.INT.INV.004": ("INV.004",),
    "IT.NAT.IPERAMM2026.INT.INV.005": ("INV.005",),
    "IT.NAT.IPERAMM2026.INT.TIME.001": ("TIME.001",),
}


def _load_validation() -> DraftRulePackValidation:
    validation = validate_draft_rule_pack(PACK_ROOT)
    assert type(validation) is DraftRulePackValidation
    assert validation.manifest is not None
    return validation


def test_interpretation_registry_is_exact_draft_only_and_non_executable() -> None:
    validation = _load_validation()
    manifest = validation.manifest
    assert manifest is not None

    assert manifest.pack_version == "0.2.0"
    assert tuple(item.interpretation_id for item in manifest.interpretations) == tuple(
        EXPECTED_INTERPRETATIONS
    )
    assert all(
        item.interpretation_version == "0.1.0"
        and item.status.value == "DRAFT"
        and item.authored_by == "YEPA_RESEARCH_GIANLUCA_LAMMINO"
        and item.reviewed_by is None
        and item.decision_record_id is None
        for item in manifest.interpretations
    )
    assert manifest.rule_files == ()
    assert manifest.test_vector_files == ()
    assert validation.compiled_rules == ()
    assert validation.report.is_publishable is False
    assert validation.report.is_executable is False


def test_every_interpretation_source_ref_resolves_exactly() -> None:
    manifest = _load_validation().manifest
    assert manifest is not None
    source_keys = {
        (source.source_id, source.source_version)
        for source in manifest.normative_sources
    }

    assert len(manifest.normative_sources) == 7
    for interpretation in manifest.interpretations:
        assert interpretation.source_refs
        assert all(reference.locator.strip() for reference in interpretation.source_refs)
        assert all(
            (reference.source_id, reference.source_version) in source_keys
            for reference in interpretation.source_refs
        )


def test_interpretations_are_atomically_separated() -> None:
    manifest = _load_validation().manifest
    assert manifest is not None
    by_id = {item.interpretation_id: item for item in manifest.interpretations}

    assert "novità" in by_id["IT.NAT.IPERAMM2026.INT.INV.001"].rationale
    assert "strumentalità" in by_id["IT.NAT.IPERAMM2026.INT.INV.002"].rationale
    assert "lega ciascun bene" in by_id["IT.NAT.IPERAMM2026.INT.INV.003"].rationale
    assert "routing" in by_id["IT.NAT.IPERAMM2026.INT.INV.004"].rationale

    safety = by_id["IT.NAT.IPERAMM2026.INT.SUBJ.005"]
    contributions = by_id["IT.NAT.IPERAMM2026.INT.SUBJ.006"]
    assert "sicurezza" in safety.source_refs[0].locator
    assert "previdenziali e assistenziali" in contributions.source_refs[0].locator


def test_inv_005_is_a_negative_guardrail_bound_to_both_legal_versions() -> None:
    manifest = _load_validation().manifest
    assert manifest is not None
    by_id = {item.interpretation_id: item for item in manifest.interpretations}
    guardrail = by_id["IT.NAT.IPERAMM2026.INT.INV.005"]

    assert tuple(
        (reference.source_id, reference.source_version)
        for reference in guardrail.source_refs
    ) == (LAW_KEY, AMENDMENT_KEY)
    assert "non è un requisito" in guardrail.rationale
    assert "non deve generare una futura regola territoriale" in guardrail.rationale

    other_payload = " ".join(
        item.model_dump_json()
        for item in manifest.interpretations
        if item.interpretation_id != guardrail.interpretation_id
    )
    assert "UE o SEE" not in other_payload
    assert "Unione europea" not in other_payload
    assert "Spazio economico europeo" not in other_payload


def test_time_001_has_one_temporal_predicate_and_two_explicit_date_routes() -> None:
    manifest = _load_validation().manifest
    assert manifest is not None
    by_id = {item.interpretation_id: item for item in manifest.interpretations}
    temporal = by_id["IT.NAT.IPERAMM2026.INT.TIME.001"]

    assert tuple(
        (reference.source_id, reference.source_version)
        for reference in temporal.source_refs
    ) == (LAW_KEY, DECREE_KEY, DECREE_KEY)
    assert "intervallo inclusivo" in temporal.rationale
    assert "articolo 109, commi 1 e 2, TUIR" in temporal.rationale
    assert "investimenti FER coincide con la data di fine lavori" in temporal.rationale
    assert "Interconnessione, entrata in funzione e adempimenti GSE" in (
        temporal.rationale
    )


def test_documentation_records_scope_evidence_and_handoff_boundaries() -> None:
    readme = " ".join(README_PATH.read_text(encoding="utf-8").split())
    architecture = " ".join(
        ARCHITECTURE_PATH.read_text(encoding="utf-8").split()
    )

    for statement in (
        "dato dichiarato dall'impresa",
        "evidenza documentale identificata e versionata",
        "classificazione tecnica",
        "calcolo quantitativo",
        "procedura GSE",
        "controlli post-fruizione",
        "nessun fact path sul paese di produzione",
        "interconnessione, entrata in funzione, comunicazione di completamento",
    ):
        assert statement in architecture

    for statement in (
        "12 interpretazioni di pre-ammissibilità `DRAFT`",
        "guardrail negativo",
        "non include interconnessione, entrata in funzione o procedura GSE",
        "regole e test vector assenti",
    ):
        assert statement in readme
