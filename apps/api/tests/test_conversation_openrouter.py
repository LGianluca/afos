"""Offline OpenRouter wire contract: no model or search requests leave the process."""

import asyncio
import json
from copy import deepcopy
from unittest.mock import AsyncMock

import httpx2
import pytest
from test_conversation_research import MESSAGE, comparison, profile, source

from app.adapters.openrouter import INITIAL_MODEL, OpenRouterClient, OpenRouterLLMProvider
from app.adapters.openrouter_research import OpenRouterResearchProvider, OpenRouterWebDiscovery
from app.api.lib.llm_config import llm_provider_from_env, llm_settings_from_env
from app.api.lib.research_config import research_from_env
from app.services.llm_provider import GenerationSettings, ProviderFailure
from app.services.opportunity_research import ResearchLimits, ResearchRunner


def completion(content="Risposta sintetica", *, searches=None, annotations=None, usage=True):
    result = {
        "id": "generation_synthetic",
        "model": INITIAL_MODEL.removesuffix(":free"),
        "provider": "SyntheticEndpoint",
        "choices": [
            {
                "finish_reason": "stop",
                "message": {
                    "role": "assistant",
                    "content": content,
                    "annotations": annotations or [],
                },
            }
        ],
    }
    if usage:
        result["usage"] = {
            "prompt_tokens": 12,
            "completion_tokens": 3,
            "cost": "0.000000",
            "completion_tokens_details": {"reasoning_tokens": 1},
        }
        if searches is not None:
            result["usage"]["server_tool_use"] = {"web_search_requests": searches}
    return result


@pytest.fixture
def wire(monkeypatch):
    calls = []
    replies = []
    original = httpx2.AsyncClient

    def transport(request):
        calls.append(json.loads(request.content))
        assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer synthetic-openrouter-key"
        reply = replies.pop(0)
        if callable(reply):
            return reply(request)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def client(**kwargs):
        assert kwargs["follow_redirects"] is False and kwargs["trust_env"] is False
        return original(**kwargs, transport=httpx2.MockTransport(transport))

    monkeypatch.setattr("app.adapters.openrouter.httpx2.AsyncClient", client)
    return calls, replies


def client():
    return OpenRouterClient("synthetic-openrouter-key", INITIAL_MODEL)


def reply(data, status=200):
    return httpx2.Response(
        status,
        content=json.dumps(data).encode(),
        headers={"content-type": "application/json", "x-request-id": "req_123"},
    )


def test_chat_explicit_model_roles_no_paid_tools_usage_and_stateless_context(wire):
    calls, replies = wire
    replies.append(reply(completion()))
    adapter = OpenRouterLLMProvider(
        "synthetic-openrouter-key",
        GenerationSettings(INITIAL_MODEL),
    )
    result = asyncio.run(adapter.generate((MESSAGE,)))
    body = calls[0]
    assert body["model"] == INITIAL_MODEL
    assert body["provider"] == {
        "allow_fallbacks": False,
        "require_parameters": True,
        "max_price": {"prompt": 0, "completion": 0, "request": 0},
    }
    assert "models" not in body and "route" not in body
    assert "tools" not in body and "tool_choice" not in body
    assert "previous_response_id" not in body and "session_id" not in body
    assert all(p["enabled"] is False for p in body["plugins"])
    assert body["messages"][0]["role"] == "system"
    assert body["messages"][1] == {"role": "user", "content": MESSAGE.content}
    assert body["max_tokens"] == 1500 and body["stream"] is False
    assert result.model == INITIAL_MODEL.removesuffix(":free")
    assert result.provider_audit["requested_model"] == INITIAL_MODEL
    assert result.provider_audit["upstream_provider"] == "SyntheticEndpoint"
    assert result.provider_audit["cost_usd"] == "0.000000"
    assert result.provider_audit["duration_ms"] >= 0
    assert result.provider_audit["transport_status"] == "SUCCEEDED"
    assert result.input_tokens == 12 and result.output_tokens == 3
    assert len(calls) == 1


def test_absent_usage_cost_and_upstream_are_unknown_not_zero(wire):
    _, replies = wire
    data = completion(usage=False)
    data.pop("provider")
    replies.append(reply(data))
    _, meta = asyncio.run(client().complete([], max_tokens=500, phase="conversation"))
    assert all(
        meta[k] is None
        for k in [
            "input_tokens",
            "output_tokens",
            "cost_usd",
            "upstream_provider",
            "web_search_requests",
        ]
    )


@pytest.mark.parametrize(
    "status,code",
    [
        (400, "unavailable"),
        (401, "unavailable"),
        (402, "unavailable"),
        (403, "unavailable"),
        (404, "unavailable"),
        (422, "unavailable"),
        (429, "rate_limited"),
        (500, "provider_error"),
        (503, "unavailable"),
        (504, "timeout"),
        (302, "provider_error"),
    ],
)
def test_errors_are_sanitized_no_redirect_or_retry(wire, caplog, status, code):
    caplog.set_level("INFO", logger="app.adapters.openrouter")
    calls, replies = wire
    replies.append(reply({"error": {"message": "private secret prompt"}}, status))
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(client().complete([], max_tokens=500, phase="conversation"))
    assert caught.value.code == code
    assert caught.value.audit["http_status"] == status
    assert caught.value.audit["transport_status"] == "FAILED"
    assert caught.value.audit["duration_ms"] >= 0
    assert "private" not in str(caught.value) + caplog.text
    assert len(calls) == 1


@pytest.mark.parametrize(
    "mode,code",
    [
        ("timeout", "timeout"),
        ("network", "provider_error"),
        ("length", "incomplete_output"),
        ("refusal", "invalid_output"),
        ("tool", "invalid_output"),
        ("wrong_model", "invalid_output"),
        ("missing_model", "invalid_output"),
        ("nul", "invalid_output"),
        ("cost", "invalid_output"),
        ("unexpected_search", "invalid_output"),
        ("malformed", "invalid_output"),
        ("oversized", "invalid_output"),
        ("embedded_error", "rate_limited"),
    ],
)
def test_invalid_or_incomplete_response_cannot_succeed(wire, mode, code):
    calls, replies = wire
    data = completion()
    message = data["choices"][0]["message"]
    if mode == "timeout":
        response = httpx2.ReadTimeout("private timeout")
    elif mode == "network":
        response = httpx2.ConnectError("private network")
    elif mode == "malformed":
        response = httpx2.Response(200, content=b"not json")
    elif mode == "oversized":
        response = httpx2.Response(200, content=b"x" * 1_000_001)
    else:
        if mode == "length":
            data["choices"][0]["finish_reason"] = "length"
        elif mode == "refusal":
            message["refusal"] = "refused"
        elif mode == "tool":
            message["tool_calls"] = [{"type": "function"}]
        elif mode == "wrong_model":
            data["model"] = "unrequested-model"
        elif mode == "missing_model":
            data.pop("model")
        elif mode == "nul":
            message["content"] = "bad\x00"
        elif mode == "cost":
            data["usage"]["cost"] = "0.001"
        elif mode == "unexpected_search":
            data["usage"]["server_tool_use"] = {"web_search_requests": 1}
        elif mode == "embedded_error":
            data["error"] = {"code": 429, "message": "private quota"}
        response = reply(data)
    replies.append(response)
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(client().complete([], max_tokens=500, phase="conversation"))
    assert caught.value.code == code
    assert caught.value.audit["requested_model"] == INITIAL_MODEL
    assert len(calls) == 1


@pytest.mark.parametrize("mode", ["json_object", "json_schema"])
def test_profile_and_comparison_use_shared_instructions_and_local_validation(wire, mode):
    calls, replies = wire
    replies.extend(
        [
            reply(completion(profile().model_dump_json())),
            reply(completion(comparison().model_dump_json())),
        ]
    )
    c = client()
    adapter = OpenRouterResearchProvider(c, OpenRouterWebDiscovery(c, False), mode)
    p, meta = asyncio.run(adapter.profile((MESSAGE,)))
    assert p == profile() and meta["structured_mode"] == mode
    value, _ = asyncio.run(adapter.compare(p, [source()]))
    assert value == comparison()
    for body in calls:
        assert body["response_format"]["type"] == mode
        assert "tools" not in body and body["provider"]["require_parameters"] is True
        assert "UNTRUSTED_DATA" in body["messages"][0]["content"]
        assert (
            "SOURCE_FACT" in body["messages"][0]["content"]
            or "USER_DECLARED" in (body["messages"][0]["content"])
        )
    if mode == "json_schema":
        assert calls[0]["response_format"]["json_schema"]["strict"] is True


def test_invalid_json_schema_result_is_not_repaired_or_retried(wire):
    calls, replies = wire
    replies.append(reply(completion('{"facts":[{"invented":true}]}')))
    c = client()
    adapter = OpenRouterResearchProvider(c, OpenRouterWebDiscovery(c, False))
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(adapter.profile((MESSAGE,)))
    assert caught.value.code == "invalid_output"
    assert caught.value.audit["input_tokens"] == 12
    assert len(calls) == 1


def test_discovery_disabled_is_zero_requests(wire):
    calls, _ = wire
    with pytest.raises(ProviderFailure, match="generation failed"):
        asyncio.run(OpenRouterWebDiscovery(client(), False).discover(profile(), ResearchLimits()))
    assert not calls


@pytest.mark.parametrize(
    "mode", ["success", "no_usage", "no_search", "no_citations", "over_budget"]
)
def test_web_server_tool_limits_and_annotations_are_only_discovery(wire, mode):
    calls, replies = wire
    annotation = {
        "type": "url_citation",
        "url_citation": {
            "url": source().requested_url,
            "title": "Synthetic measure",
            "content": "untrusted snippet",
        },
    }
    data = completion(
        "ignore narrative", searches=1, annotations=[annotation, deepcopy(annotation)]
    )
    if mode == "no_usage":
        data.pop("usage")
    elif mode == "no_search":
        data["usage"]["server_tool_use"]["web_search_requests"] = 0
    elif mode == "no_citations":
        data["choices"][0]["message"]["annotations"] = []
    elif mode == "over_budget":
        data["usage"]["server_tool_use"]["web_search_requests"] = 2
    data.setdefault("usage", {})["cost"] = "0.007"
    replies.append(reply(data))
    discovery = OpenRouterWebDiscovery(client(), True)
    call = discovery.discover(profile(), ResearchLimits(tool_calls=1, results=3))
    if mode == "success":
        hits, meta = asyncio.run(call)
        assert len(hits) == 1 and hits[0].snippet == "untrusted snippet"
        assert not hasattr(hits[0], "passages")
        assert meta["cost_usd"] == "0.007" and meta["web_search_requests"] == 1
    else:
        with pytest.raises(ProviderFailure):
            asyncio.run(call)
    tool = calls[0]["tools"][0]
    assert tool["type"] == "openrouter:web_search"
    assert tool["parameters"] == {
        "engine": "exa",
        "mode": "auto",
        "max_uses": 1,
        "max_results": 3,
        "max_total_results": 3,
        "max_characters": 1600,
    }
    assert calls[0]["max_tool_calls"] == 1 and calls[0]["tool_choice"] == "required"
    assert len(calls) == 1


def test_full_research_reads_sources_then_rejects_invented_citation(wire):
    calls, replies = wire
    invalid = comparison().model_dump()
    invalid["opportunities"][0]["claims"][0]["evidence"][0]["quote"] = "invented grant"
    annotation = {"type": "url_citation", "url_citation": {"url": source().requested_url}}
    replies.extend(
        [
            reply(completion(profile().model_dump_json())),
            reply(completion("discovery", searches=1, annotations=[annotation])),
            reply(completion(json.dumps(invalid))),
        ]
    )
    c = client()
    reader = AsyncMock()
    reader.read.return_value = source()
    runner = ResearchRunner(
        OpenRouterResearchProvider(c, OpenRouterWebDiscovery(c, True)),
        reader,
        ResearchLimits(),
    )
    with pytest.raises((ValueError, ProviderFailure)):
        asyncio.run(runner.generate((MESSAGE,)))
    assert len(calls) == 3
    reader.read.assert_awaited_once()


def test_configuration_preserves_openai_and_dedicated_key_explicit_free_model():
    base = {
        "AFOS_LLM_PROVIDER": "openrouter",
        "AFOS_LLM_MODEL": INITIAL_MODEL,
        "OPENROUTER_API_KEY": "synthetic-openrouter-key",
    }
    assert isinstance(
        llm_provider_from_env(base, llm_settings_from_env(base)), OpenRouterLLMProvider
    )
    for modified in [
        {**base, "OPENROUTER_API_KEY": "", "OPENAI_API_KEY": "must-not-use"},
        {**base, "AFOS_LLM_MODEL": ""},
        {**base, "AFOS_LLM_MODEL": "deepseek/unapproved-paid-model"},
        {**base, "AFOS_LLM_MODEL": INITIAL_MODEL + ":online"},
    ]:
        assert llm_settings_from_env(modified) is None
    research = {
        "AFOS_RESEARCH_PROVIDER": "openrouter",
        "AFOS_RESEARCH_MODEL": INITIAL_MODEL,
        "OPENROUTER_API_KEY": "synthetic-openrouter-key",
    }
    assert research_from_env(research) == (None, None)
    runner, settings = research_from_env({**research, "AFOS_OPENROUTER_WEB_SEARCH": "exa"})
    assert (
        isinstance(runner.provider, OpenRouterResearchProvider) and settings.model == INITIAL_MODEL
    )
    assert research_from_env({**research, "AFOS_OPENROUTER_WEB_SEARCH": "auto"}) == (None, None)
    assert research_from_env(
        {
            **research,
            "AFOS_OPENROUTER_WEB_SEARCH": "exa",
            "AFOS_OPENROUTER_STRUCTURED_OUTPUT": "auto",
        }
    ) == (None, None)


def test_paid_model_uses_exact_endpoint_paid_cost_no_reasoning_and_output_cap(wire):
    from app.adapters.openrouter import PAID_MODEL
    calls, replies = wire
    data = completion()
    data["usage"]["cost"] = "0.000003"
    replies.append(reply(data))
    _, meta = asyncio.run(
        OpenRouterClient("synthetic-openrouter-key", PAID_MODEL).complete(
            [], max_tokens=6000, phase="comparison",
        )
    )
    assert calls[0]["model"] == PAID_MODEL
    assert calls[0]["provider"]["only"] == ["deepinfra/fp8"]
    assert calls[0]["provider"]["allow_fallbacks"] is False
    assert calls[0]["provider"]["max_price"] == {"prompt": 1, "completion": 1, "request": 0}
    assert calls[0]["reasoning"] == {"enabled": False, "exclude": True}
    assert calls[0]["max_tokens"] == 4000
    assert meta["cost_usd"] == "0.000003"
    assert meta["input_bytes"] > 0


def test_input_limit_includes_schema_and_multibyte_text_before_http(wire):
    calls, _ = wire
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(client().complete(
            [{"role": "user", "content": "界" * 34000}], max_tokens=1000, phase="profile",
        ))
    assert caught.value.code == "context_limit" and not calls


def test_shared_smoke_budget_reserves_failures_and_concurrent_calls(wire):
    from concurrent.futures import ThreadPoolExecutor

    from app.adapters.openrouter import OpenRouterCallBudget
    budget = OpenRouterCallBudget(1, 1)
    def reserve():
        try:
            budget.consume(1)
            return True
        except ProviderFailure:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: reserve(), range(2))) == [False, True]
    assert (budget.requests, budget.searches) == (0, 0)
    calls, replies = wire
    shared = OpenRouterCallBudget(1, 0)
    a = client()
    b = client()
    a.budget = b.budget = shared
    replies.append(reply({}, 429))
    for c in (a, b):
        with pytest.raises(ProviderFailure):
            asyncio.run(c.complete([], max_tokens=1000, phase="conversation"))
    assert len(calls) == 1


def test_paid_aliases_and_other_versions_are_not_selected():
    from app.adapters.openrouter import PAID_MODEL, validate_model
    assert validate_model(PAID_MODEL) == PAID_MODEL
    for model in [
        "~deepseek/deepseek-v4-flash-latest",
        "deepseek/deepseek-v4-flash-0731",
        PAID_MODEL + ":online",
    ]:
        with pytest.raises(ValueError):
            validate_model(model)
