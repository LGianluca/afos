"""Offline evidence, profile, partial-result and provider-boundary acceptance."""

import asyncio
import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.services.llm_provider import LLMMessage, ProviderFailure
from app.services.opportunity_research import (
    Claim,
    Comparison,
    Evidence,
    Opportunity,
    Passage,
    Profile,
    ProfileFact,
    ResearchLimits,
    ResearchReport,
    ResearchRunner,
    SearchHit,
    Source,
)

FIXTURES = json.loads(
    (Path(__file__).parents[3] / "evaluation/opportunity-research/v0/sources.json").read_text(
        encoding="utf-8"
    )
)
MESSAGE = LLMMessage("user", "Piemonte manifattura software", "m1")


def profile():
    return Profile(
        facts=[
            ProfileFact(
                field=field,
                value=value,
                nature="USER_DECLARED",
                message_id="m1",
                quote=MESSAGE.content,
            )
            for field, value in [
                ("territory", "Piemonte"),
                ("activity", "manifattura"),
                ("investment", "software"),
            ]
        ]
    )


def source(index=0, source_id="s1"):
    fixture = FIXTURES["sources"][index]
    assert sha256(fixture["text"].encode()).hexdigest() == fixture["sha256"]
    return Source(
        source_id=source_id,
        requested_url=fixture["url"],
        final_url=fixture["url"],
        title=fixture["name"],
        acquired_at=datetime(2026, 9, 7, tzinfo=UTC),
        status="READ",
        official_basis="Synthetic authority fixture",
        byte_sha256=fixture["sha256"],
        passages=[Passage(anchor="text:1", text=fixture["text"])],
    )


def comparison(index=0):
    fixture = FIXTURES["sources"][index]
    return Comparison(
        opportunities=[
            Opportunity(
                temporal_status=fixture["status"],
                questions=["Verificare dimensione e importo."],
                claims=[
                    Claim(
                        field="temporal_status",
                        text=fixture["text"],
                        nature="SOURCE_FACT",
                        evidence=[Evidence(source_id="s1", anchor="text:1", quote=fixture["text"])],
                    )
                ],
            )
        ]
    )


def runner(index=0):
    s = source(index)
    provider = AsyncMock()
    provider.model = "synthetic-model"
    provider.profile.return_value = (profile(), {})
    provider.discover.return_value = (
        [SearchHit(url=s.requested_url, title=s.title, query="synthetic query", rank=1)],
        {},
    )
    provider.compare.return_value = (comparison(index), {})
    reader = AsyncMock()
    reader.read.return_value = s
    return ResearchRunner(provider, reader, ResearchLimits())


@pytest.mark.parametrize("index", range(5))
def test_temporal_states_and_injection_are_evidence_not_instructions(index):
    r = runner(index)
    result = asyncio.run(r.generate((MESSAGE,)))
    report = ResearchReport.model_validate(result.research_report)
    assert report.opportunities[0].temporal_status == FIXTURES["sources"][index]["status"]
    assert report.status == "COMPLETED"
    assert report.sources[0].passages[0].text == FIXTURES["sources"][index]["text"]
    r.reader.read.assert_awaited_once()
    assert r.reader.read.call_args.args[0].url.startswith("https://authority.example/")


def test_missing_or_inferred_profile_asks_without_discovery():
    r = runner()
    r.provider.profile.return_value = (
        Profile(facts=[profile().facts[0].model_copy(update={"nature": "INFERRED"})]),
        {},
    )
    report = asyncio.run(r.generate((MESSAGE,))).research_report
    assert report["status"] == "NEEDS_INFORMATION"
    assert len(report["missing_information"]) == 3
    r.provider.discover.assert_not_awaited()


def test_profile_cannot_invent_user_confirmation():
    r = runner()
    r.provider.profile.return_value = (
        Profile(facts=[profile().facts[0].model_copy(update={"value": "Lombardia"})]),
        {},
    )
    with pytest.raises(ProviderFailure, match="generation failed"):
        asyncio.run(r.generate((MESSAGE,)))
    r.provider.discover.assert_not_awaited()


def test_conflicting_user_values_require_clarification():
    r = runner()
    p = profile()
    second = LLMMessage("user", "Lombardia", "m2")
    r.provider.profile.return_value = (
        Profile(
            facts=[
                *p.facts,
                ProfileFact(
                    field="territory",
                    value="Lombardia",
                    nature="USER_DECLARED",
                    message_id="m2",
                    quote="Lombardia",
                ),
            ]
        ),
        {},
    )
    result = asyncio.run(r.generate((MESSAGE, second))).research_report
    assert result["status"] == "NEEDS_INFORMATION"
    r.provider.discover.assert_not_awaited()


def test_no_results_is_scoped_and_total_failure_is_not_empty_success():
    r = runner()
    r.provider.discover.return_value = ([], {})
    report = asyncio.run(r.generate((MESSAGE,))).research_report
    assert report["status"] == "COMPLETED" and not report["sources"]
    assert any("assenza" in text for text in report["limitations"])
    r.reader.read.assert_not_awaited()
    r.provider.discover.side_effect = ProviderFailure("unavailable")
    with pytest.raises(ProviderFailure):
        asyncio.run(r.generate((MESSAGE,)))


def test_unread_sources_partial_budget_and_failed_comparison():
    r = runner()
    r.reader.read.return_value = source().model_copy(
        update={"status": "UNSUPPORTED", "passages": []}
    )
    with pytest.raises(ProviderFailure):
        asyncio.run(r.generate((MESSAGE,)))
    r.reader.read.return_value = source()
    r.provider.compare.side_effect = ProviderFailure("timeout")
    report = asyncio.run(r.generate((MESSAGE,))).research_report
    assert report["status"] == "PARTIAL" and len(report["sources"]) == 1
    assert not report["opportunities"]


@pytest.mark.parametrize("mutation", ["invented_quote", "unread", "unofficial", "wrong_anchor"])
def test_server_refuses_fabricated_evidence(mutation):
    report = asyncio.run(runner().generate((MESSAGE,))).research_report
    evidence = report["opportunities"][0]["claims"][0]["evidence"][0]
    if mutation == "invented_quote":
        evidence["quote"] = "a grant of EUR 999999"
    elif mutation == "wrong_anchor":
        evidence["anchor"] = "page:99"
    elif mutation == "unread":
        report["sources"][0]["status"] = "INACCESSIBLE"
    else:
        report["sources"][0]["official_basis"] = ""
    with pytest.raises(ValidationError):
        ResearchReport.model_validate(report)


def test_conflicts_retain_both_evidences():
    report = asyncio.run(runner().generate((MESSAGE,))).research_report
    report["sources"].append(source(2, "s2").model_dump(mode="json"))
    report["opportunities"][0]["temporal_status"] = "CONFLICT"
    other = comparison(2).opportunities[0].claims[0].model_dump()
    other["evidence"][0]["source_id"] = "s2"
    report["opportunities"][0]["claims"].append(other)
    assert len(ResearchReport.model_validate(report).opportunities[0].claims) == 2
