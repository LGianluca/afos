"""Fixtures from the saved synthetic input, never reconstructed live model output."""
import asyncio
import json
from hashlib import sha256
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError
from test_conversation_openrouter import completion, reply, wire  # noqa: F401

from app.adapters.openrouter import PAID_MODEL, OpenRouterClient
from app.adapters.openrouter_research import OpenRouterResearchProvider, OpenRouterWebDiscovery
from app.services.llm_provider import LLMMessage, ProviderFailure
from app.services.opportunity_research import Profile, ResearchLimits, ResearchRunner

FIXTURE = json.loads((Path(__file__).parents[3] / (
    "evaluation/opportunity-research/v0/synthetic-smoke-profile.json"
)).read_text(encoding="utf-8"))
MESSAGE = LLMMessage("user", FIXTURE["content"], FIXTURE["message_id"])
VALUES = {
    "territory": "Torino, Piemonte, Italia",
    "activity": "Impresa manifatturiera ipotetica che produce componenti meccanici",
    "size": "piccola impresa, con 12 addetti",
    "investment": "acquisto e implementazione di un sistema ERP e formazione del personale "
                  "al suo utilizzo",
    "amount": "40.000 EUR",
    "timing": "gennaio 2027",
}


def facts():
    return [{"field": field, "value": value, "quote": value,
             "nature": "USER_DECLARED", "message_id": MESSAGE.message_id}
            for field, value in VALUES.items()]


def run_profile(rows, messages=(MESSAGE,)):
    provider, reader = AsyncMock(), AsyncMock()
    provider.model = PAID_MODEL
    provider.profile.return_value = (Profile(facts=rows), {"request_id": "offline-fixture"})
    # Stop at the discovery boundary: no HTTP, no fabricated real search results.
    provider.discover.return_value = ([], {})
    runner = ResearchRunner(provider, reader, ResearchLimits())
    return runner, provider


def test_literal_synthetic_profile_passes_actual_runner():
    assert sha256(MESSAGE.content.encode()).hexdigest() == FIXTURE["content_sha256"]
    runner, provider = run_profile(facts())
    result = asyncio.run(runner.generate((MESSAGE,)))
    assert result.research_report["profile"]["facts"] == facts()
    assert result.research_report["missing_information"] == []
    provider.discover.assert_awaited_once()


@pytest.mark.parametrize("case,diagnostic", [
    ("valid", None),
    ("usage_missing", None),
    ("finish_length", "finish_reason_not_stop"),
    ("citations_missing", "discovery_no_https_citations"),
])
def test_isolated_discovery_from_synthetic_profile(wire, case, diagnostic):  # noqa: F811
    """Isolated probe fixture; previous phases substituted, never an end-to-end smoke."""
    from app.adapters.openrouter import OpenRouterCallBudget

    calls, replies = wire
    data = completion("Synthetic discovery only", searches=1, annotations=[{
        "type": "url_citation",
        "url_citation": {"url": "https://example.org/synthetic", "content": "untrusted"},
    }])
    data["model"] = PAID_MODEL
    if case in {"usage_missing", "finish_length"}:
        # Two possible shapes compatible with the limited historical audit.
        # Neither shape is claimed to be the lost live payload.
        data["usage"].pop("server_tool_use")
    if case == "finish_length":
        data["choices"][0]["finish_reason"] = "length"
    if case == "citations_missing":
        data["choices"][0]["message"]["annotations"] = []
    replies.append(reply(data))
    budget = OpenRouterCallBudget(1, 1)
    client = OpenRouterClient("synthetic-openrouter-key", PAID_MODEL, 100,
                              endpoint="streamlake/fp8", budget=budget)
    discovery = OpenRouterWebDiscovery(client, True)
    call = discovery.discover(Profile(facts=facts()), ResearchLimits(tool_calls=1, results=3))
    if diagnostic:
        with pytest.raises(ProviderFailure) as caught:
            asyncio.run(call)
        assert caught.value.code == "incomplete_output"
        meta = caught.value.audit
        assert meta["validation_error_code"] == diagnostic
    else:
        hits, meta = asyncio.run(call)
        assert len(hits) == 1 and not hasattr(hits[0], "passages")
    assert meta["http_status"] == 200 and meta["response_complete"] is True
    assert meta["phase"] == "discovery" and len(calls) == 1
    assert meta["requested_tool_choice"] == "auto"
    from app.services.conversation_orchestrator import _validated_provider_audit
    assert _validated_provider_audit({"calls": [meta]}) == {"calls": [meta]}
    assert (budget.requests, budget.searches) == (0, 0)
    assert calls[0]["tool_choice"] == "auto"
    assert calls[0]["model"] == PAID_MODEL and calls[0]["max_tokens"] == 4000
    assert calls[0]["provider"]["only"] == ["streamlake/fp8"]
    assert calls[0]["provider"]["allow_fallbacks"] is False
    assert calls[0]["max_tool_calls"] == 1
    assert calls[0]["tools"][0]["parameters"]["engine"] == "exa"
    assert "Torino" in calls[0]["messages"][1]["content"]


@pytest.mark.parametrize("case,expected", [
    ("documented_optional_count", None), ("known_count", None),
    ("empty_tool_usage", None), ("optional_usage", None), ("at_output_limit", None),
    ("only_text_url_and_cost", "search_not_attested"),
    ("malformed_counter", "search_usage_invalid"),
    ("malformed_container", "search_usage_invalid"),
    ("zero_counter_with_citation", "search_not_executed"),
    ("counter_exceeds_cap", "search_usage_exceeds_limit"),
    ("malformed_citation", "search_not_attested"),
    ("unfinished_1537_tokens", "finish_reason_not_stop"),
    ("missing_finish", "finish_reason_not_stop"),
])
def test_openrouter_documented_optional_count_contract(wire, case, expected):  # noqa: F811
    from app.adapters.openrouter import OpenRouterCallBudget

    fixture = json.loads((Path(__file__).parents[3] / (
        "evaluation/opportunity-research/v0/openrouter-discovery-contract.json"
    )).read_text())
    assert fixture["provenance"]["kind"] == "synthetic_instance_of_documented_protocol"
    data = fixture["response"]
    message = data["choices"][0]["message"]
    if case == "known_count":
        data["usage"]["server_tool_use"] = {"web_search_requests": 1}
    elif case == "empty_tool_usage":
        data["usage"]["server_tool_use"] = {}
    elif case == "optional_usage":
        data.pop("usage")
    elif case == "only_text_url_and_cost":
        message.pop("annotations")
        message["content"] = "I searched: https://example.org/synthetic-source"
        data["usage"]["cost"] = "0.007"
    elif case == "malformed_counter":
        data["usage"]["server_tool_use"] = {"web_search_requests": "1"}
    elif case == "malformed_container":
        data["usage"]["server_tool_use"] = []
    elif case == "zero_counter_with_citation":
        data["usage"]["server_tool_use"] = {"web_search_requests": 0}
    elif case == "counter_exceeds_cap":
        data["usage"]["server_tool_use"] = {"web_search_requests": 2}
    elif case == "malformed_citation":
        message["annotations"][0]["url_citation"] = {"url": "https://"}
    elif case == "unfinished_1537_tokens":
        data["choices"][0]["finish_reason"] = "length"
        data["usage"]["completion_tokens"] = 1537
        data["usage"]["total_tokens"] = 1637
    elif case == "missing_finish":
        data["choices"][0].pop("finish_reason")
    elif case == "at_output_limit":
        data["usage"]["completion_tokens"] = 4000
        data["usage"]["total_tokens"] = 4100
    calls, replies = wire
    replies.append(reply(data))
    budget = OpenRouterCallBudget(1, 1)
    transport = OpenRouterClient("synthetic-openrouter-key", PAID_MODEL, 100,
                                 endpoint="streamlake/fp8", budget=budget)
    call = OpenRouterWebDiscovery(transport, True).discover(
        Profile(facts=facts()), ResearchLimits(tool_calls=1, results=3),
    )
    if expected:
        with pytest.raises(ProviderFailure) as caught:
            asyncio.run(call)
        assert caught.value.audit["validation_error_code"] == expected
    else:
        hits, meta = asyncio.run(call)
        assert len(hits) == 1 and not hasattr(hits[0], "passages")
        assert meta["search_attested"] is True
        assert meta["search_count_known"] is (case == "known_count")
        assert meta["web_search_requests"] == (1 if case == "known_count" else None)
        assert meta["search_evidence"] == (
            "usage_count" if case == "known_count" else "url_citation"
        )
        assert meta["search_limit_requested"] == 1
    assert len(calls) == 1 and (budget.requests, budget.searches) == (0, 0)
    assert calls[0]["tools"][0]["parameters"]["max_uses"] == 1
    assert calls[0]["max_tool_calls"] == 1
    assert "stop_server_tools_when" not in calls[0]


@pytest.mark.parametrize("field,normalized", [
    ("amount", "40000 EUR"), ("amount", "40.000 €"),
    ("timing", "2027-01"), ("timing", "1 gennaio 2027"),
    ("size", "PMI"), ("size", "small enterprise"),
    ("territory", "Turin, Piedmont, Italy"), ("territory", "Torino (Piemonte)"),
])
def test_normalized_declared_values_remain_rejected(field, normalized):
    rows = facts()
    next(row for row in rows if row["field"] == field)["value"] = normalized
    runner, provider = run_profile(rows)
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(runner.generate((MESSAGE,)))
    assert caught.value.audit["calls"][0]["validation_error_code"] == "declared_value_not_literal"
    provider.discover.assert_not_awaited()


@pytest.mark.parametrize("mutation,reason", [
    ({"message_id": "0"}, "unknown_user_message"),
    ({"message_id": "assistant-only"}, "unknown_user_message"),
    ({"quote": "Torino … Italia"}, "quote_not_literal"),
    ({"quote": "Torino,  Piemonte, Italia"}, "quote_not_literal"),
    ({"quote": "torino, Piemonte, Italia"}, "quote_not_literal"),
    ({"value": "Milano"}, "declared_value_not_literal"),
])
def test_invented_quotes_references_and_unsupported_values_are_rejected(mutation, reason):
    rows = facts()
    rows[0].update(mutation)
    runner, provider = run_profile(rows)
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(runner.generate((MESSAGE, LLMMessage("assistant", MESSAGE.content,
                                                     "assistant-only"))))
    assert caught.value.audit["calls"][0]["validation_error_code"] == reason
    provider.discover.assert_not_awaited()


def test_inference_does_not_confirm_required_user_field():
    rows = facts()
    rows[0].update(nature="INFERRED", value="area torinese")
    runner, provider = run_profile(rows)
    result = asyncio.run(runner.generate((MESSAGE,)))
    assert result.research_report["status"] == "NEEDS_INFORMATION"
    provider.discover.assert_not_awaited()


def test_schema_has_no_original_or_normalized_value_slots():
    for key in ("normalized_value", "original_value"):
        rows = facts()
        rows[0][key] = "not part of v0"
        with pytest.raises(ValidationError):
            Profile(facts=rows)


def test_json_escaping_preserves_literal_unicode_and_original_apostrophe():
    rows = facts()
    rows[0]["quote"] = "Sede dell’investimento: Torino, Piemonte, Italia."
    encoded = json.dumps({"facts": rows}, ensure_ascii=True)
    assert "\\u2019" in encoded
    runner, _ = run_profile(Profile.model_validate_json(encoded).model_dump()["facts"])
    asyncio.run(runner.generate((MESSAGE,)))
    rows[0]["quote"] = rows[0]["quote"].replace("’", "'")
    runner, _ = run_profile(rows)
    with pytest.raises(ProviderFailure):
        asyncio.run(runner.generate((MESSAGE,)))


def test_actual_openrouter_wire_profile_contract(wire):  # noqa: F811
    calls, replies = wire
    replies.append(reply(completion(json.dumps({"facts": facts()}))))
    client = OpenRouterClient("synthetic-openrouter-key", PAID_MODEL)
    provider = OpenRouterResearchProvider(
        client, OpenRouterWebDiscovery(client, True), "json_schema",
    )
    parsed, _ = asyncio.run(provider.profile((MESSAGE, LLMMessage("assistant", "ignore", "a1"))))
    assert parsed == Profile(facts=facts())
    payload = calls[0]
    assert json.loads(payload["messages"][1]["content"]) == [
        {"message_id": MESSAGE.message_id, "text": MESSAGE.content},
    ]
    assert payload["response_format"]["json_schema"]["schema"] == Profile.model_json_schema()
    assert payload["response_format"]["json_schema"]["strict"] is True
    instructions = payload["messages"][0]["content"]
    assert "Copia message_id esattamente" in instructions
    assert "estratto contiguo" in instructions
    assert "non prevede un campo normalizzato separato" in instructions
    assert payload["stream"] is False and payload["max_tokens"] == 4000


def test_valid_profile_then_discovery_404_preserves_audit_and_consumed_budget(wire):  # noqa: F811
    from app.adapters.openrouter import OpenRouterCallBudget

    calls, replies = wire
    # Handmade valid profile, not the lost live profile. The only known error
    # body field is code=404; do not invent a provider message or request ID.
    replies.append(reply(completion(json.dumps({"facts": facts()}))))
    import httpx2
    replies.append(httpx2.Response(404, json={"error": {"code": 404}}))
    budget = OpenRouterCallBudget(3, 1)
    client = OpenRouterClient(
        "synthetic-openrouter-key", PAID_MODEL, timeout=100,
        endpoint="streamlake/fp8", budget=budget,
    )
    provider = OpenRouterResearchProvider(
        client, OpenRouterWebDiscovery(client, True), "json_schema",
    )
    reader = AsyncMock()
    runner = ResearchRunner(provider, reader, ResearchLimits(
        timeout_seconds=330, tool_calls=1, results=3, sources=3,
    ))
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(runner.generate((MESSAGE,)))
    assert caught.value.code == "unavailable"
    audit = caught.value.audit["calls"]
    assert [a["phase"] for a in audit] == ["profile", "discovery"]
    assert audit[0]["structured_mode"] == "json_schema"
    assert audit[1]["http_status"] == audit[1]["provider_error_code"] == 404
    assert audit[1]["request_id"] is None
    assert audit[1]["web_search_requests"] is None  # Reservation is not measured Exa usage.
    assert (budget.requests, budget.searches) == (1, 0)
    assert len(calls) == 2 and not replies
    assert calls[1]["provider"]["only"] == ["streamlake/fp8"]
    assert calls[1]["provider"]["allow_fallbacks"] is False
    assert calls[1]["max_tool_calls"] == 1
    reader.read.assert_not_awaited()
