"""Real SDK wire contract with in-memory HTTP transport, never a provider call."""

import asyncio
import json

import httpx2
import pytest
from openai import AsyncOpenAI

from app.adapters.openai_research import OpenAIResearchProvider
from app.services.llm_provider import LLMMessage, ProviderFailure
from app.services.opportunity_research import Profile, ResearchLimits


@pytest.mark.parametrize("mode", [
    "discovery", "profile", "comparison", "no_tool", "rate_limit", "invalid_json",
])
def test_responses_wire_and_failure_contract(monkeypatch, mode):
    calls, byte_sizes = [], []

    def transport(request):
        body = json.loads(request.content)
        assert request.content == json.dumps(
            body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        byte_sizes.append(len(request.content))
        calls.append(body)
        assert request.url == "https://api.openai.com/v1/responses"
        assert body["store"] is False and body["stream"] is False
        assert body["model"] == "configured-model"
        assert "UNTRUSTED_DATA" in body["instructions"]
        if mode == "rate_limit":
            return httpx2.Response(429, json={"error": {"message": "private detail"}})
        if mode in {"profile", "comparison", "invalid_json"}:
            assert body["tools"] == []
            assert body["text"]["format"]["strict"] is True
            text = '{"facts":[]}' if mode == "profile" else '{"secret":"x"}'
            if mode == "comparison":
                payload = json.loads(body["input"])
                assert body["text"]["format"]["name"] == "GenerationComparison"
                from test_conversation_research_generation import assert_wire_schema
                assert_wire_schema(body["text"]["format"]["schema"], payload["catalog"])
                from pathlib import Path
                path = (Path(__file__).parents[3] /
                        "evaluation/opportunity-research/v0/synthetic-generation-comparison.json")
                text = path.read_text(encoding="utf-8-sig").replace(
                    "EV_SYNTHETIC", payload["catalog"]["entries"][0]["evidence_id"])
            output = [
                {
                    "type": "message",
                    "id": "msg_1",
                    "role": "assistant",
                    "status": "completed",
                    "content": [
                        {
                            "type": "output_text",
                            "text": text,
                            "annotations": [],
                        }
                    ],
                }
            ]
        else:
            assert body["tools"] == [{"type": "web_search", "search_context_size": "low"}]
            assert body["tool_choice"] == {"type": "web_search"}
            assert body["max_tool_calls"] == 3
            assert body["include"] == ["web_search_call.action.sources"]
            output = (
                []
                if mode == "no_tool"
                else [
                    {
                        "type": "web_search_call",
                        "id": "ws_1",
                        "status": "completed",
                        "action": {
                            "type": "search",
                            "query": "bandi",
                            "sources": [
                                {"type": "url", "url": "https://authority.example/measure"}
                            ],
                        },
                    }
                ]
            )
        return httpx2.Response(
            200,
            json={
                "id": "resp_1",
                "object": "response",
                "created_at": 1,
                "status": "completed",
                "error": None,
                "model": "configured-model",
                "output": output,
            },
            headers={"x-request-id": "req_test"},
        )

    def client(**kwargs):
        assert kwargs["max_retries"] == 0
        return AsyncOpenAI(
            **kwargs, http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(transport))
        )

    monkeypatch.setattr("app.adapters.openai_research.AsyncOpenAI", client)
    provider = OpenAIResearchProvider("synthetic-key", "configured-model")
    from test_conversation_research import source

    call = (
        provider.profile((LLMMessage("user", "test", "m1"),))
        if mode in {"profile", "invalid_json"}
        else provider.compare(Profile(facts=[]), [source()]) if mode == "comparison"
        else provider.discover(Profile(facts=[]), ResearchLimits())
    )
    if mode in {"no_tool", "rate_limit", "invalid_json"}:
        with pytest.raises(ProviderFailure) as caught:
            asyncio.run(call)
        assert "private" not in str(caught.value)
    else:
        result, meta = asyncio.run(call)
        assert meta["request_id"] == "req_test"
        assert meta["input_bytes"] == byte_sizes[0]
        if mode == "discovery":
            assert result[0].url == "https://authority.example/measure"
            assert not hasattr(result[0], "passages")
        elif mode == "comparison":
            assert result.opportunities[0].claims[0].evidence[0].quote == source().passages[0].text
        else:
            assert result.facts == []
    assert len(calls) == 1


def test_comparison_payload_limit_precedes_sdk_and_does_not_truncate(monkeypatch):
    from test_conversation_research import source

    from app.services.opportunity_research import Passage

    def forbidden(**kwargs):
        raise AssertionError("Over-limit request must not construct SDK client")
    monkeypatch.setattr("app.adapters.openai_research.AsyncOpenAI", forbidden)
    provider = OpenAIResearchProvider("synthetic-key", "configured-model")
    s = source().model_copy(update={"passages": [
        Passage(anchor=str(i), text=("\U0001f600" * 1500 + ". ") * 7) for i in range(4)]})
    before = s.model_dump_json()
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(provider.compare(Profile(facts=[]), [s]))
    assert caught.value.code == "context_limit"
    assert caught.value.audit["http_requests"] == 0
    assert caught.value.audit["input_bytes"] > 100000
    assert s.model_dump_json() == before
