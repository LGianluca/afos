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


def test_budget_reservation_failure_has_zero_http_audit(wire):
    from app.adapters.openrouter import OpenRouterCallBudget

    calls, _ = wire
    budget = OpenRouterCallBudget(1, 0)
    budget.consume(0)
    client = OpenRouterClient("synthetic-openrouter-key", INITIAL_MODEL, 45, budget=budget)
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(client.complete([], max_tokens=100, phase="conversation"))
    assert caught.value.code == "budget_exhausted"
    assert caught.value.audit["http_requests"] == 0
    assert caught.value.audit["phase"] == "conversation"
    assert not calls


@pytest.fixture
def wire(monkeypatch):
    # Resolve the SDK's lazy HTTP subclasses before replacing the shared httpx2 client.
    from openai import AsyncOpenAI  # noqa: F401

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


def test_comparison_serialized_payload_limit_is_inclusive_and_precedes_budget(wire, monkeypatch):
    from app.adapters import openrouter

    calls, replies = wire
    budget = openrouter.OpenRouterCallBudget(3, 0)
    c = OpenRouterClient("synthetic-openrouter-key", INITIAL_MODEL, budget=budget)
    messages = [{"role": "user", "content": 'Unicode è, newline\n and "JSON escapes"'}]
    replies.append(reply(completion()))
    _, meta = asyncio.run(c.complete(messages, max_tokens=500, phase="comparison"))
    size = meta["input_bytes"]
    assert size == len(json.dumps(calls[0], ensure_ascii=False).encode("utf-8"))
    monkeypatch.setattr(openrouter, "MAX_INPUT_BYTES", size)
    replies.append(reply(completion()))
    asyncio.run(c.complete(messages, max_tokens=500, phase="comparison"))
    monkeypatch.setattr(openrouter, "MAX_INPUT_BYTES", size - 1)
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(c.complete(messages, max_tokens=500, phase="comparison"))
    assert caught.value.code == "context_limit"
    assert caught.value.audit["http_requests"] == 0
    assert caught.value.audit["input_bytes"] == size
    assert caught.value.audit["validation_error_code"] == "serialized_payload_exceeds_limit"
    assert budget.requests == 1 and len(calls) == 2
    assert messages[0]["content"] == 'Unicode è, newline\n and "JSON escapes"'


def test_large_comparison_fails_with_audit_without_truncating_sources(wire):
    from app.adapters.openrouter import OpenRouterCallBudget
    from app.services.opportunity_research import Passage

    calls, _ = wire
    budget = OpenRouterCallBudget(1, 0)
    c = OpenRouterClient("synthetic-openrouter-key", INITIAL_MODEL, budget=budget)
    provider = OpenRouterResearchProvider(c, OpenRouterWebDiscovery(c, False))
    s = source().model_copy(update={"passages": [
        Passage(anchor=f"page:{i}", text=("\u20ac" * 1500 + ". ") * 7) for i in range(4)
    ]})
    original = s.model_dump_json()
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(provider.compare(profile(), [s]))
    assert caught.value.audit["phase"] == "comparison"
    assert caught.value.audit["http_requests"] == 0
    assert caught.value.audit["input_bytes"] > 100000
    assert caught.value.code == "context_limit" and budget.requests == 1 and not calls
    assert s.model_dump_json() == original


@pytest.mark.parametrize("usage,shape,counter_shape", [
    ({}, "missing", "missing"),
    ({"server_tool_use": None}, "null", "missing"),
    ({"server_tool_use": "private prompt"}, "string", "missing"),
    ({"server_tool_use": {"web_search_requests": "private key"}}, "object", "string"),
])
def test_response_diagnostics_are_bounded_shapes_not_payloads(usage, shape, counter_shape):
    from app.adapters.openrouter import response_diagnostics

    secret = "sk-synthetic-secret"
    parsed = {"usage": usage, secret: "private", "choices": [{
        "finish_reason": secret, "native_finish_reason": "private" * 10000,
        "message": {"content": secret, "annotations": [
            {"url_citation": {"url": f"https://example.org/?token={secret}"}},
        ], "tool_calls": [{"arguments": secret}]},
    }]}
    meta = response_diagnostics(parsed)
    assert meta["server_tool_use_shape"] == shape
    assert meta["web_search_requests_shape"] == counter_shape
    assert meta["finish_reason"] == meta["native_finish_reason"] == "other"
    assert meta["annotation_count"] == 1
    serialized = json.dumps(meta)
    assert len(serialized) < 1600
    assert secret not in serialized and "private" not in serialized
    assert "https:" not in serialized and "arguments" not in serialized


@pytest.mark.parametrize("content", [None, "", "   "])
def test_discovery_leads_do_not_require_narrative(wire, content):
    # Synthetic protocol fixture, not a reconstruction of the lost live body.
    calls, replies = wire
    annotations = [{"type": "url_citation", "url_citation": {
        "url": "https://example.org/notice", "title": "Synthetic notice",
    }}]
    replies.append(reply(completion(content, annotations=annotations)))
    hits, meta = asyncio.run(OpenRouterWebDiscovery(client(), True).discover(
        profile(), ResearchLimits(tool_calls=1, results=3)))
    assert len(hits) == 1 and meta["search_attested"] is True
    assert meta["web_search_requests"] is None
    assert len(calls) == 1


@pytest.mark.parametrize("phase", ["conversation", "comparison", "profile"])
def test_non_discovery_still_requires_narrative(wire, phase):
    _, replies = wire
    replies.append(reply(completion(None, annotations=[{
        "type": "url_citation", "url_citation": {"url": "https://example.org/notice"},
    }])))
    with pytest.raises(ProviderFailure):
        asyncio.run(client().complete([], max_tokens=500, phase=phase))


@pytest.mark.parametrize("mode", [
    "pending", "tool_calls_without_calls", "length", "error", "cancelled",
    "missing_citations", "malformed_citation", "pending_with_stop",
])
def test_discovery_completion_rejects_unfinished_or_unusable_results(wire, mode):
    calls, replies = wire
    data = completion(None, annotations=[{
        "type": "url_citation", "url_citation": {"url": "https://example.org/notice"},
    }])
    choice = data["choices"][0]
    message = choice["message"]
    if mode in {"pending", "pending_with_stop"}:
        message["tool_calls"] = [{"id": "synthetic_call", "type": "function",
                                  "function": {"name": "openrouter:web_search",
                                               "arguments": '{"query":"synthetic"}'}}]
    if mode in {"pending", "tool_calls_without_calls"}:
        choice["finish_reason"] = "tool_calls"
    elif mode in {"length", "error", "cancelled"}:
        choice["finish_reason"] = mode
    elif mode == "missing_citations":
        message["annotations"] = []
    elif mode == "malformed_citation":
        message["annotations"][0]["url_citation"]["url"] = "https:///no-host"
    replies.append(reply(data))
    with pytest.raises(ProviderFailure):
        asyncio.run(OpenRouterWebDiscovery(client(), True).discover(
            profile(), ResearchLimits(tool_calls=1, results=3)))
    assert len(calls) == 1  # No implicit continuation or retry.


def test_tool_diagnostics_are_bounded_and_do_not_expose_ids_names_or_arguments():
    from app.adapters.openrouter import response_diagnostics

    message = {"tool_calls": [{"id": "secret-id", "type": "function",
                              "function": {"name": "secret-name",
                                           "arguments": "secret-query"}}] * 100}
    meta = response_diagnostics({"choices": [{"message": message}]})
    assert meta["tool_call_count"] == 100
    assert len(meta["tool_call_shapes"]) == 4
    assert meta["tool_call_shapes"][0] == {
        "type": "function", "name": "other", "id_shape": "string",
        "function_shape": "object", "args_shape": "string",
    }
    assert "secret" not in json.dumps(meta)
    assert len(json.dumps(meta)) < 1600


def test_outer_timeout_preserves_partial_http_audit_at_finalization(wire):
    from datetime import UTC, datetime
    from types import SimpleNamespace
    from unittest.mock import Mock
    from uuid import uuid4

    from app.adapters.openrouter import PAID_MODEL, OpenRouterCallBudget
    from app.services.conversation_orchestrator import ConversationOrchestrator

    class PartialBody(httpx2.AsyncByteStream):
        closed = False

        async def __aiter__(self):
            yield b'{"choices":'
            await asyncio.Event().wait()

        async def aclose(self):
            self.closed = True

    calls, replies = wire
    stream = PartialBody()
    replies.append(httpx2.Response(200, stream=stream, headers={"x-request-id": "req_partial"}))
    budget = OpenRouterCallBudget(3, 1)
    settings = GenerationSettings(PAID_MODEL)
    provider = OpenRouterLLMProvider("synthetic-openrouter-key", settings, budget=budget)
    attempt = SimpleNamespace(
        attempt_id=uuid4(), model=PAID_MODEL, timeout_seconds=0.05,
        created_at=datetime.now(UTC),
    )
    service = Mock()
    service.claim.return_value = (SimpleNamespace(intent="conversation"), attempt, ())
    service.finalize.return_value = SimpleNamespace(status="FAILED")
    service._now.side_effect = lambda: datetime.now(UTC)
    runner = ConversationOrchestrator(service, provider, settings)
    result = asyncio.run(runner.generate(*[uuid4() for _ in range(6)]))
    assert result.status == "FAILED" and len(calls) == 1 and stream.closed
    failure = service.finalize.call_args.args[-1]
    assert service.finalize.call_args.args[-2] is None
    assert failure.code == "timeout" and failure.request_id == "req_partial"
    assert failure.audit["http_status"] == 200
    assert failure.audit["requested_endpoint"] == "deepinfra/fp8"
    assert failure.audit["response_bytes"] == 11
    assert failure.audit["response_complete"] is False
    assert failure.audit["error_code"] == "timeout"
    assert failure.audit["duration_ms"] >= 0
    assert (budget.requests, budget.searches) == (2, 1)
    assert "choices" not in json.dumps(failure.audit)


def test_external_cancellation_remains_cancellation_with_bounded_audit(wire):
    from app.services.llm_provider import ProviderCancelled

    async def run():
        entered = asyncio.Event()

        class WaitingBody(httpx2.AsyncByteStream):
            async def __aiter__(self):
                entered.set()
                await asyncio.Event().wait()
                yield b"never"

        calls, replies = wire
        replies.append(httpx2.Response(200, stream=WaitingBody()))
        task = asyncio.create_task(client().complete([], max_tokens=1500, phase="conversation"))
        await entered.wait()
        task.cancel()
        with pytest.raises(ProviderCancelled) as caught:
            await task
        assert task.cancelled() and len(calls) == 1
        assert caught.value.audit["http_status"] == 200
        assert caught.value.audit["response_bytes"] == 0
        assert caught.value.audit["response_complete"] is False

    asyncio.run(run())


def test_chat_timeouts_are_separate_from_research_and_defaults():
    from app.adapters.openrouter import PAID_MODEL

    env = {
        "AFOS_LLM_PROVIDER": "openrouter", "AFOS_LLM_MODEL": PAID_MODEL,
        "AFOS_RESEARCH_PROVIDER": "openrouter", "AFOS_RESEARCH_MODEL": PAID_MODEL,
        "AFOS_OPENROUTER_WEB_SEARCH": "exa", "OPENROUTER_API_KEY": "synthetic",
        "AFOS_LLM_TIMEOUT_SECONDS": "100",
        "AFOS_LLM_ORCHESTRATION_TIMEOUT_SECONDS": "110",
        "AFOS_LLM_ATTEMPT_DEADLINE_SECONDS": "125",
    }
    settings = llm_settings_from_env(env)
    chat = llm_provider_from_env(env, settings)
    research, research_settings = research_from_env(env)
    assert chat.client.timeout == 100
    assert settings.orchestration_seconds == 110 and settings.deadline_seconds == 125
    assert settings.max_output_tokens == 1500
    assert research.provider.client.timeout == research_settings.orchestration_seconds == 45
    assert research_settings.deadline_seconds == 55
    default = GenerationSettings(PAID_MODEL)
    assert default.timeout_seconds == default.orchestration_seconds == 45
    assert default.deadline_seconds == 55
    for key, value in [
        ("AFOS_LLM_TIMEOUT_SECONDS", "101"),
        ("AFOS_LLM_ORCHESTRATION_TIMEOUT_SECONDS", "99"),
        ("AFOS_LLM_ATTEMPT_DEADLINE_SECONDS", "110"),
        ("AFOS_LLM_ATTEMPT_DEADLINE_SECONDS", "126"),
    ]:
        assert llm_settings_from_env({**env, key: value}) is None


def test_full_research_timeouts_do_not_change_chat():
    from app.adapters.openrouter import PAID_MODEL

    env = {
        "AFOS_LLM_PROVIDER": "openrouter", "AFOS_LLM_MODEL": PAID_MODEL,
        "AFOS_RESEARCH_PROVIDER": "openrouter", "AFOS_RESEARCH_MODEL": PAID_MODEL,
        "OPENROUTER_API_KEY": "synthetic", "AFOS_OPENROUTER_WEB_SEARCH": "exa",
        "AFOS_LLM_TIMEOUT_SECONDS": "100", "AFOS_LLM_ORCHESTRATION_TIMEOUT_SECONDS": "110",
        "AFOS_LLM_ATTEMPT_DEADLINE_SECONDS": "125", "AFOS_RESEARCH_TIMEOUT_SECONDS": "330",
        "AFOS_RESEARCH_PROVIDER_TIMEOUT_SECONDS": "100",
        "AFOS_RESEARCH_ORCHESTRATION_TIMEOUT_SECONDS": "340",
        "AFOS_RESEARCH_ATTEMPT_DEADLINE_SECONDS": "355",
    }
    research, settings = research_from_env(env)
    assert research.limits.timeout_seconds == 330
    assert research.provider.client.timeout == research.provider.discovery.client.timeout == 100
    assert settings.orchestration_seconds == 340 and settings.deadline_seconds == 355
    chat = llm_settings_from_env(env)
    assert (chat.timeout_seconds, chat.orchestration_seconds, chat.deadline_seconds) == (
        100, 110, 125,
    )
    for key, value in [("AFOS_RESEARCH_TIMEOUT_SECONDS", "331"),
                       ("AFOS_RESEARCH_ORCHESTRATION_TIMEOUT_SECONDS", "329"),
                       ("AFOS_RESEARCH_ATTEMPT_DEADLINE_SECONDS", "340"),
                       ("AFOS_RESEARCH_PROVIDER_TIMEOUT_SECONDS", "101")]:
        assert research_from_env({**env, key: value}) == (None, None)


def test_orchestrator_rejects_result_after_provider_swallows_deadline():
    from datetime import UTC, datetime
    from types import SimpleNamespace
    from unittest.mock import Mock
    from uuid import uuid4

    from app.services.conversation_orchestrator import ConversationOrchestrator
    from app.services.llm_provider import LLMResult

    class LateProvider:
        async def generate(self, messages):
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                return LLMResult("late response", INITIAL_MODEL)

    service = Mock()
    attempt = SimpleNamespace(
        attempt_id=uuid4(), model=INITIAL_MODEL, timeout_seconds=0.01,
        created_at=datetime.now(UTC),
    )
    service.claim.return_value = (SimpleNamespace(intent="conversation"), attempt, ())
    service.finalize.return_value = SimpleNamespace(status="FAILED")
    service._now.side_effect = lambda: datetime.now(UTC)
    runner = ConversationOrchestrator(service, LateProvider(), GenerationSettings(INITIAL_MODEL))
    asyncio.run(runner.generate(*[uuid4() for _ in range(6)]))
    assert service.finalize.call_args.args[-2] is None
    assert service.finalize.call_args.args[-1].code == "timeout"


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
def test_profile_and_comparison_use_shared_instructions_and_local_validation(
    wire, mode, monkeypatch,
):
    from app.services import research_drafting
    from app.services.research_evidence import build_catalog
    monkeypatch.setattr(research_drafting, "uuid4", lambda: "synthetic-run")
    catalog = build_catalog([source()], "synthetic-run")
    from pathlib import Path
    path = (Path(__file__).parents[3] /
            "evaluation/opportunity-research/v0/synthetic-generation-comparison.json")
    synthetic = json.loads(path.read_text(encoding="utf-8-sig").replace(
        "EV_SYNTHETIC", catalog.entries[0].evidence_id))
    calls, replies = wire
    replies.extend(
        [
            reply(completion(profile().model_dump_json())),
            reply(completion(json.dumps(synthetic))),
        ]
    )
    c = client()
    adapter = OpenRouterResearchProvider(c, OpenRouterWebDiscovery(c, False), mode)
    p, meta = asyncio.run(adapter.profile((MESSAGE,)))
    assert p == profile() and meta["structured_mode"] == mode
    value, _ = asyncio.run(adapter.compare(p, [source()]))
    assert value.opportunities[0].claims[0].evidence[0].quote == catalog.entries[0].quote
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
        from test_conversation_research_generation import assert_wire_schema
        assert_wire_schema(calls[1]["response_format"]["json_schema"]["schema"],
                           catalog.model_dump(mode="json"))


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
    if mode in {"success", "no_usage"}:
        hits, meta = asyncio.run(call)
        assert len(hits) == 1 and hits[0].snippet == "untrusted snippet"
        assert not hasattr(hits[0], "passages")
        assert meta["cost_usd"] == "0.007"
        assert meta["web_search_requests"] == (1 if mode == "success" else None)
        assert meta["search_attested"] is True
        assert meta["search_count_known"] is (mode == "success")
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
    assert calls[0]["max_tool_calls"] == 1 and calls[0]["tool_choice"] == "auto"
    assert len(calls) == 1


@pytest.mark.parametrize("searches", [1, 0, None, 2])
def test_streamlake_auto_discovery_requires_attested_search_without_retry(wire, searches):
    from app.adapters.openrouter import PAID_MODEL, OpenRouterCallBudget

    calls, replies = wire
    # Minimal public catalog projection, observed 2026-09-08; not the lost live error.
    tool_choices = {"auto": True, "required": False}

    def endpoint(request):
        body = json.loads(request.content)
        if not tool_choices.get(body.get("tool_choice"), False):
            return httpx2.Response(404, json={"error": {"code": 404}})
        data = completion(searches=searches, annotations=[{
            "type": "url_citation",
            "url_citation": {"url": source().requested_url, "content": "untrusted hit"},
        }])
        data["model"] = PAID_MODEL
        return reply(data)

    replies.append(endpoint)
    budget = OpenRouterCallBudget(3, 1)
    transport = OpenRouterClient(
        "synthetic-openrouter-key", PAID_MODEL, 100,
        endpoint="streamlake/fp8", budget=budget,
    )
    call = OpenRouterWebDiscovery(transport, True).discover(
        profile(), ResearchLimits(tool_calls=1, results=3),
    )
    if searches in (1, None):
        hits, audit = asyncio.run(call)
        assert len(hits) == 1 and not hasattr(hits[0], "passages")
        assert audit["web_search_requests"] == searches
        assert audit["search_attested"] is True
        assert audit["search_count_known"] is (searches is not None)
    else:
        with pytest.raises(ProviderFailure) as caught:
            asyncio.run(call)
        assert caught.value.code == "incomplete_output"
        audit = caught.value.audit
    assert audit["http_status"] == 200
    assert len(calls) == 1 and (budget.requests, budget.searches) == (2, 0)
    assert calls[0]["provider"]["only"] == ["streamlake/fp8"]
    assert calls[0]["provider"]["allow_fallbacks"] is False
    assert calls[0]["provider"]["require_parameters"] is True
    assert calls[0]["max_tool_calls"] == 1
    assert calls[0]["reasoning"] == {"enabled": False, "exclude": True}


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
    result = asyncio.run(runner.generate((MESSAGE,)))
    assert result.research_report["status"] == "PARTIAL"
    assert result.research_report["opportunities"] == []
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


@pytest.mark.parametrize("endpoint", [None, "synthetic/fp8"])
def test_paid_model_uses_exact_endpoint_paid_cost_no_reasoning_and_output_cap(wire, endpoint):
    from app.adapters.openrouter import PAID_MODEL
    calls, replies = wire
    data = completion()
    data["usage"]["cost"] = "0.000003"
    replies.append(reply(data))
    _, meta = asyncio.run(
        OpenRouterClient(
            "synthetic-openrouter-key", PAID_MODEL,
            **({"endpoint": endpoint} if endpoint else {}),
        ).complete(
            [], max_tokens=6000, phase="comparison",
        )
    )
    assert calls[0]["model"] == PAID_MODEL
    assert calls[0]["provider"]["only"] == [endpoint or "deepinfra/fp8"]
    assert calls[0]["provider"]["allow_fallbacks"] is False
    assert calls[0]["provider"]["max_price"] == {"prompt": 1, "completion": 1, "request": 0}
    assert calls[0]["reasoning"] == {"enabled": False, "exclude": True}
    assert calls[0]["max_tokens"] == 4000
    assert meta["cost_usd"] == "0.000003"
    assert meta["input_bytes"] > 0


@pytest.mark.parametrize("endpoint", [None, "synthetic/fp8"])
def test_endpoint_config_reaches_chat_research_and_discovery(wire, endpoint):
    from app.adapters.openrouter import PAID_MODEL, OpenRouterCallBudget

    env = {
        "AFOS_LLM_PROVIDER": "openrouter", "AFOS_LLM_MODEL": PAID_MODEL,
        "AFOS_RESEARCH_PROVIDER": "openrouter", "AFOS_RESEARCH_MODEL": PAID_MODEL,
        "AFOS_OPENROUTER_WEB_SEARCH": "exa",
        "OPENROUTER_API_KEY": "synthetic-openrouter-key",
    }
    if endpoint is not None:
        env["AFOS_OPENROUTER_ENDPOINT"] = endpoint
    budget = OpenRouterCallBudget(3, 1)
    settings = llm_settings_from_env(env)
    chat = llm_provider_from_env(env, settings, openrouter_budget=budget)
    research, _ = research_from_env(env, openrouter_budget=budget)
    calls, replies = wire
    for client in (chat.client, research.provider.client, research.provider.discovery.client):
        assert client.endpoint == (endpoint or "deepinfra/fp8")
        assert client.budget is budget and client.timeout == 45 and client.model == PAID_MODEL
        replies.append(reply(completion()))
        asyncio.run(client.complete([], max_tokens=1500, phase="conversation"))
    assert len(calls) == 3
    assert all(call["provider"] == {
        "only": [endpoint or "deepinfra/fp8"], "allow_fallbacks": False,
        "require_parameters": True, "max_price": {"prompt": 1, "completion": 1, "request": 0},
    } for call in calls)
    assert settings.max_output_tokens == 1500
    assert (budget.requests, budget.searches) == (0, 1)


@pytest.mark.parametrize("endpoint", ["", "a,b", "https://example.com", "a b", "a\nb", "a" * 101])
def test_invalid_endpoint_disables_openrouter_configuration(endpoint):
    from app.adapters.openrouter import PAID_MODEL

    env = {
        "AFOS_LLM_PROVIDER": "openrouter", "AFOS_LLM_MODEL": PAID_MODEL,
        "AFOS_RESEARCH_PROVIDER": "openrouter", "AFOS_RESEARCH_MODEL": PAID_MODEL,
        "AFOS_OPENROUTER_WEB_SEARCH": "exa", "AFOS_OPENROUTER_ENDPOINT": endpoint,
        "OPENROUTER_API_KEY": "synthetic-openrouter-key",
    }
    assert llm_settings_from_env(env) is None
    assert research_from_env(env) == (None, None)


def test_endpoint_does_not_change_free_routing_or_openai_configuration(wire):
    calls, replies = wire
    replies.append(reply(completion()))
    asyncio.run(OpenRouterClient(
        "synthetic-openrouter-key", INITIAL_MODEL, endpoint="synthetic/fp8",
    ).complete([], max_tokens=1500, phase="conversation"))
    assert "only" not in calls[0]["provider"]
    assert calls[0]["provider"]["max_price"] == {"prompt": 0, "completion": 0, "request": 0}
    env = {
        "AFOS_LLM_PROVIDER": "openai", "AFOS_LLM_MODEL": "gpt-4.1-mini",
        "OPENAI_API_KEY": "synthetic", "AFOS_OPENROUTER_ENDPOINT": "invalid url",
    }
    assert llm_settings_from_env(env) is not None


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


@pytest.mark.parametrize("status", [429, 503, 200])
def test_error_diagnostic_allowlist_request_id_precedence_and_retry_after(wire, caplog, status):
    calls, replies = wire
    caplog.set_level("INFO", logger="app.adapters.openrouter")
    data = {"id": "body_id", "error": {"code": 429, "message": "private prompt",
        "metadata": {"provider_name": "DeepInfra", "provider_code": 429,
            "request_id": "upstream_id", "raw": "private secret",
            "headers": {"Authorization": "Bearer synthetic-openrouter-key"}}}}
    response = reply(data, status)
    response.headers["retry-after"] = "60"
    response.headers["set-cookie"] = "private cookie"
    replies.append(response)
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(client().complete([], max_tokens=500, phase="conversation"))
    audit = caught.value.audit
    assert audit["http_status"] == status
    assert audit["provider_error_code"] == audit["upstream_error_code"] == 429
    assert audit["upstream_provider"] == "DeepInfra"
    assert audit["request_id"] == caught.value.request_id == "req_123"
    assert audit["retry_after"] == "60"
    assert len(json.dumps(audit)) < 2000
    assert not any(x in json.dumps(audit) + caplog.text for x in [
        "private", "Authorization", "set-cookie", "synthetic-openrouter-key"])
    assert len(calls) == 1


@pytest.mark.parametrize("mode", ["malformed", "oversized", "nested", "compressed",
                                 "unsafe", "missing_header", "read_error", "slow"])
def test_error_body_is_optional_bounded_and_cannot_mask_429(wire, mode):
    calls, replies = wire
    data = {"error": {"code": 429, "metadata": {"request_id": "body_request"}}}
    response = reply(data, 429)
    if mode == "malformed":
        response = httpx2.Response(429, content=b"not json")
    elif mode == "oversized":
        response = httpx2.Response(429, content=b"x" * 16385)
    elif mode == "nested":
        response = httpx2.Response(429, content=b"[" * 1200 + b"]" * 1200)
    elif mode == "compressed":
        response.headers["content-encoding"] = "gzip"
    elif mode == "unsafe":
        response = reply({"error": {"code": "private prompt", "metadata": {
            "provider_name": "synthetic-openrouter-key", "request_id": "sk-secret",
            "provider_code": True}}}, 429)
        response.headers["x-request-id"] = "synthetic-openrouter-key"
        response.headers["retry-after"] = "private secret"
    elif mode == "missing_header":
        del response.headers["x-request-id"]
    elif mode in {"read_error", "slow"}:
        class Stream(httpx2.AsyncByteStream):
            async def __aiter__(self):
                if mode == "slow":
                    await asyncio.sleep(5)
                raise httpx2.ReadError("private error")
                yield b""  # pragma: no cover
        response = httpx2.Response(429, stream=Stream())
    replies.append(response)
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(client().complete([], max_tokens=500, phase="conversation"))
    assert caught.value.code == "rate_limited"
    audit = caught.value.audit
    assert audit["http_status"] == 429 and audit["duration_ms"] < 2000
    if mode == "missing_header":
        assert caught.value.request_id == "body_request"
    if mode == "unsafe":
        assert audit["request_id"] is None
        assert not any(
            k in audit for k in ["provider_error_code", "upstream_error_code", "retry_after"]
        )
        assert "synthetic-openrouter-key" not in json.dumps(audit)
    assert len(calls) == 1


@pytest.mark.parametrize("value,expected", [
    ("00060", "60"), ("Mon, 07 Sep 2026 18:00:00 GMT", "Mon, 07 Sep 2026 18:00:00 GMT"),
    (None, None), ("-1", None), ("1.5", None), ("99999999999", None),
    ("1\r\nAuthorization: secret", None), ("x" * 65, None),
    ("Mon, 99 Sep 2026 18:00:00 GMT", None),
])
def test_retry_after_only_accepts_bounded_standard_values(value, expected):
    from app.adapters.openrouter import retry_after
    assert retry_after(value) == expected
