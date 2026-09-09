"""Direct, bounded Exa search. Results are untrusted leads, never acquired evidence."""

import asyncio
import json
import logging
from datetime import UTC, datetime
from decimal import Decimal
from time import monotonic
from urllib.parse import urlsplit

import httpx2

from app.adapters.openrouter import cost, diagnostic_identifier, http_failure_code, retry_after
from app.services.llm_provider import ProviderCancelled, ProviderFailure
from app.services.opportunity_research import (
    Profile,
    ResearchLimits,
    SearchHit,
    validate_jsonb_text,
)

ENDPOINT = "https://api.exa.ai/search"
MAX_BYTES = 200_000
logger = logging.getLogger(__name__)


def discovery_query(profile: Profile) -> str:
    # Required context first, each bounded independently so dates cannot be cut off.
    fields = ("territory", "investment", "timing", "activity", "size", "amount")
    facts = {f.field: f.value for f in profile.facts if f.nature == "USER_DECLARED"}
    return f"Bandi aperti o ufficialmente annunciati al {datetime.now(UTC).date()}; " + "; ".join(
        f"{field}: {facts[field][:220]}" for field in fields if field in facts
    )


def search_hits(data: dict, query: str, limit: int) -> list[SearchHit]:
    results = data.get("results")
    if not isinstance(results, list) or len(results) > limit:
        raise ValueError("invalid results")
    hits, seen = [], set()
    for result in results:
        if not isinstance(result, dict):
            raise ValueError("invalid result")
        url, title = result.get("url"), result.get("title")
        if not isinstance(url, str) or any(ord(c) <= 32 for c in url):
            raise ValueError("invalid url")
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("invalid url")
        if title is not None and not isinstance(title, str):
            raise ValueError("invalid title")
        validate_jsonb_text(title)
        validate_jsonb_text(url)
        if url not in seen:
            hits.append(
                SearchHit(
                    url=url,
                    title=(title or url)[:1600],
                    query=query,
                    rank=len(hits) + 1,
                    snippet="",
                )
            )
            seen.add(url)
    return hits


class ExaWebDiscovery:
    def __init__(self, api_key: str, timeout: int = 100, *, budget=None):
        if not api_key.strip() or type(timeout) is not int or not 1 <= timeout <= 100:
            raise ValueError("invalid Exa configuration")
        self._key, self.timeout, self.budget = api_key, timeout, budget

    async def discover(self, profile: Profile, limits: ResearchLimits):
        started = monotonic()
        meta = dict(
            provider="exa",
            phase="discovery",
            at=datetime.now(UTC).isoformat(),
            http_requests=0,
            http_status=None,
            request_id=None,
            cost_usd=None,
            estimated_cost_usd=None,
            remote_search_attested=False,
            search_requests=None,
            transport_status="FAILED",
        )
        reservation = None
        try:
            if limits.tool_calls < 1:
                raise ProviderFailure("unavailable")
            query = discovery_query(profile)
            limit = min(limits.results, 3)
            body = {
                "query": query,
                "type": "auto",
                "numResults": limit,
                "contents": {"text": False, "highlights": False},
            }
            if self.budget is not None:
                reservation = self.budget.reserve_exa()
            # The runner's timeout_at cancels this block; no renewal of its deadline.
            async with asyncio.timeout(self.timeout):
                async with httpx2.AsyncClient(
                    timeout=self.timeout, follow_redirects=False, trust_env=False
                ) as client:
                    meta["http_requests"] = 1
                    async with client.stream(
                        "POST",
                        ENDPOINT,
                        json=body,
                        headers={"x-api-key": self._key, "Accept": "application/json"},
                    ) as response:
                        meta["http_status"] = response.status_code
                        meta["retry_after"] = retry_after(response.headers.get("retry-after"))
                        raw = bytearray()
                        async for chunk in response.aiter_bytes():
                            raw.extend(chunk)
                            if len(raw) > MAX_BYTES:
                                raise ProviderFailure("invalid_output")
                        meta["response_complete"] = True
            try:
                data = json.loads(raw, parse_float=Decimal)
            except (ValueError, RecursionError):
                data = None
            if isinstance(data, dict):
                meta["request_id"] = diagnostic_identifier(data.get("requestId"), self._key)
            if meta["http_status"] != 200:
                tag = data.get("tag") if isinstance(data, dict) else None
                meta["provider_error_code"] = (
                    tag
                    if isinstance(tag, str)
                    and tag
                    in {
                        "INVALID_REQUEST_BODY",
                        "INVALID_API_KEY",
                        "RATE_LIMIT_EXCEEDED",
                        "DEFAULT_ERROR",
                    }
                    else "other"
                )
                raise ProviderFailure(http_failure_code(meta["http_status"]))
            if not isinstance(data, dict) or data.get("error"):
                raise ProviderFailure("invalid_output")
            hits = search_hits(data, query, limit)
            costs = data.get("costDollars")
            meta.update(
                estimated_cost_usd=cost(costs.get("total")) if isinstance(costs, dict) else None,
                remote_search_attested=True,
                search_requests=1,
                result_count=len(hits),
                transport_status="SUCCEEDED",
            )
            return hits, meta
        except asyncio.CancelledError:
            meta["error_code"] = "cancelled"
            raise ProviderCancelled(meta) from None
        except (TimeoutError, httpx2.TimeoutException):
            status = meta["http_status"]
            code = http_failure_code(status) if status is not None and status != 200 else "timeout"
            meta["error_code"] = code
            raise ProviderFailure(code, audit=meta) from None
        except ProviderFailure as error:
            meta["error_code"] = error.code
            raise ProviderFailure(error.code, meta.get("request_id"), audit=meta) from None
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
            meta["error_code"] = "invalid_output"
            raise ProviderFailure("invalid_output", audit=meta) from None
        except httpx2.HTTPError:
            meta["error_code"] = "provider_error"
            raise ProviderFailure("provider_error", audit=meta) from None
        finally:
            meta["duration_ms"] = max(0, int((monotonic() - started) * 1000))
            if reservation is not None:
                self.budget.observe(reservation, meta)
            logger.info("exa_call %s", json.dumps(meta))
