"""OpenRouter drafting and optional bounded discovery. Annotations are search hits only."""

import json
from datetime import UTC, datetime
from urllib.parse import urlsplit

from app.adapters.openrouter import OpenRouterClient
from app.services.llm_provider import ProviderFailure
from app.services.opportunity_research import ResearchLimits, SearchHit, WebDiscovery
from app.services.research_drafting import GUARD, ResearchDrafting


class OpenRouterWebDiscovery:
    def __init__(
        self, client: OpenRouterClient, enabled: bool, official_domains: tuple[str, ...] = ()
    ):
        self.client, self.enabled, self.official_domains = client, enabled, official_domains

    async def discover(self, profile, limits: ResearchLimits):
        if not self.enabled:
            raise ProviderFailure("unavailable")
        query = (
            "Bandi aperti o aperture ufficialmente annunciate: "
            + "; ".join(
                f"{f.field}: {f.value}" for f in profile.facts if f.nature == "USER_DECLARED"
            )
        )[:1600]
        message, meta = await self.client.complete(
            [
                {
                    "role": "system",
                    "content": GUARD + "Cerca fonti ufficiali attuali. "
                    "Usa la ricerca web; restituisci citazioni delle piste trovate. "
                    "Non promuovere snippet a evidenze lette da AFOS.",
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "query": query,
                            "as_of": datetime.now(UTC).isoformat(),
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            max_tokens=6000,
            phase="discovery",
            searches=limits.tool_calls,
            results=min(limits.results, 25),
        )
        hits, seen = [], set()
        try:
            annotations = message.get("annotations") or []
            if not isinstance(annotations, list):
                raise ValueError("invalid annotations")
            for annotation in annotations:
                if annotation.get("type") != "url_citation":
                    continue
                citation = annotation["url_citation"]
                url = citation["url"]
                if url in seen:
                    continue
                # Public URL enforcement and DNS validation remain the source reader's task.
                if urlsplit(url).scheme != "https":
                    continue
                hit = SearchHit(
                    url=url,
                    title=(citation.get("title") or url)[:1600],
                    snippet=(citation.get("content") or "")[:1600],
                    query=query,
                    rank=len(hits) + 1,
                )
                seen.add(url)
                hits.append(hit)
                if len(hits) >= min(limits.results, 25):
                    break
            # Missing annotations cannot prove that discovery returned zero results.
            if not hits:
                meta["validation_error_code"] = "discovery_no_https_citations"
                raise ProviderFailure("incomplete_output", meta["request_id"], audit=meta)
        except (ValueError, TypeError, KeyError, AttributeError):
            meta["validation_error_code"] = "discovery_invalid_annotations"
            raise ProviderFailure("invalid_output", meta["request_id"], audit=meta) from None
        hits.sort(key=lambda hit: urlsplit(hit.url).hostname not in self.official_domains)
        return hits, meta | {"query": query, "annotation_count": len(annotations)}


class OpenRouterResearchProvider(ResearchDrafting):
    def __init__(
        self,
        client: OpenRouterClient,
        discovery: WebDiscovery,
        structured_mode: str = "json_object",
    ):
        if structured_mode not in {"json_object", "json_schema"}:
            raise ValueError("invalid structured output mode")
        self.client, self.discovery = client, discovery
        self.model, self.structured_mode = client.model, structured_mode

    async def _structured(self, schema, instructions, payload):
        schema_json = schema.model_json_schema()
        response_format = {"type": self.structured_mode}
        if self.structured_mode == "json_schema":
            response_format["json_schema"] = {
                "name": schema.__name__,
                "strict": True,
                "schema": schema_json,
            }
        message, meta = await self.client.complete(
            [
                {
                    "role": "system",
                    "content": GUARD
                    + instructions
                    + "\nRestituisci solo JSON conforme allo schema seguente. "
                    + json.dumps(schema_json, ensure_ascii=False),
                },
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            max_tokens=6000,
            phase="profile" if schema.__name__ == "Profile" else "comparison",
            response_format=response_format,
        )
        try:
            if len(message["content"].encode()) > 100000:
                raise ValueError("output limit")
            return schema.model_validate_json(message["content"]), meta | {
                "structured_mode": self.structured_mode,
            }
        except ValueError:
            raise ProviderFailure("invalid_output", meta["request_id"], audit=meta) from None

    async def discover(self, profile, limits):
        return await self.discovery.discover(profile, limits)
