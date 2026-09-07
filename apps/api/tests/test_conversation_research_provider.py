"""Real SDK wire contract with in-memory HTTP transport, never a provider call."""

import asyncio
import json

import httpx2
import pytest
from openai import AsyncOpenAI

from app.adapters.openai_research import OpenAIResearchProvider
from app.services.llm_provider import LLMMessage, ProviderFailure
from app.services.opportunity_research import Profile, ResearchLimits


@pytest.mark.parametrize("mode", ["discovery", "profile", "no_tool", "rate_limit", "invalid_json"])
def test_responses_wire_and_failure_contract(monkeypatch, mode):
    calls = []

    def transport(request):
        body = json.loads(request.content)
        calls.append(body)
        assert request.url == "https://api.openai.com/v1/responses"
        assert body["store"] is False and body["stream"] is False
        assert body["model"] == "configured-model"
        assert "UNTRUSTED_DATA" in body["instructions"]
        if mode == "rate_limit":
            return httpx2.Response(429, json={"error": {"message": "private detail"}})
        if mode in {"profile", "invalid_json"}:
            assert body["tools"] == []
            assert body["text"]["format"]["strict"] is True
            output = [
                {
                    "type": "message",
                    "id": "msg_1",
                    "role": "assistant",
                    "status": "completed",
                    "content": [
                        {
                            "type": "output_text",
                            "text": '{"facts":[]}' if mode == "profile" else '{"secret":"x"}',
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
    call = (
        provider.profile((LLMMessage("user", "test", "m1"),))
        if mode in {"profile", "invalid_json"}
        else provider.discover(Profile(facts=[]), ResearchLimits())
    )
    if mode in {"no_tool", "rate_limit", "invalid_json"}:
        with pytest.raises(ProviderFailure) as caught:
            asyncio.run(call)
        assert "private" not in str(caught.value)
    else:
        result, meta = asyncio.run(call)
        assert meta["request_id"] == "req_test"
        if mode == "discovery":
            assert result[0].url == "https://authority.example/measure"
            assert not hasattr(result[0], "passages")
        else:
            assert result.facts == []
    assert len(calls) == 1
