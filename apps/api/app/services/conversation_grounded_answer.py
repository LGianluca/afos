"""Validate citations against the supplied context, then render owned Markdown.

Literal reference checks do not prove entailment, legal accuracy or eligibility.
No network access, new inference, data acquisition or database writes happen here.
"""

import json
import re
from dataclasses import replace
from hashlib import sha256
from typing import Annotated, Literal
from urllib.parse import quote, urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.services.llm_provider import LLMResult, ProviderFailure
from app.services.opportunity_research import validate_jsonb_text

VERSION = "afos.grounded-answer/v1"
Text = Annotated[str, Field(min_length=1, max_length=360)]
SECTIONS = (
    ("requirements", "Requisiti"), ("amounts", "Importi e agevolazione"),
    ("deadlines", "Scadenze e tempi"), ("documents", "Documenti richiesti"),
    ("other", "Altri elementi della domanda"),
)
LABELS = {
    "SOURCE_FACT": "Dalla fonte",
    "INFERENCE": "Interpretazione da verificare",
    "MISSING": "Non documentato negli estratti disponibili",
    "CONFLICT": "Possibile discordanza tra estratti",
}
_MARKDOWN = re.compile(r"([!\"#$%&'()*+,\-./:;<=>?@\[\]\\^_`{|}~])")


class AnswerModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class AnswerEvidence(AnswerModel):
    source_id: str = Field(min_length=1, max_length=80)
    anchor: str = Field(min_length=1, max_length=80)
    quote: str = Field(min_length=8, max_length=280)


class AnswerItem(AnswerModel):
    nature: Literal["SOURCE_FACT", "INFERENCE", "MISSING", "CONFLICT"]
    text: Text
    evidence: list[AnswerEvidence] = Field(max_length=3)

    @model_validator(mode="after")
    def evidence_required(self):
        if not self.text.strip():
            raise ValueError("empty answer item")
        keys = {(e.source_id, e.anchor, e.quote) for e in self.evidence}
        if len(keys) != len(self.evidence):
            raise ValueError("duplicate answer evidence")
        if self.nature == "MISSING":
            if self.evidence:
                raise ValueError("missing item with evidence")
        elif not self.evidence:
            raise ValueError("unsupported answer item")
        if self.nature == "CONFLICT" and len(keys) < 2:
            raise ValueError("conflict without distinct evidence")
        return self


class GroundedAnswer(AnswerModel):
    schema_version: Literal["afos.grounded-answer/v1"]
    requirements: list[AnswerItem] = Field(min_length=1, max_length=2)
    amounts: list[AnswerItem] = Field(min_length=1, max_length=2)
    deadlines: list[AnswerItem] = Field(min_length=1, max_length=2)
    documents: list[AnswerItem] = Field(min_length=1, max_length=2)
    other: list[AnswerItem] = Field(max_length=2)
    questions: list[Text] = Field(max_length=3)


def grounded_answer_instructions() -> str:
    return (
        "Restituisci SOLO un oggetto JSON conforme allo schema seguente, senza Markdown "
        "o blocchi di codice. Compila tutte le quattro categorie principali con punti "
        "brevi pertinenti alla domanda; other contiene solo eventuali altri aspetti. "
        "SOURCE_FACT e una sintesi direttamente sostenuta dagli estratti citati; "
        "INFERENCE e un'interpretazione ancorata a quegli estratti, da verificare. "
        "Entrambe richiedono evidence. Non usare titolo, snippet, profilo o messaggi "
        "precedenti come evidenze. Copia quote letteralmente da un passaggio ricevuto, "
        "con i suoi source_id e anchor: non aggiungere URL e non citare passaggi omessi. "
        "Usa al massimo sei citazioni distinte in tutta la risposta. Non inventare "
        "aliquote, importi, date, documenti, requisiti o esiti di ammissibilita. "
        "Non fare calcoli impliciti: se il risultato non e nella fonte, e INFERENCE. "
        "MISSING indica che un dato non e documentato negli estratti ricevuti, non "
        "che il requisito, documento o bando non esista; evidence deve essere vuoto. "
        "CONFLICT segnala una possibile discordanza e richiede almeno due citazioni "
        "diverse; non risolvere autonomamente quale fonte prevalga. Non mescolare "
        "misure differenti: se il bando e ambiguo usa MISSING e chiedi di selezionarlo. "
        "questions contiene solo richieste di chiarimento, senza nuovi fatti. "
        "Niente testo riempitivo: preferisci un punto per categoria e citazioni corte "
        "ma sufficienti a sostenere l'informazione. Schema: "
        + json.dumps(GroundedAnswer.model_json_schema(), ensure_ascii=False, separators=(",", ":"))
    )


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ValueError("non-JSON constant")


def _literal(value: str) -> str:
    # Model prose, source titles and quotes must not become Markdown commands.
    return _MARKDOWN.sub(r"\\\1", value)


def _one_line(value: str) -> str:
    return _literal(" ".join(value.split()))


def _source_href(value: str) -> str | None:
    if "\\" in value or any(ord(c) <= 32 or ord(c) == 127 for c in value):
        return None
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https" or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
        ):
            return None
        _ = parsed.port
    except ValueError:
        return None
    # The destination is owned by the saved source, never supplied by the model.
    return quote(value, safe=":/?#[]@!$&'*+,;=%~.-_")


def _render(answer: GroundedAnswer, saved: dict, references: list[tuple]) -> str:
    numbers = {(e.source_id, e.anchor, e.quote): i for i, (e, _) in enumerate(references, 1)}
    lines = [
        "## Approfondimento delle fonti salvate",
        "Sintesi assistita, da verificare: non è una valutazione di ammissibilità.",
        "Le citazioni riproducono estratti ricevuti; non certificano da sole "
        "la correttezza della sintesi. Nessuna nuova ricerca o lettura di allegati.",
    ]
    if saved.get("finished_at"):
        lines.append("Report salvato il " + _one_line(saved["finished_at"][:10]) + ".")
    if saved.get("status") == "PARTIAL":
        lines.append("Il report di partenza è parziale.")
    lines.append("Informazioni non presenti nel contesto possono esistere nel bando integrale.")
    if saved.get("omitted_passage_count") or saved.get("omitted_passages"):
        lines.append("Alcuni estratti sono esclusi dal contesto per ambito o limiti di spazio.")
    if saved.get("omitted_report_fields"):
        lines.append("Alcuni dati di riepilogo del report non rientrano nel contesto.")
    for field, title in SECTIONS:
        items = getattr(answer, field)
        if not items:
            continue
        lines.append("## " + title)
        for item in items:
            citations = ", ".join(
                str(numbers[(e.source_id, e.anchor, e.quote)]) for e in item.evidence
            )
            suffix = f" · Fonti {citations}" if citations else ""
            lines.append(f"- **{LABELS[item.nature]}**: {_one_line(item.text)}{suffix}")
    if answer.questions:
        lines.append("## Da chiarire")
        lines.extend("- " + _one_line(question) for question in answer.questions)
    if references:
        lines.append("## Estratti citati")
    for number, (evidence, source) in enumerate(references, 1):
        href = _source_href(source["final_url"])
        title = _one_line(source["title"][:120])
        link = f"[{title}](<{href}>)" if href else title
        lines.append(f"### Fonte {number} · {link}")
        lines.append(
            "Riferimento nel report: " + _one_line(evidence.source_id) + ", "
            + _one_line(evidence.anchor) + ". Consultata il "
            + _one_line(source["acquired_at"][:10]) + "."
        )
        if source["status"] == "PARTIAL":
            lines.append("Acquisizione della fonte parziale.")
        if not source.get("official_basis"):
            lines.append("Ufficialità della fonte non qualificata nel report.")
        lines.append("\n".join("> " + _literal(line) for line in evidence.quote.splitlines()))
    return "\n\n".join(lines)


def prepare_grounded_answer(result: LLMResult, saved: dict) -> LLMResult:
    """Fail closed; never publish the raw JSON or repair it with another LLM call."""
    reason = "answer_schema_invalid"
    try:
        if len(result.content) > 8000 or len(result.content.encode()) > 32000:
            raise ValueError("answer input limit")
        value = json.loads(
            result.content, object_pairs_hook=_unique_object, parse_constant=_reject_constant,
        )
        validate_jsonb_text(value)
        answer = GroundedAnswer.model_validate(value)
        if any(not question.strip() for question in answer.questions):
            raise ValueError("empty question")
        reason = "answer_evidence_invalid"
        sources = {s["source_id"]: s for s in saved["sources"]}
        references = {}
        for field, _ in SECTIONS:
            for item in getattr(answer, field):
                for evidence in item.evidence:
                    source = sources.get(evidence.source_id)
                    if source is None or source["status"] not in {"READ", "PARTIAL"}:
                        raise ValueError("source not provided")
                    if not evidence.quote.strip() or not any(
                        p["anchor"] == evidence.anchor and evidence.quote in p["text"]
                        for p in source["passages"]
                    ):
                        raise ValueError("quote not literal in provided passage")
                    key = (evidence.source_id, evidence.anchor, evidence.quote)
                    references.setdefault(key, (evidence, source))
        if len(references) > 6:
            raise ValueError("too many answer references")
        reason = "answer_render_limit"
        rendered = _render(answer, saved, list(references.values()))
        validate_jsonb_text(rendered)
        if len(rendered) > 8000 or len(rendered.encode()) > 32000:
            raise ValueError("answer render limit")
    except (ValueError, TypeError, KeyError, RecursionError):
        raise ProviderFailure(
            "invalid_output", result.request_id,
            audit=(result.provider_audit or {}) | {
                "grounded_answer": {
                    "schema_version": VERSION, "status": "REJECTED", "reason": reason,
                }
            },
        ) from None
    return replace(result, content=rendered, provider_audit=(result.provider_audit or {}) | {
        "grounded_answer": {
            "schema_version": VERSION, "status": "LITERAL_REFERENCES_CHECKED",
            "answer_sha256": sha256(rendered.encode()).hexdigest(),
            "references": [
                {"source_id": e.source_id, "anchor": e.anchor,
                 "quote_sha256": sha256(e.quote.encode()).hexdigest()}
                for e, _ in references.values()
            ],
        },
    })
