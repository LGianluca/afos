from __future__ import annotations

from pathlib import Path

from app.rule_packs import DraftRulePackValidation, validate_draft_rule_pack
from app.rule_packs.canonical import semantic_sha256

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
CORRECTIONS_ARCHITECTURE_PATH = (
    REPOSITORY_ROOT
    / "docs"
    / "architecture"
    / "iperammortamento-2026-editorial-review-corrections-v0.md"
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
TUIR_KEY = (
    "IT.NAT.IPERAMM2026.TUIR.ART109",
    "NORMATTIVA_DPR917_ART109_VIGENTE_2026-07-20",
)
TUIR_LOCATOR = (
    "Articolo 109, comma 1 e comma 2, lettere a) e b), testo vigente al "
    "20 luglio 2026"
)
TIME_TITLE = "Completamento dell'investimento nel periodo agevolato"
TIME_RATIONALE = (
    "L'unico requisito temporale qui rappresentato è che la data di completamento "
    "qualificata ricada nell'intervallo inclusivo; per i beni degli allegati IV e V "
    "la data è determinata secondo l'articolo 109, commi 1 e 2, TUIR, mentre per gli "
    "investimenti FER coincide con la data di fine lavori definita dal decreto. "
    "Interconnessione, entrata in funzione e adempimenti GSE restano condizioni "
    "distinte e non sono condensati in questa interpretazione."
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
UNCHANGED_INTERPRETATION_SHA256 = {
    "IT.NAT.IPERAMM2026.INT.SUBJ.001": (
        "09a1886862f6e09f427373ba63b4f45da7dc77e4d78a03a74b9bf5fd556e85a2"
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.003": (
        "626fa9e6a62ba569b26b0fc0faed5c96dfecff9a4c038d2ba4aeaef721b5797d"
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.004": (
        "0ac3dc7045f55356493bd2a3016597832a1855b43447b86201a7be1f4f89c698"
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.005": (
        "b50de6232a9ac4c95eb789afc1b53fefa5650f3b028e624a08f30d3dde1949fd"
    ),
    "IT.NAT.IPERAMM2026.INT.INV.001": (
        "0fa28f939bf25fe08f5f75a56f5539b152fe94baadaec4dce227a4f62ea2f9c5"
    ),
    "IT.NAT.IPERAMM2026.INT.INV.002": (
        "b8cf8c94b7b857f1813d653d1ee476c5c6692802fd7ec69e345a9b1735325311"
    ),
    "IT.NAT.IPERAMM2026.INT.INV.003": (
        "fa5ba15c62c6edfdbeb5dedb5eb95ea494bb514c1f9b910750a8494f0a07a2c1"
    ),
    "IT.NAT.IPERAMM2026.INT.INV.004": (
        "c55033344d9aaa1e84d95521665bdd608a97ec7e0de909420c5994e954436bb7"
    ),
    "IT.NAT.IPERAMM2026.INT.INV.005": (
        "f6d198ead220a9bcc7c74e6818573ec28dc2a67a3ce101d3f96722520ee40d67"
    ),
    "IT.NAT.IPERAMM2026.INT.TIME.001": (
        "b8516aaf1d758b675d7831a17d0dea28083b2884f9510f00a0ac92ce14065c15"
    ),
}

SUBJ_002_TITLE = (
    "Definizione e localizzazione della struttura produttiva nel territorio "
    "dello Stato"
)
SUBJ_002_RATIONALE = (
    "La struttura produttiva ubicata nel territorio dello Stato è un sito costituito "
    "da una o più unità locali o stabilimenti insistenti sulla medesima particella "
    "catastale o su particelle contigue, finalizzato alla produzione di beni o "
    "all'erogazione di servizi e dotato di autonomia tecnico-funzionale e "
    "organizzativa. Questa definizione e la sua localizzazione restano distinte dalla "
    "localizzazione degli investimenti FER disciplinata dall'articolo 8, che ammette, "
    "alle condizioni applicabili, beni sulle particelle della struttura, su particelle "
    "differenti collegate tramite POD esistenti riconducibili alla medesima struttura "
    "oppure, per l'autoconsumo a distanza, nella medesima zona di mercato; tali "
    "alternative richiedono una valutazione separata e fail-closed."
)
SUBJ_006_TITLE = (
    "Corretto adempimento degli obblighi di versamento dei contributi previdenziali "
    "e assistenziali a favore dei lavoratori"
)
SUBJ_006_RATIONALE = (
    "La spettanza è subordinata al corretto adempimento degli obblighi di versamento "
    "dei contributi previdenziali e assistenziali a favore dei lavoratori, condizione "
    "autonoma e distinta dal rispetto delle normative sulla sicurezza nei luoghi di "
    "lavoro. Il requisito non comprende genericamente ogni obbligo contributivo, "
    "fiscale o amministrativo; deve essere qualificato sulla base di evidenze "
    "pertinenti e, in loro assenza, resta UNKNOWN. DURC o documenti analoghi possono "
    "costituire evidenza operativa futura, ma non sostituiscono né ampliano il "
    "perimetro normativo."
)


def _load_validation() -> DraftRulePackValidation:
    validation = validate_draft_rule_pack(PACK_ROOT)
    assert type(validation) is DraftRulePackValidation
    assert validation.manifest is not None
    return validation


def test_interpretation_registry_is_exact_draft_only_and_non_executable() -> None:
    validation = _load_validation()
    manifest = validation.manifest
    assert manifest is not None

    assert manifest.pack_version == "0.2.2"
    assert manifest.measure_version == "LEGAL_BASELINE_2026-07-20"
    assert tuple(item.interpretation_id for item in manifest.interpretations) == tuple(
        EXPECTED_INTERPRETATIONS
    )
    assert all(
        item.status.value == "DRAFT"
        and item.authored_by == "YEPA_RESEARCH_GIANLUCA_LAMMINO"
        and item.reviewed_by is None
        and item.decision_record_id is None
        for item in manifest.interpretations
    )
    versions = {
        item.interpretation_id: item.interpretation_version
        for item in manifest.interpretations
    }
    corrected_versions = {
        "IT.NAT.IPERAMM2026.INT.SUBJ.002": "0.1.1",
        "IT.NAT.IPERAMM2026.INT.SUBJ.006": "0.1.1",
        "IT.NAT.IPERAMM2026.INT.TIME.001": "0.1.1",
    }
    assert {key: versions[key] for key in corrected_versions} == corrected_versions
    assert all(
        version == "0.1.0"
        for interpretation_id, version in versions.items()
        if interpretation_id not in corrected_versions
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

    assert len(manifest.normative_sources) == 8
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


def test_other_ten_interpretations_are_semantically_unchanged() -> None:
    manifest = _load_validation().manifest
    assert manifest is not None

    actual = {
        item.interpretation_id: semantic_sha256(item.model_dump(mode="python"))
        for item in manifest.interpretations
        if item.interpretation_id
        not in {
            "IT.NAT.IPERAMM2026.INT.SUBJ.002",
            "IT.NAT.IPERAMM2026.INT.SUBJ.006",
        }
    }
    assert actual == UNCHANGED_INTERPRETATION_SHA256


def test_subj_002_preserves_structure_definition_and_separates_fer_siting() -> None:
    manifest = _load_validation().manifest
    assert manifest is not None
    item = next(
        item
        for item in manifest.interpretations
        if item.interpretation_id == "IT.NAT.IPERAMM2026.INT.SUBJ.002"
    )

    assert item.interpretation_version == "0.1.1"
    assert item.title == SUBJ_002_TITLE
    assert item.rationale == SUBJ_002_RATIONALE
    assert tuple(
        (reference.source_id, reference.source_version)
        for reference in item.source_refs
    ) == (LAW_KEY, DECREE_KEY, DECREE_KEY)
    assert tuple(reference.locator for reference in item.source_refs) == (
        "Articolo 1, comma 427, strutture produttive ubicate nel territorio dello Stato",
        "Articolo 1, comma 1, lettera m), definizione di struttura produttiva",
        "Articolo 8, comma 1, alternative di localizzazione degli investimenti FER "
        "distinte dalla definizione della struttura produttiva",
    )
    for statement in (
        "un sito costituito da una o più unità locali o stabilimenti",
        "medesima particella catastale o su particelle contigue",
        "produzione di beni o all'erogazione di servizi",
        "autonomia tecnico-funzionale e organizzativa",
        "particelle differenti collegate tramite POD esistenti",
        "medesima zona di mercato",
        "valutazione separata e fail-closed",
    ):
        assert statement in item.rationale
    assert "gli investimenti FER devono insistere" not in item.rationale
    assert item.status.value == "DRAFT"
    assert item.reviewed_by is None
    assert item.decision_record_id is None


def test_subj_006_is_narrowly_bound_to_worker_social_contributions() -> None:
    manifest = _load_validation().manifest
    assert manifest is not None
    item = next(
        item
        for item in manifest.interpretations
        if item.interpretation_id == "IT.NAT.IPERAMM2026.INT.SUBJ.006"
    )

    assert item.interpretation_version == "0.1.1"
    assert item.title == SUBJ_006_TITLE
    assert item.rationale == SUBJ_006_RATIONALE
    assert tuple(
        (reference.source_id, reference.source_version)
        for reference in item.source_refs
    ) == (LAW_KEY,)
    assert item.source_refs[0].locator.endswith(
        "contributi previdenziali e assistenziali a favore dei lavoratori"
    )
    assert "distinta dal rispetto delle normative sulla sicurezza" in item.rationale
    assert "non comprende genericamente ogni obbligo contributivo" in item.rationale
    assert "fiscale o amministrativo" in item.rationale
    assert "resta UNKNOWN" in item.rationale
    assert "DURC" in item.rationale
    assert item.status.value == "DRAFT"
    assert item.reviewed_by is None
    assert item.decision_record_id is None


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
    ) == (LAW_KEY, DECREE_KEY, DECREE_KEY, TUIR_KEY)
    assert temporal.source_refs[-1].locator == TUIR_LOCATOR
    assert temporal.title == TIME_TITLE
    assert temporal.rationale == TIME_RATIONALE
    assert temporal.status.value == "DRAFT"
    assert temporal.reviewed_by is None
    assert temporal.decision_record_id is None
    assert "intervallo inclusivo" in temporal.rationale
    assert "investimenti FER coincide con la data di fine lavori" in temporal.rationale
    assert "Interconnessione, entrata in funzione e adempimenti GSE" in (
        temporal.rationale
    )


def test_documentation_records_scope_evidence_and_handoff_boundaries() -> None:
    readme = " ".join(README_PATH.read_text(encoding="utf-8").split())
    architecture = " ".join(
        ARCHITECTURE_PATH.read_text(encoding="utf-8").split()
    )
    corrections = " ".join(
        CORRECTIONS_ARCHITECTURE_PATH.read_text(encoding="utf-8").split()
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

    for statement in (
        "10 `APPROVED`, 2 `CHANGES_REQUESTED`, 0 `REJECTED`",
        "SUBJ.002",
        "SUBJ.006",
        "nessuna delle dieci decisioni `APPROVED`",
        "nuovo packet editoriale completo",
        "Nessun application plan",
        "fuori dal repository Git",
    ):
        assert statement in corrections
