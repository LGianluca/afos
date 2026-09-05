"""SDK contract tests replace the client; no credentials or network required."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from app.adapters.openai_llm import OpenAILLMProvider
from app.api.lib.llm_config import llm_settings_from_env
from app.services.llm_provider import (
    INSTRUCTIONS,
    GenerationSettings,
    LLMMessage,
    ProviderFailure,
    bounded_context,
)


@pytest.mark.parametrize(
    "environ",
    [
        {},
        {"AFOS_LLM_PROVIDER": "disabled"},
        {"AFOS_LLM_PROVIDER": "fake"},
        {"AFOS_LLM_PROVIDER": "openai", "OPENAI_API_KEY": "test"},
        {"AFOS_LLM_PROVIDER": "openai", "AFOS_LLM_MODEL": "test"},
        {
            "AFOS_LLM_PROVIDER": "openai",
            "AFOS_LLM_MODEL": "test",
            "OPENAI_API_KEY": "test",
            "AFOS_LLM_TIMEOUT_SECONDS": "46",
        },
    ],
)
def test_configuration_is_optional_fail_closed_and_has_no_model_default(environ):
    assert llm_settings_from_env(environ) is None


@pytest.mark.parametrize(
    "mode,code",
    [
        ("success", None),
        ("empty", "invalid_output"),
        ("refusal", "invalid_output"),
        ("incomplete", "incomplete_output"),
        ("tool", "invalid_output"),
        ("oversized", "invalid_output"),
        ("timeout", "timeout"),
    ],
)
def test_responses_parameters_and_output_validation(monkeypatch, mode, code):
    seen = {}

    class Client:
        def __init__(self, **kwargs):
            seen.update(kwargs)
            self.responses = self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            seen["closed"] = True

        async def create(self, **kwargs):
            seen["request"] = kwargs
            if mode == "timeout":
                raise TimeoutError("private detail")
            return NS(
                _request_id="req_test",
                status="incomplete" if mode == "incomplete" else "completed",
                error=None,
                model="test-resolved",
                usage=NS(input_tokens=3, output_tokens=2),
                output_text="" if mode == "empty" else "x" * 8001 if mode == "oversized" else "ok",
                output=[NS(type="function_call")]
                if mode == "tool"
                else [
                    NS(
                        type="message",
                        status="completed",
                        content=[NS(type="refusal" if mode == "refusal" else "output_text")],
                    )
                ],
            )

    monkeypatch.setattr("app.adapters.openai_llm.AsyncOpenAI", Client)
    provider = OpenAILLMProvider("synthetic-key", GenerationSettings("configured-model"))
    call = provider.generate((LLMMessage("user", "synthetic content"),))
    if code:
        with pytest.raises(ProviderFailure) as caught:
            asyncio.run(call)
        assert caught.value.code == code
        assert "private" not in str(caught.value)
    else:
        result = asyncio.run(call)
        assert result.content == "ok" and result.request_id == "req_test"
    assert seen["max_retries"] == 0 and seen["timeout"] == 45
    assert seen["closed"]
    assert seen["request"] == {
        "model": "configured-model",
        "instructions": INSTRUCTIONS,
        "input": [{"role": "user", "content": "synthetic content"}],
        "max_output_tokens": 1500,
        "store": False,
        "stream": False,
        "truncation": "disabled",
        "tools": [],
    }


def test_whole_message_suffix_and_orphan_assistant():
    settings = GenerationSettings("test", context_messages=2)
    messages = (
        LLMMessage("user", "old"),
        LLMMessage("assistant", "reply"),
        LLMMessage("user", "new"),
    )
    assert bounded_context(messages, settings) == messages[-1:]
    with pytest.raises(ProviderFailure):
        bounded_context(
            (LLMMessage("user", "x" * 8001),), replace(settings, context_characters=8000)
        )
