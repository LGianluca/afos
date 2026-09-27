"""Bounded projection of one authorized, previously persisted research report."""

import json
import re
from dataclasses import replace
from hashlib import sha256
from typing import Protocol
from uuid import UUID

from app.services.llm_provider import LLMMessage, ProviderFailure
from app.services.opportunity_research import ResearchReport


class SavedReport(Protocol):
    turn_id: UUID
    research_report: dict | None


def attach_saved_research(
    messages: tuple[LLMMessage, ...], turn: SavedReport | None, character_limit: int,
) -> tuple[LLMMessage, ...]:
    if turn is None:
        return messages
    report = ResearchReport.model_validate(turn.research_report)
    context = {
        "turn_id": str(turn.turn_id),
        "report_sha256": sha256(report.model_dump_json().encode()).hexdigest(),
        "schema_version": report.schema_version,
        "status": report.status,
        "finished_at": report.finished_at.isoformat(),
        "profile": report.profile.model_dump(mode="json"),
        "missing_information": report.missing_information,
        "limitations": report.limitations,
        "sources": [],
        "omitted_passages": [],
        "notice": "Solo estratti salvati. Nessuna nuova acquisizione; allegati/link non letti.",
    }
    # Includes serialization overhead and a reserve for omission labels. Whole
    # passages only: their anchors and literal text remain valid and reproducible.
    remaining = character_limit - sum(len(m.content) for m in messages) - 1000

    def size() -> int:
        return len(json.dumps(context, ensure_ascii=False))

    if size() > remaining:
        # Keep the question usable, explicitly indicating unavailable report content.
        context = {"turn_id": str(turn.turn_id), "report_sha256": context["report_sha256"],
                   "sources": [], "limitations": ["Report omesso per limite di contesto."]}
    else:
        if len(report.sources) > 3:
            context["limitations"] = [
                *context["limitations"], "Fonti successive alle prime tre omesse."
            ]
        for source in report.sources[:3]:
            item = source.model_dump(mode="json", exclude={"passages"}) | {"passages": []}
            context["sources"].append(item)
            if size() > remaining:
                context["sources"].pop()
                context["omitted_passages"].extend(
                    {"source_id": source.source_id, "anchor": p.anchor}
                    for p in source.passages
                )
                continue
            for passage in source.passages:
                item["passages"].append(passage.model_dump(mode="json"))
                if size() > remaining:
                    item["passages"].pop()
                    context["omitted_passages"].append(
                        {"source_id": source.source_id, "anchor": passage.anchor}
                    )
    # Do not silently drop the user's newest message to make room for sources.
    if len(json.dumps(context, ensure_ascii=False)) > character_limit - sum(
        len(m.content) for m in messages
    ):
        context = {"sources": [], "limitations": ["Report omesso per limite di contesto."]}
    if len(json.dumps(context, ensure_ascii=False)) > character_limit - sum(
        len(m.content) for m in messages
    ):
        raise ProviderFailure("context_limit")
    return (*messages[:-1], replace(messages[-1], saved_research=context))


def attach_focused_research(
    messages: tuple[LLMMessage, ...], turn: SavedReport, character_limit: int,
    opportunity_index: int | None,
) -> tuple[LLMMessage, ...]:
    """Prioritize literal evidence; selection labels are never source facts."""
    report = ResearchReport.model_validate(turn.research_report)
    opportunity = report.opportunities[opportunity_index] if opportunity_index is not None else None
    evidence = {
        (e.source_id, e.anchor)
        for claim in opportunity.claims for e in claim.evidence
    } if opportunity else set()
    source_ids = {source_id for source_id, _ in evidence}
    sources = [s for s in report.sources if opportunity is None or s.source_id in source_ids]

    # Reserve at least half the window for evidence when history can be shortened.
    # The newest question is always retained whole, even if it exceeds that half.
    while len(messages) > 1 and sum(len(m.content) for m in messages) > character_limit // 2:
        messages = messages[1:]
    while len(messages) > 1 and messages[0].role != "user":
        messages = messages[1:]
    remaining = character_limit - sum(len(m.content) for m in messages)
    context = {
        "turn_id": str(turn.turn_id),
        "report_sha256": sha256(report.model_dump_json().encode()).hexdigest(),
        "schema_version": report.schema_version,
        "status": report.status,
        "finished_at": report.finished_at.isoformat(),
        "selection": {
            "opportunity_index": opportunity_index,
            "title": next((c.text for c in opportunity.claims if c.field == "measure"), "")
            if opportunity else "",
        },
        "notice": "Selezione esplicita. Titolo non verificato; solo estratti salvati, "
                  "nessuna nuova acquisizione. Possibili omissioni per ambito o spazio.",
        "sources": [],
        "omitted_passage_count": sum(len(s.passages) for s in report.sources),
        "omitted_source_count": len(report.sources),
        "omitted_report_fields": ["profile", "missing_information", "limitations"],
    }
    if opportunity is not None and not evidence:
        context["notice"] += " Il bando selezionato non ha evidenze collegate nel report."

    def fits() -> bool:
        return len(json.dumps(context, ensure_ascii=False)) <= remaining

    if not fits():
        raise ProviderFailure("context_limit")

    def words(text: str) -> set[str]:
        return {word for word in re.findall(r"\w+", text.casefold()) if len(word) >= 4}

    query = words(messages[-1].content)
    candidates = [(source, passage) for source in sources for passage in source.passages]
    # Stable ordering breaks ties in saved report order. Even a fourth/fifth source
    # can be first when it contains the selected opportunity's cited passage.
    candidates.sort(key=lambda item: (
        (item[0].source_id, item[1].anchor) in evidence,
        len(query & words(item[1].text)),
    ), reverse=True)
    included: dict[str, dict] = {}
    for source, passage in candidates:
        item = included.get(source.source_id)
        new_source = item is None
        if new_source:
            item = source.model_dump(mode="json", exclude={"passages"}) | {"passages": []}
            context["sources"].append(item)
            context["omitted_source_count"] -= 1
        item["passages"].append(passage.model_dump(mode="json"))
        context["omitted_passage_count"] -= 1
        if fits():
            included[source.source_id] = item
        else:
            item["passages"].pop()
            context["omitted_passage_count"] += 1
            if new_source:
                context["sources"].pop()
                context["omitted_source_count"] += 1

    # Include unread/unreadable source metadata only after literal evidence.
    for source in sources:
        if source.source_id not in included:
            context["sources"].append(
                source.model_dump(mode="json", exclude={"passages"}) | {"passages": []}
            )
            context["omitted_source_count"] -= 1
            if not fits():
                context["sources"].pop()
                context["omitted_source_count"] += 1
    for field in ("limitations", "missing_information", "profile"):
        value = getattr(report, field)
        context[field] = value.model_dump(mode="json") if field == "profile" else value
        context["omitted_report_fields"].remove(field)
        if not fits():
            del context[field]
            context["omitted_report_fields"].append(field)
    return (*messages[:-1], replace(messages[-1], saved_research=context))


def context_audit(messages: tuple[LLMMessage, ...]) -> dict | None:
    saved = messages[-1].saved_research if messages else None
    if saved is None:
        return None
    return {
        "phase": "saved_research_context", "http_requests": 0,
        "turn_id": saved.get("turn_id"), "report_sha256": saved.get("report_sha256"),
        "context_sha256": sha256(json.dumps(saved, ensure_ascii=False).encode()).hexdigest(),
        "sources": [
            {"source_id": s["source_id"], "byte_sha256": s["byte_sha256"],
             "anchors": [p["anchor"] for p in s["passages"]]} for s in saved["sources"]
        ],
        "omitted_passages": saved.get("omitted_passages", []),
        **({
            "selection": saved["selection"],
            "omitted_passage_count": saved["omitted_passage_count"],
            "omitted_source_count": saved["omitted_source_count"],
            "omitted_report_fields": saved["omitted_report_fields"],
        } if "selection" in saved else {}),
    }
