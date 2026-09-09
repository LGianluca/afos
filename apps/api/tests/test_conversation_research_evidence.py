"""Synthetic draft outputs; real minimized captured text, never a successful live replay."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError
from test_conversation_research import profile, source

from app.services import research_drafting
from app.services.opportunity_research import Passage, ResearchReport
from app.services.research_evidence import ComparisonDraft, build_catalog, resolve


def draft(ids, nature="SOURCE_FACT", status="UNKNOWN", field="beneficiaries"):
    return ComparisonDraft(schema_version="afos.opportunity-comparison/v1", opportunities=[{
        "claims": [{"field": field, "text": "Claim sintetica da revisionare",
                    "nature": nature, "evidence_ids": ids}],
        "temporal_status": status, "questions": [],
    }])


def report(comparison, sources):
    return ResearchReport(status="PARTIAL", profile=profile(), profile_hash="synthetic",
                          started_at=datetime.now(UTC), finished_at=datetime.now(UTC),
                          sources=sources, opportunities=comparison.opportunities)


def captured_sources():
    fixture = json.loads((Path(__file__).parents[3] /
        "evaluation/opportunity-research/v0/captured-comparison-rejection.json").read_text())
    return [source().model_copy(update={"source_id": sid,
            "passages": [Passage(anchor="text:1", text=text)]})
            for sid, text in fixture["passages"].items()]


def test_captured_text_exact_resolution_and_cross_source_identity():
    sources = captured_sources()
    catalog = build_catalog(sources, "execution-a")
    assert catalog == build_catalog(sources, "execution-a")
    assert catalog.omitted_characters == 0
    assert len({e.evidence_id for e in catalog.entries}) == len(catalog.entries)
    for entry in catalog.entries:
        resolved = resolve(draft([entry.evidence_id]), catalog, sources)
        evidence = resolved.opportunities[0].claims[0].evidence[0]
        original = next(s for s in sources if s.source_id == evidence.source_id)
        assert evidence.quote == original.passages[0].text[entry.start:entry.end]
        assert evidence.quote == entry.quote
        report(resolved, sources)
    assert "le\nPMI\ne le" in catalog.entries[0].quote
    assert catalog.entries[-1].source_id == "s2"
    report(resolve(draft([e.evidence_id for e in catalog.entries]), catalog, sources), sources)


@pytest.mark.parametrize("case", ["unknown", "foreign", "duplicate", "tampered", "stale",
                                  "unavailable", "anchor", "source"])
def test_invalid_references_are_rejected_without_repair(case):
    sources = captured_sources()
    catalog = build_catalog(sources, "execution-a")
    ids = [catalog.entries[0].evidence_id]
    if case == "unknown":
        ids = ["ev_invented"]
    elif case == "foreign":
        ids = [build_catalog(sources, "execution-b").entries[0].evidence_id]
    elif case == "duplicate":
        ids *= 2
    elif case == "tampered":
        catalog.entries[0] = catalog.entries[0].model_copy(update={"source_id": "s2"})
    elif case == "stale":
        sources[0] = sources[0].model_copy(update={"byte_sha256": "changed"})
    elif case == "unavailable":
        sources[0] = sources[0].model_copy(update={"status": "ERROR"})
    elif case == "anchor":
        sources[0].passages.append(sources[0].passages[0])
    else:
        sources.append(sources[0])
    with pytest.raises(ValueError):
        resolve(draft(ids), catalog, sources)


def test_missing_evidence_and_report_constraints_still_apply():
    sources = captured_sources()
    catalog = build_catalog(sources, "execution-a")
    report(resolve(draft([], nature="UNVERIFIED"), catalog, sources), sources)
    for candidate in [draft([]), draft([catalog.entries[0].evidence_id], status="OPEN"),
                      draft([catalog.entries[0].evidence_id], status="CONFLICT",
                            field="temporal_status")]:
        with pytest.raises(ValidationError):
            report(resolve(candidate, catalog, sources), sources)
    # Two distinct excerpts permit the structural CONFLICT contract only.
    report(resolve(draft([e.evidence_id for e in catalog.entries], status="CONFLICT",
                         field="temporal_status"), catalog, sources), sources)
    unofficial = [s.model_copy(update={"official_basis": ""}) for s in sources]
    cat = build_catalog(unofficial, "execution-a")
    with pytest.raises(ValidationError):
        report(resolve(draft([cat.entries[0].evidence_id], status="OPEN",
                             field="temporal_status"), cat, unofficial), unofficial)


def test_context_bounds_and_unavailable_text_are_explicit():
    text = "A" * 1700 + ".\n" + "Condizione valida.\nSalvo eccezione esplicita."
    sources = [source().model_copy(update={"passages": [Passage(anchor="p", text=text)]})]
    cat = build_catalog(sources, "execution-a")
    assert cat.omitted_characters == 1702
    assert cat.entries[0].quote == "Condizione valida.\nSalvo eccezione esplicita."
    assert all(len(e.quote) <= 1600 for e in cat.entries)
    unavailable = sources[0].model_copy(update={"status": "INACCESSIBLE"})
    assert not build_catalog([unavailable], "execution-a").entries


def test_adapter_resolution_is_shared_and_no_legacy_fallback(monkeypatch):
    from app.adapters.openai_research import OpenAIResearchProvider
    from app.adapters.openrouter_research import OpenRouterResearchProvider
    from app.services.research_generation import generation_schema
    sources = captured_sources()
    monkeypatch.setattr(research_drafting, "uuid4", lambda: "execution-a")
    catalog = build_catalog(sources, "execution-a")
    path = (Path(__file__).parents[3] /
            "evaluation/opportunity-research/v0/synthetic-generation-comparison.json")
    synthetic = generation_schema(catalog).model_validate_json(
        path.read_text(encoding="utf-8-sig").replace(
            "EV_SYNTHETIC", catalog.entries[0].evidence_id))
    for cls in (OpenAIResearchProvider, OpenRouterResearchProvider):
        adapter = object.__new__(cls)
        adapter._structured = AsyncMock(return_value=(synthetic, {}))
        result, meta = asyncio.run(adapter.compare(profile(), sources))
        assert result.opportunities[0].claims[0].evidence[0].quote == catalog.entries[0].quote
        assert meta["comparison_schema"] == "afos.opportunity-comparison/v3"
        schema, _, payload = adapter._structured.call_args.args
        assert schema.model_json_schema() == generation_schema(catalog).model_json_schema()
        assert "passages" not in payload["sources"][0]
        assert payload["catalog"] == catalog.model_dump(mode="json")


def test_catalog_caps_and_context_overlap_preserve_original_offsets():
    from app.services import research_evidence
    text = (("x" * 600) + ".\n") * 19
    sources = [source().model_copy(update={"passages": [Passage(anchor="p", text=text)]})]
    cat = build_catalog(sources, "execution-a")
    assert cat.omitted_characters == 0
    assert cat.entries[1].start < cat.entries[0].end
    assert all(e.quote == text[e.start:e.end] for e in cat.entries)
    assert sum(len(e.quote) for e in cat.entries) <= research_evidence.MAX_CHARACTERS
    many = [source().model_copy(update={"passages": [
        Passage(anchor=str(i), text=text) for i in range(20)]})]
    bounded = build_catalog(many, "execution-a")
    assert bounded.omitted_characters > 0
    assert len(bounded.entries) <= research_evidence.MAX_ENTRIES
    assert sum(len(e.quote) for e in bounded.entries) <= research_evidence.MAX_CHARACTERS


def test_two_ids_for_same_quote_do_not_prove_distinct_conflict_evidence():
    sources = [source().model_copy(update={"passages": [
        Passage(anchor="p", text=("x" * 1000 + ". ") * 2)]})]
    catalog = build_catalog(sources, "execution-a")
    assert len(catalog.entries) == 2
    assert catalog.entries[0].quote == catalog.entries[1].quote
    with pytest.raises(ValidationError):
        report(resolve(draft([e.evidence_id for e in catalog.entries], status="CONFLICT",
                             field="temporal_status"), catalog, sources), sources)


def test_runner_declares_catalog_omission_partial():
    from test_conversation_research import MESSAGE, runner
    r = runner()
    original, meta = r.provider.compare.return_value
    r.provider.compare.return_value = (original, meta | {"catalog_omitted": 15})
    result = asyncio.run(r.generate((MESSAGE,)))
    assert result.research_report["status"] == "PARTIAL"
    assert any("Catalogo evidenze incompleto" in s for s in result.research_report["limitations"])
