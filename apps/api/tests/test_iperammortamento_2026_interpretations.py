from __future__ import annotations

from pathlib import Path

from app.models.rules import LifecycleStatus
from app.api.rule_packs import DraftRulePackValidation, validate_draft_rule_pack
from app.api.rule_packs.canonical import pack_projection, semantic_sha256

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
EXPECTED_DECISION_RECORD_IDS = {
    "IT.NAT.IPERAMM2026.INT.SUBJ.001": (
        "d7c59f28ff12840b0243fae1b0c38d96a46af3d43463ca03a7db4ffd0a946958"
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.002": (
        "79618f1b32b3124a0608b05d25d534b24e2574bfbe1e175ff23b0a77956d2121"
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.003": (
        "5cf6ebab84cf9c60b6d7ab5876169aeea1ee1b8fce20477da753b335ee8fcbcb"
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.004": (
        "2f3ff39adec3b136fa4f6b68f6b702ac20548d308c5569a75af41b9b21ba179e"
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.005": (
        "42a3c4acde2f484507a3d19810bebff8f727fc45119092cbfdd1b3f6bf8af9e0"
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.006": (
        "0264e7912edd4931bedb787675d4c3156a84056f2c05028ba4a2e3daafcbfd4c"
    ),
    "IT.NAT.IPERAMM2026.INT.INV.001": (
        "4f000e995d5ef88c9244090a851585569481224eee0a49ed689b8458364146d1"
    ),
    "IT.NAT.IPERAMM2026.INT.INV.002": (
        "35db2bc41a10a09d0274ea08f6c5fcbf2ae3a15b1264cc9c6bd6f06750fd1de4"
    ),
    "IT.NAT.IPERAMM2026.INT.INV.003": (
        "68859ac42fec0b9f95f66e16fc4218a972dc83bc6cfa46d110c87020333a3f5d"
    ),
    "IT.NAT.IPERAMM2026.INT.INV.004": (
        "abe995fdfbf79235bf4ab256e8d656253de27dfeea2d180f43d09865b0b8be0a"
    ),
    "IT.NAT.IPERAMM2026.INT.INV.005": (
        "bd9dc5bdfa9a6834680ae49f6632f73dad0aa031df553d6273ba09d67b9420e0"
    ),
    "IT.NAT.IPERAMM2026.INT.TIME.001": (
        "c1cfb2de6b2cf54f0dda4b734abc846f6de25de8ef816643aef207dbba3a11c6"
    ),
}
AUTHORIZED_INTERPRETATION_CONTENT_SHA256 = {
    "IT.NAT.IPERAMM2026.INT.SUBJ.001": (
        "277faafbcba0fefc7a46d7a2b2973e8002becfbdab31538e0616180119ed0c44"
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.002": (
        "397060f7472bef7043eb7f9e6ec3ad780d38e5725a6e7963c5dd51ac23ef5f9e"
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.003": (
        "a6cef4aa22b14e7887ca95b6313c5dc004d5a398053185a3cfa0c5a100b45915"
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.004": (
        "529949e5777590680f32b61cf4879c71485e149f5954f74befd4114d7f933a1f"
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.005": (
        "2b35c58c79ea5d57c1db3a790cb560ef86ad2c9f59e2c2722578d2eb1231dc91"
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.006": (
        "c454556cbabef4dac55ddc014e5b5b808f2715967bb16c2ebb4bcd9375be05a2"
    ),
    "IT.NAT.IPERAMM2026.INT.INV.001": (
        "8467dd5045c7fb98a01c4b8c0647b1fe400128d05dcf318ec1a6dec3a4a37fef"
    ),
    "IT.NAT.IPERAMM2026.INT.INV.002": (
        "ff39ddc4a5f22add1380dcb2cac5177c504c72277db4be010f93c30ebf4ef625"
    ),
    "IT.NAT.IPERAMM2026.INT.INV.003": (
        "df2b279df2bb445bd492c8736f0425ea7912388764405749c87d8c52e8c13ac6"
    ),
    "IT.NAT.IPERAMM2026.INT.INV.004": (
        "77035e313e19ad59218d477f74fa4d4e8a815e80e59c33799b464bdb0a442d47"
    ),
    "IT.NAT.IPERAMM2026.INT.INV.005": (
        "604999f352743ecb0526e95a656fb11b32c14918b85472a02123dbc884f99b7e"
    ),
    "IT.NAT.IPERAMM2026.INT.TIME.001": (
        "021e0f9fc0dac168ab9577c9ac30370c236062f524d86ff965dc827f811393af"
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


def test_interpretation_registry_is_exact_approved_and_pack_remains_non_executable() -> None:
    validation = _load_validation()
    manifest = validation.manifest
    assert manifest is not None

    assert manifest.pack_version == "0.3.0"
    assert manifest.measure_version == "LEGAL_BASELINE_2026-07-20"
    assert tuple(item.interpretation_id for item in manifest.interpretations) == tuple(
        EXPECTED_INTERPRETATIONS
    )
    assert all(
        item.status.value == "APPROVED"
        and item.authored_by == "YEPA_RESEARCH_GIANLUCA_LAMMINO"
        and item.reviewed_by == "YEPA_RESEARCH_LLM_REVIEWER"
        and item.decision_record_id
        == EXPECTED_DECISION_RECORD_IDS[item.interpretation_id]
        for item in manifest.interpretations
    )
    assert len(
        {item.decision_record_id for item in manifest.interpretations}
    ) == len(EXPECTED_DECISION_RECORD_IDS)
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
    assert len(manifest.rule_files) == 17
    assert len(manifest.test_vector_files) == 18
    assert len(validation.compiled_rules) == 17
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


def test_authorized_interpretation_content_is_semantically_unchanged() -> None:
    manifest = _load_validation().manifest
    assert manifest is not None

    actual = {
        item.interpretation_id: semantic_sha256(
            item.model_dump(
                mode="python",
                exclude={"status", "reviewed_by", "decision_record_id"},
            )
        )
        for item in manifest.interpretations
    }
    assert actual == AUTHORIZED_INTERPRETATION_CONTENT_SHA256


def test_semantic_change_is_limited_to_authorized_application_fields() -> None:
    validation = _load_validation()
    manifest = validation.manifest
    assert manifest is not None

    pre_application = manifest.model_copy(
        update={
            "pack_version": "0.2.2",
            "rule_files": (),
            "test_vector_files": (),
            "interpretations": tuple(
                item.model_copy(
                    update={
                        "status": LifecycleStatus.DRAFT,
                        "reviewed_by": None,
                        "decision_record_id": None,
                    }
                )
                for item in manifest.interpretations
            ),
        }
    )
    assert semantic_sha256(
        pack_projection(pre_application, ())
    ) == "863035ac53bf76c94a962514d7dbb3c9f66e25dcdc3133643748a87fe0b06dd4"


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
    assert item.status.value == "APPROVED"
    assert item.reviewed_by == "YEPA_RESEARCH_LLM_REVIEWER"
    assert item.decision_record_id == EXPECTED_DECISION_RECORD_IDS[item.interpretation_id]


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
    assert item.status.value == "APPROVED"
    assert item.reviewed_by == "YEPA_RESEARCH_LLM_REVIEWER"
    assert item.decision_record_id == EXPECTED_DECISION_RECORD_IDS[item.interpretation_id]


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
    assert temporal.status.value == "APPROVED"
    assert temporal.reviewed_by == "YEPA_RESEARCH_LLM_REVIEWER"
    assert temporal.decision_record_id == EXPECTED_DECISION_RECORD_IDS[
        temporal.interpretation_id
    ]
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
        "12 interpretazioni di pre-ammissibilità `APPROVED`",
        "guardrail negativo",
        "non include interconnessione, entrata in funzione o procedura GSE",
        "17 regole editoriali atomiche",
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
