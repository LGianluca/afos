"""OpenRouter Chat Completions transport. One HTTP request, no routing or SDK retries."""

import asyncio
import json
import logging
import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from email.utils import format_datetime, parsedate_to_datetime
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

import httpx2

from app.services.conversations import ConversationService
from app.services.llm_provider import (
    GenerationSettings,
    LLMMessage,
    LLMResult,
    ProviderCancelled,
    ProviderFailure,
)
from app.services.projects import ProjectValidationError

logger = logging.getLogger(__name__)
INITIAL_MODEL = "deepseek/deepseek-v4-flash:free"
PAID_MODEL = "deepseek/deepseek-v4-flash"
PAID_ENDPOINT = "deepinfra/fp8"
MAX_INPUT_BYTES = 100_000
ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
MAX_RESPONSE_BYTES = 1_000_000
MAX_ERROR_BYTES = 16_384


def diagnostic_identifier(value: object, secret: str, *, provider: bool = False) -> str | None:
    """Reject unbounded/free text, control characters and credential-shaped identifiers."""
    pattern = r"[A-Za-z0-9][A-Za-z0-9 ./_-]{0,79}" if provider else r"[A-Za-z0-9_.:/-]{1,200}"
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        return None
    if (secret and secret in value) or re.search(r"(?i)bearer|sk-", value):
        return None
    return value


def retry_after(value: str | None) -> str | None:
    """Keep only bounded delta-seconds or a canonical HTTP date, never raw headers."""
    if value is None or len(value) > 64:
        return None
    if re.fullmatch(r"[0-9]{1,10}", value):
        return str(int(value)) if int(value) <= 2_147_483_647 else None
    if not re.fullmatch(r"[A-Za-z]{3}, [0-9]{2} [A-Za-z]{3} [0-9]{4} [0-9:]{8} GMT", value):
        return None
    try:
        return format_datetime(parsedate_to_datetime(value), usegmt=True)
    except (ValueError, TypeError, OverflowError):
        return None


def error_metadata(parsed: object, secret: str) -> dict:
    """Positive field/type allowlist. Messages, raw upstream errors and headers are ignored."""
    if not isinstance(parsed, dict) or not isinstance(parsed.get("error"), dict):
        return {}
    error = parsed["error"]
    metadata = error.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    result = {}
    # Numeric protocol codes only: arbitrary provider strings may contain private content.
    for target, value in (("provider_error_code", error.get("code")),
                          ("upstream_error_code", metadata.get("provider_code"))):
        if type(value) is int and 100 <= value <= 599:
            result[target] = value
    provider = diagnostic_identifier(metadata.get("provider_name"), secret, provider=True)
    request_id = diagnostic_identifier(
        error.get("request_id") or metadata.get("request_id") or parsed.get("id"), secret,
    )
    if provider:
        result["upstream_provider"] = provider
    if request_id:
        result["request_id"] = request_id
    return result


async def read_error_metadata(response: httpx2.Response, secret: str) -> dict:
    """Best effort, bounded by bytes and time; diagnostic failure cannot replace HTTP status."""
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        return {}
    try:
        async with asyncio.timeout(0.5):
            data = bytearray()
            async for chunk in response.aiter_bytes():
                if len(data) + len(chunk) > MAX_ERROR_BYTES:
                    return {}
                data.extend(chunk)
            return error_metadata(json.loads(data), secret)
    except (TimeoutError, httpx2.HTTPError, ValueError, RecursionError):
        return {}


def http_failure_code(status: int) -> str:
    return {
        400: "unavailable", 401: "unavailable", 402: "unavailable", 403: "unavailable",
        404: "unavailable", 422: "unavailable", 408: "timeout", 429: "rate_limited",
        502: "provider_error", 503: "unavailable", 504: "timeout",
    }.get(status, "provider_error")


def validate_model(model: str) -> str:
    # Preserve free configuration; only this explicitly authorized paid model is admitted.
    if model == PAID_MODEL:
        return model
    if not re.fullmatch(r"[a-z0-9_-]+/[a-z0-9._-]+:free", model) or len(model) > 200:
        raise ValueError("invalid free model")
    return model


def validate_endpoint(endpoint: str) -> str:
    # A single catalog routing tag, never a URL or a list of fallback providers.
    if len(endpoint) > 100 or not re.fullmatch(
        r"[a-z0-9][a-z0-9_-]*(/[a-z0-9][a-z0-9_-]*)?", endpoint
    ):
        raise ValueError("invalid OpenRouter endpoint")
    return endpoint


def count(value: object) -> int | None:
    return value if type(value) is int and 0 <= value <= 2_147_483_647 else None


def has_search_citation(message: dict) -> bool:
    """OpenRouter's structured search results, never URLs extracted from model text."""
    annotations = message.get("annotations")
    if not isinstance(annotations, list):
        return False
    for annotation in annotations:
        if not isinstance(annotation, dict) or annotation.get("type") != "url_citation":
            continue
        citation = annotation.get("url_citation")
        if not isinstance(citation, dict):
            continue
        url = citation.get("url")
        if not isinstance(url, str) or any(ord(c) <= 32 for c in url):
            continue
        try:
            parsed = urlsplit(url)
            if parsed.scheme == "https" and parsed.hostname and not parsed.username:
                return True
        except ValueError:
            continue
    return False


def response_diagnostics(parsed: dict) -> dict:
    """Fixed keys, enums and counts only; never content, arbitrary keys or tool arguments."""
    def shape(parent, key):
        if key not in parent:
            return "missing"
        value = parent[key]
        if value is None:
            return "null"
        return {dict: "object", list: "array", str: "string", int: "integer",
                bool: "boolean"}.get(type(value), "other")

    def reason(parent, key):
        if key not in parent:
            return "missing"
        value = parent[key]
        if value is None:
            return "null"
        allowed = {"stop", "length", "tool_calls", "function_call", "content_filter",
                   "error", "cancelled", "end_turn", "max_tokens", "tool_use"}
        return value if isinstance(value, str) and value in allowed else "other"

    usage = parsed.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    tools = usage.get("server_tool_use")
    tools = tools if isinstance(tools, dict) else {}
    choices = parsed.get("choices")
    choice = choices[0] if isinstance(choices, list) and len(choices) == 1 else {}
    choice = choice if isinstance(choice, dict) else {}
    message = choice.get("message")
    message = message if isinstance(message, dict) else {}
    annotations = message.get("annotations")
    calls = message.get("tool_calls")
    call_shapes = []
    for call in calls[:4] if isinstance(calls, list) else []:
        call = call if isinstance(call, dict) else {}
        function = call.get("function")
        function = function if isinstance(function, dict) else {}
        name = function.get("name")
        call_shapes.append({
            "type": "function" if call.get("type") == "function" else "other",
            "name": name if name == "openrouter:web_search" else "other",
            "id_shape": shape(call, "id"),
            "function_shape": shape(call, "function"),
            "args_shape": shape(function, "arguments"),
        })
    return {
        "usage_shape": shape(parsed, "usage"),
        "server_tool_use_shape": shape(usage, "server_tool_use"),
        "web_search_requests_shape": shape(tools, "web_search_requests"),
        "finish_reason": reason(choice, "finish_reason"),
        "native_finish_reason": reason(choice, "native_finish_reason"),
        "content_shape": shape(message, "content"),
        "content_chars": count(len(message["content"]))
        if isinstance(message.get("content"), str) else None,
        "annotations_shape": shape(message, "annotations"),
        "annotation_count": count(len(annotations)) if isinstance(annotations, list) else None,
        "tool_calls_shape": shape(message, "tool_calls"),
        "tool_call_count": count(len(calls)) if isinstance(calls, list) else None,
        "tool_call_shapes": call_shapes,
        "function_call_shape": shape(message, "function_call"),
    }


def cost(value: object) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
        return str(number) if number.is_finite() and 0 <= number <= Decimal("1000000") else None
    except (InvalidOperation, ValueError):
        return None


class OpenRouterCallBudget:
    """Optional single-process smoke ceiling, shared by chat and research clients."""

    def __init__(self, requests: int, searches: int):
        if not 1 <= requests <= 5 or not 0 <= searches <= 1:
            raise ValueError("invalid smoke budget")
        self.requests, self.searches = requests, searches
        self._lock = Lock()

    def consume(self, searches: int) -> None:
        with self._lock:
            if self.requests < 1 or searches > self.searches:
                raise ProviderFailure("budget_exhausted")
            # Reserve before HTTP, including failures/timeouts; never refund or retry.
            self.requests -= 1
            self.searches -= searches

    def blocked(self, intent: str) -> bool:
        with self._lock:
            return self.requests < (2 if intent == "opportunity_research" else 1) or (
                intent == "opportunity_research" and self.searches < 1
            )


def smoke_budget_from_env(environ):
    value = environ.get("AFOS_OPENROUTER_SMOKE_BUDGET", "")
    if not value:
        return None
    if value != "5-posts-1-search":
        raise ValueError("invalid smoke budget")
    return OpenRouterCallBudget(5, 1)


class OpenRouterClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        timeout: int = 45,
        *,
        budget: OpenRouterCallBudget | None = None,
        endpoint: str = PAID_ENDPOINT,
    ):
        self._key = api_key
        self.model = validate_model(model)
        self.endpoint = validate_endpoint(endpoint)
        if type(timeout) is not int or not 1 <= timeout <= 100:
            raise ValueError("invalid timeout")
        self.timeout = timeout
        self.budget = budget

    async def complete(
        self,
        messages: list[dict],
        *,
        max_tokens: int,
        phase: str,
        response_format: dict | None = None,
        searches: int = 0,
        results: int = 3,
    ):
        if self.model == PAID_MODEL:
            max_tokens = min(max_tokens, 4000)
        started = monotonic()
        meta = {
            "provider": "openrouter",
            "requested_model": self.model,
            "requested_endpoint": self.endpoint if self.model == PAID_MODEL else None,
            "response_bytes": 0,
            "response_complete": False,
            "model": None,
            "upstream_provider": None,
            "request_id": None,
            "at": datetime.now(UTC).isoformat(),
            "phase": phase,
            "duration_ms": None,
            "input_tokens": None,
            "output_tokens": None,
            "reasoning_tokens": None,
            "cost_usd": None,
            "web_search_requests": None,
            "max_output_tokens": max_tokens,
            "transport_status": "FAILED",
            "http_requests": 0,
        }
        body = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "max_tokens": max_tokens,
            "provider": {
                "allow_fallbacks": False,
                "require_parameters": True,
                "max_price": {"prompt": 0, "completion": 0, "request": 0},
            },
            "plugins": [
                {"id": "web", "enabled": False},
                {"id": "response-healing", "enabled": False},
                {"id": "file-parser", "enabled": False},
            ],
        }
        if self.model == PAID_MODEL:
            body["provider"].update(
                only=[self.endpoint],
                # Integer USD/M ceilings, distinct from the observed endpoint tariff.
                max_price={"prompt": 1, "completion": 1, "request": 0},
            )
            body["reasoning"] = {"enabled": False, "exclude": True}
        if response_format is not None:
            body["response_format"] = response_format
        if searches:
            if not 1 <= searches <= 3 or not 1 <= results <= 25:
                raise ProviderFailure("unavailable")
            body.update(
                tools=[
                    {
                        "type": "openrouter:web_search",
                        "parameters": {
                            "engine": "exa",
                            "mode": "auto",
                            "max_uses": searches,
                            "max_results": results,
                            "max_total_results": results,
                            "max_characters": 1600,
                        },
                    }
                ],
                # Some endpoints support auto but reject required (e.g. StreamLake).
                # Success still requires measured search usage and valid annotations.
                tool_choice="auto",
                max_tool_calls=searches,
            )
            meta["requested_tool_choice"] = body["tool_choice"]
        # Bound the complete serialized payload, including trusted schema/tools.
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        input_bytes = len(payload)
        meta["input_bytes"] = input_bytes
        if input_bytes > MAX_INPUT_BYTES:
            meta.update(http_requests=0, error_code="context_limit",
                        validation_error_code="serialized_payload_exceeds_limit",
                        input_limit_bytes=MAX_INPUT_BYTES,
                        duration_ms=max(0, int((monotonic() - started) * 1000)))
            logger.info("openrouter_call %s", json.dumps(meta))
            raise ProviderFailure("context_limit", audit=meta)
        reservation = None
        # No tools/tool_choice for ordinary inference: do not require native tool support.
        try:
            if self.budget is not None:
                reservation = self.budget.consume(searches)
            async with asyncio.timeout(self.timeout):
                async with httpx2.AsyncClient(
                    timeout=self.timeout,
                    follow_redirects=False,
                    trust_env=False,
                ) as client:
                    meta["http_requests"] = 1
                    async with client.stream(
                        "POST",
                        ENDPOINT,
                        content=payload,
                        headers={
                            "Authorization": f"Bearer {self._key}",
                            "Accept": "application/json",
                            "Content-Type": "application/json",
                            "Accept-Encoding": "identity",
                        },
                    ) as response:
                        meta["request_id"] = diagnostic_identifier(
                            response.headers.get("x-request-id"), self._key,
                        )
                        meta["http_status"] = response.status_code
                        hint = retry_after(response.headers.get("retry-after"))
                        if hint is not None:
                            meta["retry_after"] = hint
                        if response.status_code != 200:
                            diagnostic = await read_error_metadata(response, self._key)
                            if meta["request_id"]:
                                diagnostic.pop("request_id", None)
                            meta.update(diagnostic)
                            raise ProviderFailure(http_failure_code(response.status_code))
                        data = bytearray()
                        async for chunk in response.aiter_bytes():
                            data.extend(chunk)
                            meta["response_bytes"] = len(data)
                            if len(data) > MAX_RESPONSE_BYTES:
                                raise ProviderFailure("invalid_output")
                        meta["response_complete"] = True
            parsed = json.loads(data, parse_float=Decimal)
            if not isinstance(parsed, dict):
                raise ProviderFailure("invalid_output")
            meta.update(response_diagnostics(parsed))
            usage = parsed.get("usage")
            usage = usage if isinstance(usage, dict) else {}
            details = usage.get("completion_tokens_details") or {}
            tools = usage.get("server_tool_use") or {}
            meta.update(
                model=diagnostic_identifier(parsed.get("model"), self._key),
                upstream_provider=diagnostic_identifier(
                    parsed.get("provider"), self._key, provider=True,
                ),
                request_id=meta["request_id"] or diagnostic_identifier(parsed.get("id"), self._key),
                input_tokens=count(usage.get("prompt_tokens", usage.get("input_tokens"))),
                output_tokens=count(usage.get("completion_tokens", usage.get("output_tokens"))),
                cost_usd=cost(usage.get("cost")),
                reasoning_tokens=count(details.get("reasoning_tokens"))
                if isinstance(details, dict)
                else None,
                web_search_requests=count(tools.get("web_search_requests"))
                if isinstance(tools, dict)
                else None,
            )
            if parsed.get("error"):
                diagnostic = error_metadata(parsed, self._key)
                if meta["request_id"]:
                    diagnostic.pop("request_id", None)
                meta.update(diagnostic)
                code = parsed["error"].get("code") if isinstance(parsed["error"], dict) else None
                raise ProviderFailure("rate_limited" if code == 429 else "provider_error")
            # Routers can report the canonical model without the pricing variant.
            if meta["model"] not in {self.model, self.model.removesuffix(":free")}:
                raise ProviderFailure("invalid_output")
            choices = parsed.get("choices")
            if not isinstance(choices, list) or len(choices) != 1:
                raise ProviderFailure("invalid_output")
            choice = choices[0]
            if choice.get("finish_reason") != "stop":
                meta["validation_error_code"] = "finish_reason_not_stop"
                raise ProviderFailure("incomplete_output")
            message = choice.get("message")
            if (
                not isinstance(message, dict)
                or message.get("role") != "assistant"
                or message.get("refusal")
                or message.get("tool_calls")
                or message.get("function_call")
            ):
                raise ProviderFailure("invalid_output")
            content = message.get("content")
            # Discovery consumes structured leads, not a narrative. Still require stop,
            # no pending calls and the search evidence below; never accept tool_calls
            # merely because a response also contains citations.
            leads_only = phase == "discovery" and searches > 0 and has_search_citation(message)
            if leads_only and content is None:
                pass
            elif not isinstance(content, str) or "\x00" in content:
                raise ProviderFailure("invalid_output")
            elif not content.strip() and not leads_only:
                raise ProviderFailure("invalid_output")
            if isinstance(content, str):
                content.encode("utf-8")
            # Tool counts absent in ordinary inference are unknown, not assumed zero.
            if not searches and (meta["web_search_requests"] or 0) > 0:
                raise ProviderFailure("invalid_output")
            if searches:
                measured = meta["web_search_requests"]
                meta.update(search_attested=False, search_count_known=measured is not None,
                            search_limit_requested=searches)
                if measured is None:
                    # Both containers and the counter are optional in OpenRouter's schema.
                    # Explicit malformed values must not be treated as merely absent.
                    unknown = meta["usage_shape"] in {"missing", "null"} or (
                        meta["usage_shape"] == "object" and (
                            meta["server_tool_use_shape"] in {"missing", "null"} or (
                                meta["server_tool_use_shape"] == "object"
                                and meta["web_search_requests_shape"] in {"missing", "null"}
                            )
                        )
                    )
                    if not unknown or not has_search_citation(message):
                        meta["validation_error_code"] = (
                            "search_not_attested" if unknown else "search_usage_invalid"
                        )
                        raise ProviderFailure("incomplete_output")
                    meta["search_evidence"] = "url_citation"
                elif not 1 <= measured <= searches:
                    meta["validation_error_code"] = (
                        "search_not_executed" if measured == 0 else "search_usage_exceeds_limit"
                    )
                    raise ProviderFailure("incomplete_output")
                else:
                    meta["search_evidence"] = "usage_count"
                meta["search_attested"] = True
            if (
                self.model.endswith(":free")
                and not searches
                and meta["cost_usd"] is not None
                and Decimal(meta["cost_usd"]) > 0
            ):
                raise ProviderFailure("invalid_output")
            meta["transport_status"] = "SUCCEEDED"
            return message, meta
        except asyncio.CancelledError:
            meta["error_code"] = "cancelled"
            raise ProviderCancelled(meta) from None
        except (TimeoutError, httpx2.TimeoutException):
            # Even the outer deadline must not erase a non-200 status already received.
            status = meta.get("http_status", 200)
            meta["error_code"] = http_failure_code(status) if status != 200 else "timeout"
            raise ProviderFailure(meta["error_code"], meta["request_id"], audit=meta) from None
        except ProviderFailure as error:
            meta["error_code"] = error.code
            raise ProviderFailure(error.code, meta["request_id"], audit=meta) from None
        except (ValueError, TypeError, KeyError, AttributeError):
            meta["error_code"] = "invalid_output"
            raise ProviderFailure("invalid_output", meta["request_id"], audit=meta) from None
        except httpx2.HTTPError:
            meta["error_code"] = "provider_error"
            raise ProviderFailure("provider_error", meta["request_id"], audit=meta) from None
        finally:
            meta["duration_ms"] = max(0, int((monotonic() - started) * 1000))
            if reservation is not None and hasattr(self.budget, "observe"):
                self.budget.observe(reservation, meta)
            # Only bounded allowlisted metadata: never body, reasoning, headers or error text.
            logger.info("openrouter_call %s", json.dumps(meta))


class OpenRouterLLMProvider:
    def __init__(
        self,
        api_key: str,
        settings: GenerationSettings,
        *,
        budget: OpenRouterCallBudget | None = None,
        endpoint: str = PAID_ENDPOINT,
    ):
        self.settings = settings
        self.client = OpenRouterClient(
            api_key, settings.model, settings.timeout_seconds, budget=budget, endpoint=endpoint
        )

    async def generate(self, messages: tuple[LLMMessage, ...]) -> LLMResult:
        from app.services.llm_provider import conversation_input, conversation_instructions

        grounded = any(m.saved_research is not None for m in messages)
        message, meta = await self.client.complete(
            [{"role": "system", "content": conversation_instructions(messages)}]
            + conversation_input(messages),
            max_tokens=self.settings.max_output_tokens,
            phase="conversation",
            response_format={"type": "json_object"} if grounded else None,
        )
        if grounded:
            meta = meta | {"structured_mode": "json_object"}
        try:
            ConversationService._validate_content(message["content"])
        except ProjectValidationError:
            raise ProviderFailure("invalid_output", meta["request_id"], audit=meta) from None
        return LLMResult(
            message["content"],
            meta["model"],
            meta["request_id"],
            meta["input_tokens"],
            meta["output_tokens"],
            provider_audit=meta,
        )
