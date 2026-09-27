"""OpenAI Responses adapter. No SDK retries, provider memory, tools or content logs."""

import asyncio
import re

from openai import APIError, APIStatusError, APITimeoutError, AsyncOpenAI, RateLimitError

from app.services.conversation_grounded_answer import GroundedAnswer
from app.services.llm_provider import (
    GenerationSettings,
    LLMMessage,
    LLMResult,
    ProviderFailure,
    conversation_input,
    conversation_instructions,
)


def safe_identifier(value: object) -> str | None:
    return value if isinstance(value, str) and re.fullmatch(r"[\w./:-]{1,200}", value) else None


class OpenAILLMProvider:
    def __init__(self, api_key: str, settings: GenerationSettings):
        self.settings = settings
        self._api_key = api_key

    async def generate(self, messages: tuple[LLMMessage, ...]) -> LLMResult:
        grounded = any(m.saved_research is not None for m in messages)
        output_format = {
            "text": {"format": {
                "type": "json_schema", "name": "GroundedAnswer", "strict": True,
                "schema": GroundedAnswer.model_json_schema(),
            }}
        } if grounded else {}
        try:
            async with AsyncOpenAI(
                api_key=self._api_key,
                base_url="https://api.openai.com/v1",
                timeout=self.settings.timeout_seconds,
                max_retries=0,
            ) as client:
                async with asyncio.timeout(self.settings.timeout_seconds):
                    response = await client.responses.create(
                        model=self.settings.model,
                        instructions=conversation_instructions(messages),
                        input=conversation_input(messages),
                        max_output_tokens=self.settings.max_output_tokens,
                        store=False,
                        stream=False,
                        truncation="disabled",
                        tools=[],
                        **output_format,
                    )
            request_id = safe_identifier(response._request_id)
            if response.status != "completed" or response.error is not None:
                raise ProviderFailure("incomplete_output", request_id)
            for item in response.output:
                if item.type == "reasoning":
                    continue
                if item.type != "message" or item.status != "completed":
                    raise ProviderFailure("invalid_output", request_id)
                if any(part.type != "output_text" for part in item.content):
                    raise ProviderFailure("invalid_output", request_id)
            content = response.output_text
            if not content.strip() or len(content) > 8000 or "\x00" in content:
                raise ProviderFailure("invalid_output", request_id)
            usage = response.usage
            return LLMResult(
                content,
                safe_identifier(response.model) or self.settings.model,
                request_id,
                usage.input_tokens if usage else None,
                usage.output_tokens if usage else None,
                provider_audit={"structured_mode": "json_schema"} if grounded else None,
            )
        except (TimeoutError, APITimeoutError):
            raise ProviderFailure("timeout") from None
        except RateLimitError as error:
            raise ProviderFailure("rate_limited", safe_identifier(error.request_id)) from None
        except APIStatusError as error:
            raise ProviderFailure("provider_error", safe_identifier(error.request_id)) from None
        except APIError:
            raise ProviderFailure("provider_error") from None
