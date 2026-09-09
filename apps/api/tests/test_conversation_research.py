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


def test_shared_deadline_is_not_renewed_after_profile_and_keeps_cancelled_audit():
    from app.services.llm_provider import ProviderCancelled

    provider, reader = AsyncMock(), AsyncMock()

    async def extract(messages):
        await asyncio.sleep(0.6)
        return profile(), {"request_id": "profile-id"}

    async def discover(*args):
        try:
            await asyncio.sleep(0.6)
        except asyncio.CancelledError:
            raise ProviderCancelled({"request_id": "discovery-id", "http_status": 200}) from None
        raise AssertionError("discovery incorrectly received a renewed budget")

    provider.profile.side_effect = extract
    provider.discover.side_effect = discover
    runner = ResearchRunner(provider, reader, ResearchLimits(timeout_seconds=3))
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(runner.generate((MESSAGE,)))
    assert caught.value.code == "timeout"
    assert [a["request_id"] for a in caught.value.audit["calls"]] == ["profile-id", "discovery-id"]
    reader.read.assert_not_called()
    provider.compare.assert_not_called()


def test_external_research_cancellation_preserves_previous_and_active_phase_audit():
    from app.services.llm_provider import ProviderCancelled

    async def run():
        entered = asyncio.Event()
        provider, reader = AsyncMock(), AsyncMock()
        provider.profile.return_value = (profile(), {"request_id": "profile-id"})

        async def discover(*args):
            entered.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                raise ProviderCancelled({"request_id": "active-id", "http_status": 200}) from None

        provider.discover.side_effect = discover
        runner = ResearchRunner(provider, reader, ResearchLimits())
        task = asyncio.create_task(runner.generate((MESSAGE,)))
        await entered.wait()
        task.cancel()
        with pytest.raises(ProviderCancelled) as caught:
            await task
        assert task.cancelled()
        assert [a["request_id"] for a in caught.value.audit["calls"]] == ["profile-id", "active-id"]
        provider.compare.assert_not_called()

    asyncio.run(run())


def test_late_profile_cannot_start_discovery_after_swallowing_cancellation():
    provider, reader = AsyncMock(), AsyncMock()

    async def extract(messages):
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            return profile(), {"request_id": "late-profile"}

    provider.profile.side_effect = extract
    runner = ResearchRunner(provider, reader, ResearchLimits(timeout_seconds=1))
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(runner.generate((MESSAGE,)))
    assert caught.value.code == "timeout"
    provider.discover.assert_not_called()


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


@pytest.mark.parametrize("mutation,reason", [
    ({"message_id": "untrusted-secret-id"}, "unknown_user_message"),
    ({"quote": "untrusted-secret-quote"}, "quote_not_literal"),
    ({"value": "untrusted-secret-value"}, "declared_value_not_literal"),
])
def test_profile_provenance_failure_keeps_only_bounded_diagnostics(mutation, reason):
    r = runner()
    r.provider.profile.return_value = (
        Profile(facts=[profile().facts[0].model_copy(update=mutation)]),
        {"request_id": "synthetic-profile-id", "transport_status": "SUCCEEDED"},
    )
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(r.generate((MESSAGE,)))
    failure = caught.value
    assert failure.code == "invalid_output" and failure.request_id == "synthetic-profile-id"
    assert failure.audit == {"calls": [{
        "request_id": "synthetic-profile-id", "transport_status": "SUCCEEDED",
        "phase": "profile", "validation_stage": "profile_provenance",
        "validation_error_code": reason, "validation_field": "territory",
        "validation_fact_index": 0,
    }]}
    assert "untrusted-secret" not in json.dumps(failure.audit)
    r.provider.profile.assert_awaited_once()
    r.provider.discover.assert_not_awaited()
    r.reader.read.assert_not_awaited()
    r.provider.compare.assert_not_awaited()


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


@pytest.mark.parametrize("mutation,code", [
    ("quote", "evidence_not_literal"),
    ("anchor", "evidence_not_literal"),
    ("source", "unread_source"),
    ("unsupported", "unsupported_claim"),
    ("unofficial", "unverified_temporal_status"),
    ("conflict", "conflict_evidence_not_distinct"),
])
def test_report_rejection_keeps_bounded_diagnostic_and_reader_metadata(mutation, code):
    # Synthetic fixtures, NOT a reconstruction of the lost smoke B response.
    r = runner()
    draft = comparison().model_dump()
    claim = draft["opportunities"][0]["claims"][0]
    if mutation == "quote":
        claim["evidence"][0]["quote"] = "secret-untrusted-fabricated-text"
    elif mutation == "anchor":
        claim["evidence"][0]["anchor"] = "secret-untrusted-anchor"
    elif mutation == "source":
        claim["evidence"][0]["source_id"] = "secret-untrusted-source"
    elif mutation == "unsupported":
        claim["evidence"] = []
    elif mutation == "unofficial":
        r.reader.read.return_value = source().model_copy(update={"official_basis": ""})
    else:
        draft["opportunities"][0]["temporal_status"] = "CONFLICT"
    r.provider.compare.return_value = (Comparison.model_validate(draft), {"http_status": 200})
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(r.generate((MESSAGE,)))
    assert caught.value.code == "invalid_output"
    calls = caught.value.audit["calls"]
    assert calls[-1]["phase"] == "report_validation"
    assert calls[-1]["validation_error_code"] == code
    assert calls[-1]["http_requests"] == 0
    assert calls[-1]["duration_ms"] >= 0
    assert calls[-2] == {"phase": "comparison", "http_status": 200}
    acquired = next(a for a in calls if a["phase"] == "source_acquisition")
    assert acquired["source_index"] == 0 and acquired["source_status"] == "READ"
    assert acquired["text_characters"] == acquired["retained_text_characters"]
    assert acquired["text_characters"] == len(source().passages[0].text)
    encoded = json.dumps(caught.value.audit)
    assert "secret-untrusted" not in encoded
    assert source().requested_url not in encoded
    assert source().passages[0].text not in encoded
    r.provider.profile.assert_awaited_once()
    r.provider.discover.assert_awaited_once()
    r.provider.compare.assert_awaited_once()


def test_report_diagnostic_does_not_forward_arbitrary_schema_error_input():
    from app.services.opportunity_research import report_validation_code

    with pytest.raises(ValidationError) as caught:
        ResearchReport.model_validate({"secret-untrusted-key": "secret-untrusted-value"})
    assert report_validation_code(caught.value) == "report_schema_invalid"


@pytest.mark.parametrize("case_index", [0, 1], ids=["removed_line_breaks", "wrong_source"])
@pytest.mark.parametrize("valid_control", [False, True], ids=["captured_rejection", "control"])
def test_captured_comparison_evidence_contract(case_index, valid_control):
    captured = json.loads(
        (Path(__file__).parents[3] / "evaluation/opportunity-research/v0/"
         "captured-comparison-rejection.json").read_text(encoding="utf-8")
    )
    r = runner()
    sources = [
        source(index, source_id).model_copy(update={
            "passages": [Passage(anchor="text:1", text=text)],
        })
        for index, (source_id, text) in enumerate(captured["passages"].items())
    ]
    r.provider.discover.return_value = ([
        SearchHit(url=s.requested_url, title=s.title, query="fixture", rank=i + 1)
        for i, s in enumerate(sources)
    ], {})
    r.reader.read.side_effect = sources
    case = captured["rejected"][case_index]
    evidence = dict(case["evidence"])
    if case_index == 0:
        assert evidence["quote"] == " ".join(captured["passages"]["s1"].split())
    else:
        assert evidence["quote"] in captured["passages"]["s2"]
    if valid_control:
        # Constructed positive controls, not edits to/replays of the live output.
        if case_index == 0:
            evidence["quote"] = captured["passages"]["s1"]
        else:
            evidence["source_id"] = "s2"
    r.provider.compare.return_value = (Comparison(opportunities=[Opportunity(
        temporal_status="UNKNOWN",
        questions=[],
        claims=[Claim(field=case["field"], text="Minimized captured evidence case",
                      nature="SOURCE_FACT", evidence=[Evidence(**evidence)])],
    )]), {"http_status": 200})
    if valid_control:
        result = asyncio.run(r.generate((MESSAGE,)))
        assert ResearchReport.model_validate(result.research_report).opportunities
    else:
        with pytest.raises(ProviderFailure) as caught:
            asyncio.run(r.generate((MESSAGE,)))
        assert caught.value.code == "invalid_output"
        assert caught.value.audit["calls"][-1]["validation_error_code"] == "evidence_not_literal"
    r.provider.compare.assert_awaited_once()


@pytest.mark.parametrize("case", ["single", "duplicate", "wrong_anchor", "invented", "unread"])
def test_conflict_requires_two_distinct_valid_temporal_references(case):
    report = asyncio.run(runner().generate((MESSAGE,))).research_report
    opportunity = report["opportunities"][0]
    opportunity["temporal_status"] = "CONFLICT"
    if case == "duplicate":
        opportunity["claims"].append(opportunity["claims"][0].copy())
    elif case != "single":
        report["sources"].append(source(2, "s2").model_dump(mode="json"))
        other = comparison(2).opportunities[0].claims[0].model_dump()
        other["evidence"][0]["source_id"] = "s2"
        opportunity["claims"].append(other)
        if case == "wrong_anchor":
            other["evidence"][0]["anchor"] = "missing"
        elif case == "invented":
            other["evidence"][0]["quote"] = "invented quote"
        else:
            report["sources"][1]["status"] = "INACCESSIBLE"
    with pytest.raises(ValidationError):
        ResearchReport.model_validate(report)
