"""Synthetic Exa protocol fixtures; all HTTP uses MockTransport, never live credentials."""

import asyncio
import json
from unittest.mock import AsyncMock

import httpx2
import pytest
from test_conversation_research import MESSAGE, comparison, profile, source

from app.adapters.exa_discovery import ENDPOINT, ExaWebDiscovery, discovery_query
from app.adapters.openrouter import PAID_MODEL, OpenRouterClient
from app.adapters.openrouter_research import OpenRouterResearchProvider
from app.api.lib.research_config import research_from_env
from app.services.llm_provider import ProviderCancelled, ProviderFailure
from app.services.opportunity_research import ResearchLimits, ResearchRunner


@pytest.fixture
def wire(monkeypatch):
    calls, replies = [], []
    original = httpx2.AsyncClient

    async def transport(request):
        assert str(request.url) == ENDPOINT
        assert request.headers["x-api-key"] == "synthetic-exa"
        assert "authorization" not in request.headers
        calls.append(json.loads(request.content))
        result = replies.pop(0)
        if callable(result):
            return await result(request)
        if isinstance(result, Exception):
            raise result
        return result

    def client(**kwargs):
        assert kwargs == {"timeout": 100, "follow_redirects": False, "trust_env": False}
        return original(**kwargs, transport=httpx2.MockTransport(transport))

    monkeypatch.setattr("app.adapters.exa_discovery.httpx2.AsyncClient", client)
    return calls, replies


def response(results=None, **extra):
    return httpx2.Response(
        200,
        json={
            "requestId": "synthetic-request",
            "results": (
                [{"url": "https://example.org/notice", "title": "Synthetic notice"}]
                if results is None
                else results
            ),
            **extra,
        },
    )


def test_exa_wire_and_empty_results(wire):
    calls, replies = wire
    replies.extend([response(costDollars={"total": 0.007}), response([])])
    discovery = ExaWebDiscovery("synthetic-exa")
    hits, audit = asyncio.run(discovery.discover(profile(), ResearchLimits()))
    assert len(hits) == 1 and hits[0].snippet == ""
    assert audit["cost_usd"] is None and audit["estimated_cost_usd"] == "0.007"
    assert audit["remote_search_attested"] and audit["search_requests"] == 1
    assert calls[0] == {
        "query": discovery_query(profile()),
        "type": "auto",
        "numResults": 3,
        "contents": {"text": False, "highlights": False},
    }
    hits, audit = asyncio.run(discovery.discover(profile(), ResearchLimits()))
    assert hits == [] and audit["result_count"] == 0
    assert audit["estimated_cost_usd"] is None


@pytest.mark.parametrize(
    "results",
    [
        None,
        {},
        [None],
        [{"url": "http://example.org"}],
        [{"url": "https:///bad"}],
        [{"url": "https://key:secret@example.org"}],
        [{"url": "https://example.org", "title": 1}],
        [{"url": "https://example.org", "title": "bad\x00"}],
        [{"url": "https://example.org"}] * 4,
    ],
)
def test_invalid_results_fail_closed(wire, results):
    calls, replies = wire
    replies.append(httpx2.Response(200, json={"results": results}))
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(ExaWebDiscovery("synthetic-exa").discover(profile(), ResearchLimits()))
    assert caught.value.code == "invalid_output" and len(calls) == 1


def test_duplicate_leads_and_untrusted_text(wire):
    _, replies = wire
    replies.append(response([{"url": "https://example.org", "text": "not evidence"}] * 2))
    hits, _ = asyncio.run(ExaWebDiscovery("synthetic-exa").discover(profile(), ResearchLimits()))
    assert len(hits) == 1 and hits[0].snippet == ""


@pytest.mark.parametrize(
    "status,code",
    [
        (401, "unavailable"),
        (402, "unavailable"),
        (429, "rate_limited"),
        (500, "provider_error"),
        (302, "provider_error"),
    ],
)
def test_errors_no_retry_and_no_secrets(wire, caplog, status, code):
    calls, replies = wire
    replies.append(
        httpx2.Response(
            status,
            json={"error": "secret prompt", "tag": "secret", "requestId": "synthetic-exa"},
            headers={"Retry-After": "30"},
        )
    )
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(ExaWebDiscovery("synthetic-exa").discover(profile(), ResearchLimits()))
    assert caught.value.code == code and len(calls) == 1
    assert caught.value.audit["retry_after"] == "30"
    assert "secret" not in json.dumps(caught.value.audit) + caplog.text
    assert caught.value.audit["request_id"] is None


@pytest.mark.parametrize(
    "error,code",
    [(httpx2.ReadTimeout("secret"), "timeout"), (httpx2.ConnectError("secret"), "provider_error")],
)
def test_transport_errors(wire, error, code):
    calls, replies = wire
    replies.append(error)
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(ExaWebDiscovery("synthetic-exa").discover(profile(), ResearchLimits()))
    assert caught.value.code == code and len(calls) == 1
    assert caught.value.audit["search_requests"] is None


def test_cancellation_preserves_audit_and_no_late_result(wire):
    calls, replies = wire

    async def slow(request):
        await asyncio.sleep(10)
        return response()

    replies.append(slow)

    async def run():
        task = asyncio.create_task(
            ExaWebDiscovery("synthetic-exa").discover(profile(), ResearchLimits())
        )
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(ProviderCancelled) as caught:
            await task
        assert caught.value.audit["error_code"] == "cancelled"

    asyncio.run(run())
    assert len(calls) == 1


def test_budget_blocks_before_http(wire):
    calls, _ = wire

    class Budget:
        def reserve_exa(self):
            raise ProviderFailure("unavailable")

    with pytest.raises(ProviderFailure):
        asyncio.run(
            ExaWebDiscovery("synthetic-exa", budget=Budget()).discover(profile(), ResearchLimits())
        )
    assert not calls


@pytest.mark.parametrize("body", [b"not json", b"x" * 200001], ids=["invalid-json", "oversized"])
def test_response_size_and_json_bound(wire, body):
    calls, replies = wire
    replies.append(httpx2.Response(200, content=body))
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(ExaWebDiscovery("synthetic-exa").discover(profile(), ResearchLimits()))
    assert caught.value.code == "invalid_output" and len(calls) == 1


def test_outer_deadline_cancels_exa_without_renewal(wire):
    _, replies = wire

    async def slow(request):
        await asyncio.sleep(10)
        return response()
    replies.append(slow)
    async def run():
        async with asyncio.timeout(.02):
            await ExaWebDiscovery("synthetic-exa").discover(profile(), ResearchLimits())
    with pytest.raises(TimeoutError) as caught:
        asyncio.run(run())
    assert isinstance(caught.value.__cause__, ProviderCancelled)
    assert caught.value.__cause__.audit["search_requests"] is None


def test_real_ledger_observes_remote_search_without_charging_openrouter(wire, tmp_path):
    from test_openrouter_smoke_ledger import Budget, exhausted_ledger

    calls, replies = wire
    path, historical = exhausted_ledger(tmp_path)
    budget = Budget(path, "epoch")
    budget.grant_services("synthetic-only", openrouter_posts=0, exa_posts=1, searches=1)
    replies.append(response([]))
    asyncio.run(
        ExaWebDiscovery("synthetic-exa", budget=budget).discover(profile(), ResearchLimits())
    )
    data = json.loads(path.read_text())
    assert all(data[k] == value for k, value in historical.items())
    assert len(calls) == 1 and budget.requests == budget.exa_posts == budget.searches == 0
    audit = data["services"]["observations"][0]["audit"]
    assert audit["remote_search_attested"] and audit["search_requests"] == 1
    assert audit["cost_usd"] is None


def test_config_separate_credentials_and_no_fallback():
    env = {
        "AFOS_RESEARCH_PROVIDER": "openrouter",
        "AFOS_RESEARCH_MODEL": PAID_MODEL,
        "OPENROUTER_API_KEY": "synthetic-or",
        "AFOS_RESEARCH_DISCOVERY_PROVIDER": "exa",
        "EXA_API_KEY": "synthetic-exa",
        "AFOS_OPENROUTER_WEB_SEARCH": "disabled",
    }
    runner, _ = research_from_env(env)
    assert isinstance(runner.provider.discovery, ExaWebDiscovery)
    assert research_from_env(env, openrouter_budget=object()) == (None, None)
    for modified in (
        {"EXA_API_KEY": ""},
        {"OPENROUTER_API_KEY": ""},
        {"AFOS_RESEARCH_DISCOVERY_PROVIDER": "unknown"},
    ):
        assert research_from_env(env | modified) == (None, None)


@pytest.mark.parametrize("invalid", [False, True])
def test_orchestrated_discovery_with_existing_reader_boundary(wire, monkeypatch, invalid):
    from app.adapters.research_sources import IsolatedSourceReader

    calls, replies = wire
    replies.append(response([{"url": source().requested_url, "title": "Synthetic source"}]))
    # Exercise the existing reader's subprocess payload and restricted environment;
    # replace only the external process so no DNS/source HTTP is performed.
    process = AsyncMock()
    process.returncode = 0
    process.communicate.return_value = (source().model_dump_json().encode(), b"")
    spawn = AsyncMock(return_value=process)
    monkeypatch.setattr("app.adapters.research_sources.asyncio.create_subprocess_exec", spawn)
    monkeypatch.setenv("EXA_API_KEY", "must-not-reach-reader")
    client = OpenRouterClient("synthetic-or", PAID_MODEL)
    provider = OpenRouterResearchProvider(client, ExaWebDiscovery("synthetic-exa"))
    provider.profile = AsyncMock(return_value=(profile(), {"phase": "profile"}))
    drafted = comparison()
    if invalid:
        raw = drafted.model_dump()
        raw["opportunities"][0]["claims"][0]["evidence"][0]["quote"] = "invented evidence"
        drafted = type(drafted).model_validate(raw)
    provider.compare = AsyncMock(return_value=(drafted, {"phase": "comparison"}))
    runner = ResearchRunner(provider, IsolatedSourceReader(), ResearchLimits())
    if invalid:
        with pytest.raises((ProviderFailure, ValueError)):
            asyncio.run(runner.generate((MESSAGE,)))
    else:
        result = asyncio.run(runner.generate((MESSAGE,)))
        assert result.research_report is not None
    assert len(calls) == 1
    assert "EXA_API_KEY" not in spawn.call_args.kwargs["env"]
    provider.profile.assert_awaited_once()
    provider.compare.assert_awaited_once()
