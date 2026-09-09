"""Real minimized v1 failure; all constructed v2 outputs are explicitly synthetic."""

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError
from test_conversation_research import source
from test_conversation_research_evidence import report

from app.services.opportunity_research import Comparison, Passage
from app.services.research_evidence import build_catalog
from app.services.research_semantics import SemanticComparison, documented_dates, resolve_semantic

FIXTURE = json.loads(
    (
        Path(__file__).parents[3]
        / "evaluation/opportunity-research/v0/captured-semantic-rejection.json"
    ).read_text()
)
AS_OF = datetime.fromisoformat(FIXTURE["as_of"])


def synthetic(sources):
    catalog = build_catalog(sources, "synthetic-v2")
    payload = json.loads(
        (
            Path(__file__).parents[3]
            / "evaluation/opportunity-research/v0/synthetic-semantic-comparison.json"
        )
        .read_text(encoding="utf-8-sig")
        .replace("EV_SYNTHETIC", catalog.entries[0].evidence_id)
    )
    return payload, catalog


def dates_source(text):
    return [source().model_copy(update={"passages": [Passage(anchor="text:1", text=text)]})]


def test_original_v1_rejection_is_preserved_with_exact_selected_evidence():
    # Minimized replay of report construction; full request replay remains external.
    raw = copy.deepcopy(FIXTURE["draft"])
    entries = {e["evidence_id"]: e for e in FIXTURE["selected_excerpts"]}
    for item in raw["opportunities"]:
        for claim in item["claims"]:
            claim["evidence"] = [
                {k: entries[i][k] for k in ("source_id", "anchor", "quote")}
                for i in claim.pop("evidence_ids")
            ]
    sources = dates_source("\n".join(e["quote"] for e in entries.values()))
    comparison = Comparison(opportunities=raw["opportunities"])
    assert comparison.opportunities[0].temporal_status == "OPEN"
    with pytest.raises(ValidationError, match="unverified temporal status"):
        report(comparison, sources)
    with pytest.raises(ValidationError):
        SemanticComparison.model_validate(FIXTURE["draft"])


def test_future_opening_is_derived_never_model_supplied_open():
    sources = dates_source("La Linea A apre il 13/10/2026.")
    payload, cat = synthetic(sources)
    temporal = payload["opportunities"][0]["temporal"]
    temporal.update(
        opening={"local_date": "2026-10-13", "evidence_ids": [cat.entries[0].evidence_id]},
        unresolved=False,
    )
    comparison, decisions = resolve_semantic(
        SemanticComparison.model_validate(payload), cat, sources, AS_OF
    )
    assert comparison.opportunities[0].temporal_status == "OFFICIALLY_ANNOUNCED"
    assert decisions[0]["reason"] == "official_future_opening"
    temporal_claim = comparison.opportunities[0].claims[-1]
    assert temporal_claim.field == "temporal_status"
    assert temporal_claim.text.startswith("Apertura documentata: 2026-10-13")
    assert temporal_claim.evidence[0].quote == sources[0].passages[0].text
    report(comparison, sources)
    payload["opportunities"][0]["temporal_status"] = "OPEN"
    with pytest.raises(ValidationError):
        SemanticComparison.model_validate(payload)


@pytest.mark.parametrize(
    "case",
    [
        "current_window",
        "past_closing",
        "suspension",
        "early_closure",
        "conditional",
        "unresolved",
        "unofficial",
        "inverted",
    ],
)
def test_ambiguous_or_current_dates_do_not_prove_operation(case):
    sources = dates_source("Apertura 13/10/2026. Chiusura 29 ottobre 2028.")
    if case == "unofficial":
        sources[0] = sources[0].model_copy(update={"official_basis": ""})
    payload, cat = synthetic(sources)
    temporal = payload["opportunities"][0]["temporal"]
    ids = [cat.entries[0].evidence_id]
    temporal.update(
        opening={"local_date": "2026-10-13", "evidence_ids": ids},
        closing={"local_date": "2028-10-29", "evidence_ids": ids},
        unresolved=False,
    )
    as_of = AS_OF
    if case in {"current_window", "past_closing"}:
        as_of = datetime(2027 if case == "current_window" else 2029, 1, 1, tzinfo=UTC)
    elif case == "unresolved":
        temporal["unresolved"] = True
    elif case == "inverted":
        temporal["opening"], temporal["closing"] = temporal["closing"], temporal["opening"]
    elif case != "unofficial":
        key = {
            "suspension": "suspensions",
            "early_closure": "early_closures",
            "conditional": "conditions",
        }[case]
        temporal[key] = [
            {
                "text": "Qualificazione sintetica non verificata",
                "nature": "UNVERIFIED",
                "evidence_ids": [],
            }
        ]
    comparison, _ = resolve_semantic(
        SemanticComparison.model_validate(payload), cat, sources, as_of
    )
    assert comparison.opportunities[0].temporal_status == "UNKNOWN"
    report(comparison, sources)


def test_captured_closing_date_is_absent_from_its_selected_excerpt():
    original = FIXTURE["draft"]["opportunities"][0]["claims"][-1]
    entry = next(
        e for e in FIXTURE["selected_excerpts"] if e["evidence_id"] == original["evidence_ids"][0]
    )
    assert entry["quote"].endswith("sino alle h. ")
    sources = dates_source(entry["quote"])
    payload, cat = synthetic(sources)
    payload["opportunities"][0]["temporal"]["closing"] = {
        "local_date": "2028-10-29",
        "evidence_ids": [cat.entries[0].evidence_id],
    }
    with pytest.raises(ValueError, match="date not in selected evidence"):
        resolve_semantic(SemanticComparison.model_validate(payload), cat, sources, AS_OF)
    # No fallback to another excerpt: explicitly select available evidence in a synthetic case.
    sources = dates_source(FIXTURE["available_closing_excerpt"]["quote"])
    payload, cat = synthetic(sources)
    payload["opportunities"][0]["temporal"]["closing"] = {
        "local_date": "2028-10-29",
        "evidence_ids": [cat.entries[0].evidence_id],
    }
    comparison, _ = resolve_semantic(
        SemanticComparison.model_validate(payload), cat, sources, AS_OF
    )
    assert comparison.opportunities[0].temporal_status == "UNKNOWN"


def test_schema_exposes_requirements_and_limits_but_does_not_claim_nli():
    entries = FIXTURE["selected_excerpts"]
    beneficiary_claim = FIXTURE["draft"]["opportunities"][0]["claims"][3]
    quote = next(
        e["quote"] for e in entries if e["evidence_id"] == beneficiary_claim["evidence_ids"][0]
    )
    assert "processo produttivo attivo" in quote and "progettualit" in quote
    assert "processo produttivo attivo" not in beneficiary_claim["text"]
    sources = dates_source(quote)
    payload, cat = synthetic(sources)
    beneficiary = payload["opportunities"][0]["beneficiaries"]
    beneficiary["requirements"] = [
        {
            "text": "Processo produttivo attivo",
            "nature": "SOURCE_FACT",
            "evidence_ids": [cat.entries[0].evidence_id],
        }
    ]
    beneficiary["limitations"] = [
        {
            "text": "Mid-cap: esclusivamente progetti green",
            "nature": "SOURCE_FACT",
            "evidence_ids": [cat.entries[0].evidence_id],
        }
    ]
    comparison, _ = resolve_semantic(
        SemanticComparison.model_validate(payload), cat, sources, AS_OF
    )
    assert [c.field for c in comparison.opportunities[0].claims] == [
        "conditions",
        "beneficiaries",
        "beneficiaries",
    ]
    del beneficiary["requirements"]
    with pytest.raises(ValidationError):
        SemanticComparison.model_validate(payload)
    # Empty lists remain legal: the deterministic validator cannot prove omissions.
    beneficiary["requirements"] = []
    SemanticComparison.model_validate(payload)


def test_valid_but_irrelevant_evidence_and_date_role_remain_semantic_review():
    sources = dates_source("Intestazione Regione Piemonte. Chiusura 13/10/2026.")
    payload, cat = synthetic(sources)
    item = payload["opportunities"][0]
    item["claims"][0].update(field="authority", text="Regione Piemonte attraverso Finpiemonte")
    item["temporal"]["opening"] = {
        "local_date": "2026-10-13",
        "evidence_ids": [cat.entries[0].evidence_id],
    }
    # Deliberately wrong semantic role and unsupported administrative relationship.
    # Literal token and schema checks do NOT certify these synthetic assertions.
    comparison, _ = resolve_semantic(
        SemanticComparison.model_validate(payload), cat, sources, AS_OF
    )
    report(comparison, sources)
    assert comparison.opportunities[0].temporal_status == "UNKNOWN"


def test_rome_day_and_unsupported_date_formats():
    assert len(documented_dates("13/10/2026; 2026-10-13; 13 ottobre 2026")) == 1
    assert not documented_dates("ottobre 2026, 31/02/2026, 13-10-26")
    sources = dates_source("Apertura il 13/10/2026.")
    payload, cat = synthetic(sources)
    payload["opportunities"][0]["temporal"].update(
        opening={"local_date": "2026-10-13", "evidence_ids": [cat.entries[0].evidence_id]},
        unresolved=False,
    )
    # Already 13 October in Rome, even though still 12 October UTC.
    comparison, _ = resolve_semantic(
        SemanticComparison.model_validate(payload),
        cat,
        sources,
        datetime(2026, 10, 12, 22, 30, tzinfo=UTC),
    )
    assert comparison.opportunities[0].temporal_status == "UNKNOWN"
    with pytest.raises(ValueError, match="timezone aware"):
        resolve_semantic(
            SemanticComparison.model_validate(payload), cat, sources, datetime(2026, 9, 8)
        )


def test_reference_time_survives_success_and_failure_in_persistable_audit(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock

    from test_conversation_research import MESSAGE, runner

    from app.adapters.openrouter_research import OpenRouterResearchProvider
    from app.services import research_drafting
    from app.services.conversation_orchestrator import _validated_research_result
    from app.services.llm_provider import ProviderFailure

    class FixedDate(datetime):
        @classmethod
        def now(cls, tz=None):
            return AS_OF

    monkeypatch.setattr(research_drafting, "datetime", FixedDate)
    monkeypatch.setattr(research_drafting, "uuid4", lambda: "synthetic-v2")
    for fails in (False, True):
        r = runner()
        provider = object.__new__(OpenRouterResearchProvider)
        from app.services.research_generation import generation_schema
        cat = build_catalog([source()], "synthetic-v2")
        payload = (Path(__file__).parents[3] /
                   "evaluation/opportunity-research/v0/synthetic-generation-comparison.json"
                   ).read_text().replace("EV_SYNTHETIC", cat.entries[0].evidence_id)
        provider._structured = AsyncMock(
            side_effect=ProviderFailure("invalid_output") if fails else None,
            return_value=(generation_schema(cat).model_validate_json(payload), {}),
        )
        r.provider.compare.side_effect = provider.compare
        result = asyncio.run(r.generate((MESSAGE,)))
        _validated_research_result(result)
        audit = json.loads(json.dumps(result.research_audit))
        call = next(c for c in audit["calls"] if c.get("research_as_of"))
        assert call["research_as_of"] == AS_OF.isoformat()
        assert call["comparison_schema"] == "afos.opportunity-comparison/v3"
        if not fails:
            sent = provider._structured.call_args.args[2]
            assert sent["as_of"] == call["research_as_of"]
            assert any(sent["as_of"] in line for line in result.research_report["limitations"])
        else:
            assert result.research_report["opportunities"] == []


def test_conflict_preserves_distinct_evidence_requirement():
    sources = dates_source("Avviso uno: sospensione. Avviso due: riapertura.")
    payload, cat = synthetic(sources)
    payload["opportunities"][0]["temporal"]["conflicts"] = [{
        "text": "Contraddizione sintetica", "nature": "SOURCE_FACT",
        "evidence_ids": [cat.entries[0].evidence_id]}]
    comparison, _ = resolve_semantic(
        SemanticComparison.model_validate(payload), cat, sources, AS_OF
    )
    with pytest.raises(ValidationError, match="conflict requires distinct temporal evidence"):
        report(comparison, sources)
