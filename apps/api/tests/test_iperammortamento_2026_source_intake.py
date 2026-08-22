from __future__ import annotations

import hashlib
import re
import socket
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import pytest

from app.api.rule_packs import (
    DraftRulePackManifest,
    DraftRulePackValidation,
    NormativeSource,
    validate_draft_rule_pack,
)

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
    / "iperammortamento-2026-source-intake-v0.md"
)
TIME_SOURCE_ARCHITECTURE_PATH = (
    REPOSITORY_ROOT
    / "docs"
    / "architecture"
    / "iperammortamento-2026-time-source-intake-v0.md"
)

LAW_URL = (
    "https://www.gazzettaufficiale.it/atto/serie_generale/caricaArticolo"
    "?art.codiceRedazionale=25G00212&art.dataPubblicazioneGazzetta=2025-12-30"
    "&art.flagTipoArticolo=0&art.idArticolo=1&art.idGruppo=1&art.idSottoArticolo=1"
    "&art.idSottoArticolo1=10&art.progressivo=5&art.versione=1"
)
ANNEX_IV_URL = (
    "https://www.gazzettaufficiale.it/atto/serie_generale/caricaArticolo"
    "?art.codiceRedazionale=25G00212&art.dataPubblicazioneGazzetta=2025-12-30"
    "&art.flagTipoArticolo=4&art.idArticolo=1&art.idGruppo=3&art.idSottoArticolo=1"
    "&art.idSottoArticolo1=10&art.progressivo=0&art.versione=1"
)
ANNEX_V_URL = (
    "https://www.gazzettaufficiale.it/atto/serie_generale/caricaArticolo"
    "?art.codiceRedazionale=25G00212&art.dataPubblicazioneGazzetta=2025-12-30"
    "&art.flagTipoArticolo=5&art.idArticolo=1&art.idGruppo=3&art.idSottoArticolo=1"
    "&art.idSottoArticolo1=10&art.progressivo=0&art.versione=1"
)
ARTICLE_7_URL = (
    "https://www.gazzettaufficiale.it/atto/serie_generale/caricaArticolo"
    "?art.codiceRedazionale=26A02590&art.dataPubblicazioneGazzetta=2026-05-22"
    "&art.flagTipoArticolo=0&art.idArticolo=7&art.idGruppo=1&art.idSottoArticolo=1"
    "&art.idSottoArticolo1=10&art.progressivo=0&art.versione=1"
)
INTERMINISTERIAL_DECREE_URL = (
    "https://www.mimit.gov.it/images/stories/normativa/allegati/"
    "Decreto_-_Iperammortamento_2026_-nf.pdf"
)
JUNE_DIRECTORIAL_DECREE_URL = (
    "https://www.mimit.gov.it/images/stories/normativa/allegati/"
    "Decreto_direttoriale_-_apertura_piattaforma_iperammortamento_2026_-nf.pdf"
)
JULY_DIRECTORIAL_DECREE_URL = (
    "https://www.mimit.gov.it/images/stories/normativa/"
    "mimit.AOO_PI.REGISTRO_UFFICIALEI.0054927.20-07-2026_-nf_2.pdf"
)
TUIR_ARTICLE_109_URL = (
    "https://www.normattiva.it/uri-res/N2Ls?"
    "urn:nir:presidente.repubblica:decreto:1986-12-22;917"
    "~art109!vig=2026-07-20"
)

EXPECTED_SOURCES: dict[str, dict[str, str]] = {
    "IT.NAT.IPERAMM2026.L199.COMMI427-436": {
        "source_id": "IT.NAT.IPERAMM2026.L199.COMMI427-436",
        "source_version": "GU_25G00212_30.12.2025_COMMI_427-436",
        "title": "Legge 30 dicembre 2025, n. 199 - articolo 1, commi 427-436",
        "source_type": "OFFICIAL_DOCUMENT",
        "official_uri": LAW_URL,
        "publication_date": "2025-12-30",
        "retrieved_at": "2026-08-10T13:20:31+02:00",
        "content_sha256": "76e2a4fcf40fa4d1c0a8aca585d565bc8375ca49c91f38be7b63581053d3c639",
        "verification_status": "VERIFIED",
    },
    "IT.NAT.IPERAMM2026.L199.ALLEGATO-IV": {
        "source_id": "IT.NAT.IPERAMM2026.L199.ALLEGATO-IV",
        "source_version": "GU_25G00212_30.12.2025_ALLEGATO_IV",
        "title": "Legge 30 dicembre 2025, n. 199 - Allegato IV",
        "source_type": "OFFICIAL_DOCUMENT",
        "official_uri": ANNEX_IV_URL,
        "publication_date": "2025-12-30",
        "retrieved_at": "2026-08-10T13:20:31+02:00",
        "content_sha256": "56dc1c8fe9d32699d637a1623d8cadfacf11b9d631c03e8a0cd71e44c1b22f21",
        "verification_status": "VERIFIED",
    },
    "IT.NAT.IPERAMM2026.L199.ALLEGATO-V": {
        "source_id": "IT.NAT.IPERAMM2026.L199.ALLEGATO-V",
        "source_version": "GU_25G00212_30.12.2025_ALLEGATO_V",
        "title": "Legge 30 dicembre 2025, n. 199 - Allegato V",
        "source_type": "OFFICIAL_DOCUMENT",
        "official_uri": ANNEX_V_URL,
        "publication_date": "2025-12-30",
        "retrieved_at": "2026-08-10T13:20:31+02:00",
        "content_sha256": "cf078cdf2cb78029f1d3ad21edb9211513cb4131a40b3f80c52bc1d96bba82e8",
        "verification_status": "VERIFIED",
    },
    "IT.NAT.IPERAMM2026.DL38-L88.ART7": {
        "source_id": "IT.NAT.IPERAMM2026.DL38-L88.ART7",
        "source_version": "GU_26A02590_22.05.2026_ARTICOLO_7",
        "title": (
            "Decreto-legge 27 marzo 2026, n. 38, coordinato con legge 22 maggio "
            "2026, n. 88 - articolo 7"
        ),
        "source_type": "OFFICIAL_DOCUMENT",
        "official_uri": ARTICLE_7_URL,
        "publication_date": "2026-05-22",
        "retrieved_at": "2026-08-10T13:20:31+02:00",
        "content_sha256": "02da8f3dfbf1975a97f73e0e2035798bb1b64ad4762259dd0d41ff39078fabea",
        "verification_status": "VERIFIED",
    },
    "IT.NAT.IPERAMM2026.TUIR.ART109": {
        "source_id": "IT.NAT.IPERAMM2026.TUIR.ART109",
        "source_version": "NORMATTIVA_DPR917_ART109_VIGENTE_2026-07-20",
        "title": "D.P.R. 22 dicembre 1986, n. 917 - articolo 109, commi 1 e 2",
        "source_type": "OFFICIAL_DOCUMENT",
        "official_uri": TUIR_ARTICLE_109_URL,
        "publication_date": "1986-12-31",
        "retrieved_at": "2026-08-11T09:42:26+02:00",
        "content_sha256": (
            "6b24cbe49f2cd052bcaf5a87082af344feed0d0808d6e75f783d4b26f80a2d91"
        ),
        "verification_status": "VERIFIED",
    },
    "IT.NAT.IPERAMM2026.DI.2026-05-07": {
        "source_id": "IT.NAT.IPERAMM2026.DI.2026-05-07",
        "source_version": "MIMIT_07.05.2026_CC_778",
        "title": (
            "Decreto interministeriale 7 maggio 2026 - modalità attuative "
            "dell'Iperammortamento"
        ),
        "source_type": "OFFICIAL_DOCUMENT",
        "official_uri": INTERMINISTERIAL_DECREE_URL,
        "publication_date": "2026-06-11",
        "retrieved_at": "2026-08-10T13:20:31+02:00",
        "content_sha256": "711b70ffeca4a01c6f39c4012734cf65b2d0149b6128804deb9a03830cd4a749",
        "verification_status": "VERIFIED",
    },
    "IT.NAT.IPERAMM2026.DD.2026-06-10": {
        "source_id": "IT.NAT.IPERAMM2026.DD.2026-06-10",
        "source_version": "MIMIT_PROTOCOL_0043378_11.06.2026",
        "title": (
            "Decreto direttoriale 10 giugno 2026 - apertura delle comunicazioni "
            "preventive"
        ),
        "source_type": "OFFICIAL_DOCUMENT",
        "official_uri": JUNE_DIRECTORIAL_DECREE_URL,
        "publication_date": "2026-06-11",
        "retrieved_at": "2026-08-10T13:20:31+02:00",
        "content_sha256": "03efd725cd2d84dcabdf36f6cf6ea71fd77f8e6bb0dacced798e322b84d949ea",
        "verification_status": "VERIFIED",
    },
    "IT.NAT.IPERAMM2026.DD.2026-07-20": {
        "source_id": "IT.NAT.IPERAMM2026.DD.2026-07-20",
        "source_version": "MIMIT_PROTOCOL_0054927_20.07.2026",
        "title": (
            "Decreto direttoriale 20 luglio 2026 - apertura delle comunicazioni "
            "di conferma"
        ),
        "source_type": "OFFICIAL_DOCUMENT",
        "official_uri": JULY_DIRECTORIAL_DECREE_URL,
        "publication_date": "2026-07-21",
        "retrieved_at": "2026-08-10T13:20:31+02:00",
        "content_sha256": "9627a48c5c71a06d2149a1db3abcc908fa9e36d136e0fa859f55fc396ba91df3",
        "verification_status": "VERIFIED",
    },
}
EXPECTED_SEMANTIC_SHA256 = (
    "c2635d29f90af0940ce78ebf910e53e6f24993e4a8d91d4102fd227b6c5d6d90"
)
EXPECTED_MANIFEST_RAW_SHA256 = (
    "3330aa449cb3cc0bb30a8ffe533d04da54407d6b59c114bb20104b1142f2dc02"
)
EXPECTED_RULE_BASENAMES = (
    "INV-001.yaml",
    "INV-002.yaml",
    "INV-003.yaml",
    "INV-004.yaml",
    "SUBJ-001.yaml",
    "SUBJ-002-FER.yaml",
    "SUBJ-002-ITALY.yaml",
    "SUBJ-002-STRUCTURE.yaml",
    "SUBJ-003-PROCEDURE.yaml",
    "SUBJ-003-PROCEEDING.yaml",
    "SUBJ-004.yaml",
    "SUBJ-005.yaml",
    "SUBJ-006.yaml",
    "TIME-001-END.yaml",
    "TIME-001-FER.yaml",
    "TIME-001-START.yaml",
    "TIME-001-TUIR.yaml",
)
EXPECTED_RULE_PATHS = tuple(f"rules/{name}" for name in EXPECTED_RULE_BASENAMES)
EXPECTED_DIRECT_SUITE_PATHS = tuple(
    f"tests/{name}" for name in EXPECTED_RULE_BASENAMES
)
EXPECTED_TEST_PATHS = ("tests/AGGREGATE.yaml", *EXPECTED_DIRECT_SUITE_PATHS)
EXPECTED_PACK_FILES = (
    "README.md",
    "manifest.yaml",
    *EXPECTED_RULE_PATHS,
    *EXPECTED_TEST_PATHS,
)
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
ALLOWED_AUTHORITIES = {
    "www.gazzettaufficiale.it",
    "www.mimit.gov.it",
    "www.normattiva.it",
}
EXPECTED_DOCUMENTED_LOCATORS = (
    "art. 1, commi 427-436, testo originario e non consolidato",
    "Allegato IV alla legge n. 199/2025",
    "Allegato V alla legge n. 199/2025",
    "art. 7 del d.l. n. 38/2026 coordinato con legge n. 88/2026",
    "art. 109, comma 1 e comma 2, lettere a) e b), testo vigente al 20-07-2026",
    "decreto e Allegato 1; modalità attuative",
    "decreto, protocollo dell'11-06 separato; comunicazioni preventive",
    "decreto e protocollo del 20-07; comunicazioni di conferma",
)


def _load_draft_pack() -> DraftRulePackValidation:
    validation = validate_draft_rule_pack(PACK_ROOT)
    assert type(validation) is DraftRulePackValidation
    assert type(validation.manifest) is DraftRulePackManifest
    assert all(
        type(source) is NormativeSource
        for source in validation.manifest.normative_sources
    )

    round_tripped = DraftRulePackValidation.model_validate_json(
        validation.model_dump_json()
    )
    assert type(round_tripped) is DraftRulePackValidation
    assert round_tripped == validation
    return validation


def test_manifest_loads_through_product_draft_validator() -> None:
    manifest_bytes = (PACK_ROOT / "manifest.yaml").read_bytes()
    validation = _load_draft_pack()
    manifest = validation.manifest

    assert manifest.schema_version == "afos.rule-pack/v0"
    assert manifest.pack_id == "IT.NAT.IPERAMM2026"
    assert manifest.pack_version == "0.3.0"
    assert manifest.measure_id == "IT.NAT.IPERAMM2026"
    assert manifest.measure_version == "LEGAL_BASELINE_2026-07-20"
    assert manifest.lifecycle_status == "DRAFT"
    assert manifest.binding_level == "UNVALIDATED"
    assert len(manifest.interpretations) == 12
    assert all(
        item.status.value == "APPROVED"
        and item.reviewed_by == "YEPA_RESEARCH_LLM_REVIEWER"
        and item.decision_record_id
        == EXPECTED_DECISION_RECORD_IDS[item.interpretation_id]
        for item in manifest.interpretations
    )
    assert len(validation.compiled_rules) == 17
    assert validation.report.is_structurally_valid is True
    assert validation.report.publication_gate_evaluated is False
    assert validation.report.is_publishable is False
    assert validation.report.is_executable is False
    assert validation.report.error_count == 0
    assert validation.report.warning_count == 2
    assert tuple(issue.issue_code for issue in validation.report.issues) == (
        "PUBLICATION_GATE_NOT_EVALUATED",
        "TEST_VECTOR_CONTENT_NOT_EVALUATED",
    )
    assert validation.report.pack_semantic_sha256 == EXPECTED_SEMANTIC_SHA256
    assert hashlib.sha256(manifest_bytes).hexdigest() == EXPECTED_MANIFEST_RAW_SHA256
    assert (PACK_ROOT / "manifest.yaml").read_bytes() == manifest_bytes


def test_source_records_match_independent_golden_exactly() -> None:
    validation = _load_draft_pack()
    sources = validation.manifest.normative_sources

    assert len(sources) == 8
    assert len({source.source_id for source in sources}) == 8
    assert len({source.source_version for source in sources}) == 8
    actual_sources = {
        source.source_id: source.model_dump(mode="json") for source in sources
    }
    assert actual_sources == EXPECTED_SOURCES
    assert "Ultrasonyc" not in validation.manifest.model_dump_json()

    for source in sources:
        assert re.fullmatch(r"[0-9a-f]{64}", source.content_sha256)
        assert "PENDING" not in source.model_dump_json()


def test_source_urls_are_exact_canonical_official_https_locators() -> None:
    sources = _load_draft_pack().manifest.normative_sources

    for source in sources:
        parsed = urlsplit(source.official_uri)
        assert parsed.scheme == "https"
        assert parsed.hostname in ALLOWED_AUTHORITIES
        assert parsed.netloc == parsed.hostname
        assert parsed.username is None
        assert parsed.password is None
        assert parsed.port is None
        assert parsed.fragment == ""
        if source.source_id == "IT.NAT.IPERAMM2026.TUIR.ART109":
            assert source.official_uri == TUIR_ARTICLE_109_URL
            assert "%" not in source.official_uri
            assert "!vig=2026-07-20" in source.official_uri
        else:
            assert (
                quote(unquote(source.official_uri), safe=":/?&=._-")
                == source.official_uri
            )
        assert parsed.path.startswith("/")
        assert not parsed.path.startswith("//")


def test_pack_inventory_is_exact_and_has_no_executable_directories() -> None:
    actual_files = tuple(
        sorted(
            path.relative_to(PACK_ROOT).as_posix()
            for path in PACK_ROOT.rglob("*")
            if path.is_file()
        )
    )
    assert actual_files == tuple(sorted(EXPECTED_PACK_FILES))
    assert len(actual_files) == 37
    assert len(EXPECTED_RULE_PATHS) == 17
    assert len(EXPECTED_DIRECT_SUITE_PATHS) == 17
    assert len(EXPECTED_TEST_PATHS) == 18

    manifest = _load_draft_pack().manifest
    assert tuple(sorted(item.path for item in manifest.rule_files)) == (
        EXPECTED_RULE_PATHS
    )
    assert tuple(sorted(item.path for item in manifest.test_vector_files)) == (
        EXPECTED_TEST_PATHS
    )
    assert tuple(
        path.relative_to(PACK_ROOT).as_posix()
        for path in sorted((PACK_ROOT / "rules").glob("*.yaml"))
    ) == EXPECTED_RULE_PATHS
    assert tuple(
        path.relative_to(PACK_ROOT).as_posix()
        for path in sorted((PACK_ROOT / "tests").glob("*.yaml"))
    ) == EXPECTED_TEST_PATHS
    assert not (PACK_ROOT / "interpretations").exists()


def test_source_intake_validation_is_entirely_offline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def reject_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("source-intake validation attempted network access")

    monkeypatch.setattr(socket, "create_connection", reject_network)
    monkeypatch.setattr(socket.socket, "connect", reject_network)
    validation = _load_draft_pack()
    assert len(validation.manifest.normative_sources) == 8


def test_source_intake_documents_keep_non_executable_boundary_explicit() -> None:
    readme = " ".join(README_PATH.read_text(encoding="utf-8").split())
    architecture = " ".join(
        ARCHITECTURE_PATH.read_text(encoding="utf-8").split()
    )
    time_source_architecture = " ".join(
        TIME_SOURCE_ARCHITECTURE_PATH.read_text(encoding="utf-8").split()
    )

    required_readme_statements = (
        "DRAFT / UNVALIDATED",
        "12 interpretazioni di pre-ammissibilità `APPROVED`",
        "IT.NAT",
        "fotografia del corpus",
        "testo originario e non consolidato",
        "I byte sorgente non sono versionati nel repository",
        "La CI non ricalcola i digest scaricando le fonti",
        "decreto sulle comunicazioni di completamento",
        "Pre-ammissibilità",
        "Classificazione tecnica",
        "Calcolo quantitativo",
        "Procedura GSE",
        "Controlli post-fruizione e decadenza",
        "Transizione 5.0",
        "guardrail negativo",
        "articolo 109, commi 1 e 2, TUIR",
    )
    required_architecture_statements = (
        "nuova convenzione di giurisdizione nazionale",
        "fotografia del corpus",
        "non è una versione definitiva della disciplina",
        "I byte sorgente non sono versionati nel repository",
        "non scarica le fonti",
        "HTML ufficiale",
    )
    for statement in required_readme_statements:
        assert statement in readme
    for locator in EXPECTED_DOCUMENTED_LOCATORS:
        assert locator in readme
    for statement in required_architecture_statements:
        assert statement in architecture

    for statement in (
        "non costituisce testo autentico",
        "!vig=2026-07-20",
        "comma 1 e comma 2, lettere a) e b)",
        "190975",
        "identici byte-per-byte",
        "La CI resta offline",
        "storage immutabile e byte-preserving",
        "L'integrità dei byte recuperati",
        "Non contiene una decisione editoriale",
        "`TIME.001` resta `DRAFT`",
    ):
        assert statement in time_source_architecture
