"""Bounded projection of one authorized, previously persisted research report."""

import json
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
    }
