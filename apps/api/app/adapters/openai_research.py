"""Replaceable Responses discovery and structured drafting; no client-selected tools."""

import json
from datetime import UTC, datetime
from urllib.parse import urlsplit

from openai import APIError, APITimeoutError, AsyncOpenAI, RateLimitError
from pydantic import ValidationError

from app.adapters.openai_llm import safe_identifier
from app.services.llm_provider import ProviderFailure
from app.services.opportunity_research import (
    Profile,
    ResearchLimits,
    SearchHit,
)
from app.services.research_drafting import GUARD, ResearchDrafting


class OpenAIResearchProvider(ResearchDrafting):
    def __init__(
        self, api_key: str, model: str, *, timeout: int = 45, official_domains: tuple[str, ...] = ()
    ):
        self._key, self.model, self.timeout = api_key, model, timeout
        self.official_domains = official_domains

    async def _call(self, instructions: str, payload: object, **options):
        body = dict(
            model=self.model, instructions=GUARD + instructions,
            input=json.dumps(payload, ensure_ascii=False), store=False, stream=False,
            truncation="disabled", max_output_tokens=6000, **options,
        )
        # Match the SDK HTTP JSON encoding; wire tests pin the complete body bytes,
        # including schema/instructions and nested JSON escapes, before any request.
        input_bytes = len(json.dumps(
            body, ensure_ascii=False, separators=(",", ":"), allow_nan=False,
        ).encode("utf-8"))
        if input_bytes > 100000:
            raise ProviderFailure("context_limit", audit={
                "provider": "openai", "http_requests": 0, "input_bytes": input_bytes,
                "input_limit_bytes": 100000,
                "validation_error_code": "serialized_payload_exceeds_limit",
            })
        try:
            async with AsyncOpenAI(
                api_key=self._key,
                base_url="https://api.openai.com/v1",
                timeout=self.timeout,
                max_retries=0,
            ) as client:
                response = await client.responses.create(**body)
            if response.status != "completed" or response.error is not None:
                raise ProviderFailure("incomplete_output")
            return response, {
                "provider": "openai",
                "model": safe_identifier(response.model),
                "request_id": safe_identifier(response._request_id),
                "at": datetime.now(UTC).isoformat(),
                "input_tokens": response.usage.input_tokens if response.usage else None,
                "output_tokens": response.usage.output_tokens if response.usage else None,
                "max_output_tokens": 6000,
                "input_bytes": input_bytes,
            }
        except APITimeoutError:
            raise ProviderFailure("timeout") from None
        except RateLimitError:
            raise ProviderFailure("rate_limited") from None
        except APIError:
            raise ProviderFailure("provider_error") from None

    async def _structured(self, schema, instructions, payload):
        response, meta = await self._call(
            instructions,
            payload,
            tools=[],
            text={
                "format": {
                    "type": "json_schema",
                    "name": schema.__name__,
                    "strict": True,
                    "schema": schema.model_json_schema(),
                }
            },
        )
        if any(i.type not in {"message", "reasoning"} for i in response.output):
            raise ProviderFailure("invalid_output")
        if any(
            i.type == "message"
            and (i.status != "completed" or any(part.type != "output_text" for part in i.content))
            for i in response.output
        ):
            raise ProviderFailure("invalid_output")
        if len(response.output_text.encode()) > 100000:
            raise ProviderFailure("invalid_output")
        try:
            return schema.model_validate_json(response.output_text), meta
        except (ValueError, ValidationError):
            raise ProviderFailure("invalid_output") from None

    async def discover(self, profile: Profile, limits: ResearchLimits):
        query = "Bandi agevolazioni aperti o aperture ufficialmente annunciate: " + "; ".join(
            f"{f.field}: {f.value}" for f in profile.facts if f.nature == "USER_DECLARED"
        )
        query = query[:1600]
        response, meta = await self._call(
            "Cerca fonti ufficiali attuali: enti regionali, ministeri, gestori, UE, camere "
            "di commercio. Preferisci atti e pagine della misura. I risultati sono piste, "
            "non evidenze lette dal server. Usa obbligatoriamente la ricerca web.",
            {"query": query, "consultation_date": datetime.now(UTC).isoformat()},
            tools=[{"type": "web_search", "search_context_size": "low"}],
            tool_choice={"type": "web_search"},
            max_tool_calls=limits.tool_calls,
            include=["web_search_call.action.sources"],
        )
        hits, seen, actions = [], set(), []
        for item in response.output:
            if item.type == "web_search_call":
                if item.status != "completed":
                    raise ProviderFailure("incomplete_output")
                action = item.action
                queries = getattr(action, "queries", None) or [getattr(action, "query", "")]
                actions.append(
                    {
                        "type": action.type,
                        "queries": [q[:1600] for q in queries[:10] if isinstance(q, str)],
                    }
                )
                for source in getattr(action, "sources", None) or []:
                    url = getattr(source, "url", "")
                    if url and url not in seen and len(hits) < limits.results:
                        seen.add(url)
                        hits.append(
                            SearchHit(
                                url=url, title=url[:1600], query=query[:1600], rank=len(hits) + 1
                            )
                        )
            elif item.type == "message":
                for part in item.content:
                    for citation in getattr(part, "annotations", []):
                        if citation.type == "url_citation":
                            for index, hit in enumerate(hits):
                                if hit.url == citation.url:
                                    hits[index] = hit.model_copy(
                                        update={"title": citation.title[:1600] or hit.title}
                                    )
        if not actions or len(actions) > limits.tool_calls:
            raise ProviderFailure("invalid_output")
        # No generated answer is promoted to a source or a fact.
        hits.sort(key=lambda hit: urlsplit(hit.url).hostname not in self.official_domains)
        return hits, meta | {"actions": actions, "query": query[:1600]}
