"""Explicit synthetic-only comparison probe. Default preflight; replay never uses network."""

import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))

import httpx2  # noqa: E402
import legacy_comparison_v02  # noqa: E402
import legacy_comparison_v1  # noqa: E402
import legacy_comparison_v2  # noqa: E402
import legacy_comparison_v3  # noqa: E402
from app.adapters import openrouter  # noqa: E402
from app.adapters.openrouter_research import OpenRouterResearchProvider  # noqa: E402
from app.services import opportunity_research as research  # noqa: E402
from app.services import research_drafting  # noqa: E402
from app.services.conversation_orchestrator import (  # noqa: E402
    _validated_provider_audit,
    _validated_research_result,
)
from app.services.conversations import ConversationService  # noqa: E402
from app.services.llm_provider import LLMMessage, ProviderFailure  # noqa: E402
from app.services.research_evidence import ComparisonDraft as ComparisonV1  # noqa: E402
from app.services.research_semantics import SemanticComparison as ComparisonV2  # noqa: E402
from legacy_comparison_v02 import LegacyComparison  # noqa: E402
from openrouter_local_api import configuration, ledger_lock  # noqa: E402
from openrouter_smoke_ledger import PersistentSmokeBudget  # noqa: E402
from pydantic import ValidationError  # noqa: E402

FIXTURE = ROOT / "evaluation/opportunity-research/v0/isolated-comparison.json"


def write_json(path, value, secret=""):
    text = json.dumps(value, ensure_ascii=True, indent=2, default=str)
    if secret:
        text = text.replace(secret, "[REDACTED]")
    path.write_text(text, encoding="utf-8")


class OnePost:
    """Additional process-local cap; delegates existing ledger, never grants/refunds."""

    def __init__(self, ledger):
        self.ledger, self.used = ledger, False

    def consume(self, searches):
        if searches or self.used:
            raise ProviderFailure("unavailable")
        self.used = True
        return self.ledger.consume(0)

    def observe(self, reservation, audit):
        return self.ledger.observe(reservation, audit)


class CaptureStream(httpx2.AsyncByteStream):
    def __init__(self, stream, directory, secret, extra_secrets=()):
        self.stream, self.directory = stream, directory
        self.secrets = [s for s in (secret, *extra_secrets) if s]
        self.body = bytearray()

    async def __aiter__(self):
        try:
            async for chunk in self.stream:
                self.body.extend(chunk[:max(0, openrouter.MAX_RESPONSE_BYTES - len(self.body))])
                self.save()
                yield chunk
            write_json(self.directory / "stream.json", {"complete": True})
        finally:
            self.save()

    def save(self):
        data = bytes(self.body)
        for secret in self.secrets:
            data = data.replace(secret.encode(), b"[REDACTED]")
        (self.directory / "response-body.bin").write_bytes(data)

    async def aclose(self):
        await self.stream.aclose()


class CaptureTransport(httpx2.AsyncBaseTransport):
    def __init__(self, inner, directory, secret="", extra_secrets=()):
        self.inner, self.directory, self.secret = inner, directory, secret
        self.extra_secrets = extra_secrets
        self.calls = 0

    async def handle_async_request(self, request):
        self.calls += 1
        if self.calls != 1 or request.method != "POST" or str(request.url) != openrouter.ENDPOINT:
            raise RuntimeError("Probe allows exactly one OpenRouter comparison POST")
        body = await request.aread()
        if any(s and s.encode() in body for s in (self.secret, *self.extra_secrets)):
            raise RuntimeError("Credential detected in synthetic request; not captured or sent")
        parsed = json.loads(body)
        assert "tools" not in parsed and "tool_choice" not in parsed
        assert parsed["provider"]["only"] == ["streamlake/fp8"]
        assert parsed["provider"]["allow_fallbacks"] is False
        # No headers or authentication are ever written.
        (self.directory / "request-body.json").write_bytes(body)
        response = await self.inner.handle_async_request(request)
        write_json(self.directory / "http.json", {"status": response.status_code})
        write_json(self.directory / "stream.json", {"complete": False})
        return httpx2.Response(response.status_code, headers=response.headers,
                               stream=CaptureStream(response.stream, self.directory, self.secret,
                                                    self.extra_secrets),
                               extensions=response.extensions)

    async def aclose(self):
        await self.inner.aclose()


async def run_probe(directory, fixture, transport, key, budget, mode="json_schema",
                    contract="afos.opportunity-comparison/v3", prompt=None):
    """Real compare + runner assembly + conversation final validators; preceding phases fixed."""
    if "profile" in fixture:
        profile = research.Profile.model_validate(fixture["profile"])
    else:
        profile = research.Profile(facts=[{
            "field": field, "value": value, "quote": value,
            "message_id": fixture["message_id"], "nature": "USER_DECLARED",
        } for field, value in fixture["facts"].items()])
    sources = [research.Source.model_validate(s) for s in fixture["sources"]]
    assert all(f.quote in fixture["message"] for f in profile.facts)
    # The normal runner assigns s1, s2...; fixture IDs must be preserved by the stub reader.
    class FixedProvider(OpenRouterResearchProvider):
        comparison_completed = False
        comparison_schema = None

        async def compare(self, profile, sources):
            if contract == "opportunity-comparison-v0.2":
                result = await LegacyComparison.compare(self, profile, sources)
            elif contract == "afos.opportunity-comparison/v1":
                result = await legacy_comparison_v1.LegacyComparisonV1.compare(
                    self, profile, sources)
            elif contract == "afos.opportunity-comparison/v2":
                result = await legacy_comparison_v2.LegacyComparisonV2.compare(
                    self, profile, sources)
            elif contract == "afos.opportunity-comparison/v3":
                if prompt == "opportunity-comparison-v0.5":
                    result = await legacy_comparison_v3.LegacyComparisonV3.compare(
                        self, profile, sources)
                elif prompt in (None, research_drafting.COMPARISON_PROMPT):
                    result = await super().compare(profile, sources)
                else:
                    raise ValueError("Unknown comparison prompt")
            else:
                raise ValueError("Unknown comparison contract")
            self.comparison_completed = True
            return result

        async def _structured(self, schema, instructions, payload):
            self.comparison_schema = schema
            write_json(directory / "schemas.json", {"comparison": schema.model_json_schema(),
                       "report": real_report.model_json_schema()})
            if "catalog" in payload:
                fixture["catalog_run_id"] = payload["catalog"]["run_id"]
                write_json(directory / "catalog.json", payload["catalog"])
                write_json(directory / "fixture.json", fixture)
            return await super()._structured(schema, instructions, payload)

        async def profile(self, messages):
            return profile, {"synthetic_fixture": True}

        async def discover(self, profile, limits):
            if "hits" in fixture:
                return [research.SearchHit.model_validate(h) for h in fixture["hits"]], {
                    "synthetic_fixture": True,
                }
            return [research.SearchHit(url=s.requested_url, title=s.title,
                                       query="synthetic fixture, no discovery", rank=i + 1)
                    for i, s in enumerate(sources)], {"synthetic_fixture": True}

    class FixedReader:
        async def read(self, hit, source_id, limits):
            return next(s for s in sources if s.requested_url == hit.url)

    class FixedDate(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromisoformat(fixture["as_of"])

    run_id = fixture.get("catalog_run_id") or str(research_drafting.uuid4())
    real_report = research.ResearchReport

    def report_with_local_diagnostics(**kwargs):
        try:
            return real_report(**kwargs)
        except ValidationError as error:
            # Explicit opt-in synthetic capture only, never production logs.
            write_json(directory / "report-validation-errors.json",
                       error.errors(include_url=False), key)
            raise

    real_client = httpx2.AsyncClient
    def client_factory(**kwargs):
        return real_client(**kwargs, transport=transport)

    client = openrouter.OpenRouterClient(key, openrouter.PAID_MODEL, 100,
                                        budget=budget, endpoint="streamlake/fp8")
    provider = FixedProvider(client, None, mode)
    runner = research.ResearchRunner(provider, FixedReader(), research.ResearchLimits(
        timeout_seconds=330, sources=3, results=3, tool_calls=1, text_characters=20000,
    ))
    try:
        with patch.object(openrouter.httpx2, "AsyncClient", client_factory), \
             patch.object(research_drafting, "datetime", FixedDate), \
             patch.object(legacy_comparison_v02, "datetime", FixedDate), \
             patch.object(legacy_comparison_v1, "datetime", FixedDate), \
             patch.object(legacy_comparison_v1, "uuid4", return_value=run_id), \
             patch.object(legacy_comparison_v2, "datetime", FixedDate), \
             patch.object(legacy_comparison_v2, "uuid4", return_value=run_id), \
             patch.object(legacy_comparison_v3, "datetime", FixedDate), \
             patch.object(legacy_comparison_v3, "uuid4", return_value=run_id), \
             patch.object(research_drafting, "uuid4", return_value=run_id), \
             patch.object(research, "ResearchReport", report_with_local_diagnostics):
            async with asyncio.timeout(340):
                result = await runner.generate((
                    LLMMessage("user", fixture["message"], fixture["message_id"]),
                ))
        ConversationService._validate_content(result.content)
        _validated_provider_audit(result.provider_audit)
        _validated_research_result(result)
        write_json(directory / "report.json", result.research_report, key)
        outcome = {"status": "validated" if provider.comparison_completed else "comparison_failed",
                   "report_status": result.research_report["status"],
                   "audit": result.provider_audit}
    except ProviderFailure as error:
        outcome = {"status": "failed", "code": error.code, "audit": error.audit}
    except (Exception, asyncio.CancelledError) as error:
        # Local synthetic artifact only; unexpected failures must also remain reviewable.
        outcome = {"status": "failed", "code": type(error).__name__,
                   "diagnostic": str(error)[:2000]}
    finally:
        # Independently preserve full Comparison diagnostics even when adapter parsing fails.
        body_path = directory / "response-body.bin"
        if body_path.exists():
            try:
                parsed = json.loads(body_path.read_bytes())
                content = parsed["choices"][0]["message"]["content"]
                write_json(directory / "model-output.json", content, key)
                schema = (research.Comparison if contract == "opportunity-comparison-v0.2"
                          else ComparisonV1 if contract == "afos.opportunity-comparison/v1"
                          else ComparisonV2 if contract == "afos.opportunity-comparison/v2"
                          else provider.comparison_schema)
                schema.model_validate_json(content)
            except ValidationError as error:
                write_json(directory / "comparison-validation-errors.json",
                           error.errors(include_url=False), key)
            except (ValueError, KeyError, IndexError, TypeError):
                write_json(directory / "response-parse.json",
                           {"status": "not_parseable_as_comparison"})
    write_json(directory / "outcome.json", outcome, key)
    return outcome


def load_captured_inputs(capture: Path):
    """Read captured inputs only; no response adaptation, inference or new acquisition."""
    fixture = json.loads((capture / "fixture.json").read_text(encoding="utf-8"))
    source_file = capture / "comparison-sources.json"
    if source_file.exists():
        if fixture["sources"] != json.loads(source_file.read_text(encoding="utf-8")):
            raise ValueError("Captured sources mismatch")
    else:
        # Isolated v1/v2 captures retain their sources in fixture.json. Pin these
        # to the catalog actually sent, including content versions and offsets.
        manifest = json.loads((capture / "manifest.json").read_text())
        if manifest.get("comparison_schema") not in {
            "afos.opportunity-comparison/v1", "afos.opportunity-comparison/v2",
            "afos.opportunity-comparison/v3",
        }:
            raise ValueError("Unsupported captured inputs")
        request = json.loads((capture / "request-body.json").read_bytes())
        sent = json.loads(request["messages"][-1]["content"])["catalog"]
        sources = [research.Source.model_validate(s) for s in fixture["sources"]]
        rebuilt = research_drafting.build_catalog(sources, fixture["catalog_run_id"])
        if rebuilt.model_dump(mode="json") != sent or sent != json.loads(
            (capture / "catalog.json").read_text()
        ):
            raise ValueError("Captured catalog/source mismatch")
    return fixture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--epoch")
    parser.add_argument("--captured-inputs", type=Path)
    parser.add_argument("--expected-head", required=True)
    parser.add_argument("--output", type=Path, required=True)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--execute-once", action="store_true")
    group.add_argument("--replay", type=Path)
    args = parser.parse_args()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if head != args.expected_head:
        raise SystemExit("Candidate SHA mismatch")
    # Only an external directory may retain synthetic input/output.
    output = args.output.resolve()
    if output.exists() or any((p / ".git").exists() for p in (output, *output.parents)):
        raise SystemExit("Output must be a new external directory")
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if args.replay:
        capture = args.replay.resolve()
        metadata = json.loads((capture / "manifest.json").read_text())
        contract = metadata.get("comparison_schema")
        if contract is None and metadata.get("comparison_prompt") == "opportunity-comparison-v0.2":
            contract = "opportunity-comparison-v0.2"
        if contract not in {"opportunity-comparison-v0.2", "afos.opportunity-comparison/v1",
                            "afos.opportunity-comparison/v2", research_drafting.DRAFT_VERSION}:
            raise SystemExit("Unknown captured comparison contract")
        if metadata["head"] != head:
            raise SystemExit("Replay requires captured code version")
        fixture = json.loads((capture / "fixture.json").read_text(encoding="utf-8"))
        response = (capture / "response-body.bin").read_bytes()
        status = json.loads((capture / "http.json").read_text())["status"]
        expected = (capture / "request-body.json").read_bytes()
        complete = json.loads((capture / "stream.json").read_text())["complete"]
        class ReplayStream(httpx2.AsyncByteStream):
            async def __aiter__(self):
                yield response
                if not complete:
                    raise httpx2.ReadError("Captured response was interrupted")
        def replay(request):
            if request.content != expected:
                raise RuntimeError("Replay request differs from captured input")
            return httpx2.Response(status, stream=ReplayStream())
        inner = httpx2.MockTransport(replay)
        output.mkdir(parents=True, exist_ok=False)
        result = asyncio.run(run_probe(output, fixture, CaptureTransport(inner, output),
                                       "offline-placeholder", None, metadata["structured_mode"],
                                       contract, metadata.get("comparison_prompt")))
        print(json.dumps({"mode": "offline-replay", "status": result["status"]}))
        return
    if args.captured_inputs:
        fixture = load_captured_inputs(args.captured_inputs)
        # New execution: reuse acquired facts/sources, never old evidence IDs or old as_of.
        fixture.pop("catalog_run_id", None)
        fixture["as_of"] = datetime.now().astimezone().isoformat()
    if not all((args.config, args.ledger, args.epoch)):
        raise SystemExit("Config, existing ledger and epoch required")
    config = configuration(args.config, live=True)
    if config.get("AFOS_OPENROUTER_ENDPOINT") != "streamlake/fp8" or \
       config.get("AFOS_RESEARCH_PROVIDER_TIMEOUT_SECONDS") != "100":
        raise SystemExit("Unexpected routing/timeout")
    mode = config.get("AFOS_OPENROUTER_STRUCTURED_OUTPUT", "json_object")
    with ledger_lock(args.ledger):
        ledger = PersistentSmokeBudget(args.ledger, args.epoch)
        print(json.dumps({"head": head, "execute": args.execute_once,
                          "remaining": [ledger.requests, ledger.exa_posts, ledger.searches]}))
        if not args.execute_once:
            return
        if ledger.requests < 1:
            raise SystemExit("No OpenRouter budget; no request sent")
        if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip():
            raise SystemExit("Candidate must be clean")
        # Durable single-run claim, never remove to retry.
        output.mkdir(parents=True, exist_ok=False)
        write_json(output / "fixture.json", fixture)
        write_json(output / "manifest.json", {
            "head": head, "fixture": str(FIXTURE.relative_to(ROOT)),
            "fixture_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
            "comparison_prompt": research_drafting.COMPARISON_PROMPT,
            "comparison_schema": research_drafting.DRAFT_VERSION,
            "captured_inputs": str(args.captured_inputs) if args.captured_inputs else None,
            "input_sha256": hashlib.sha256(
                json.dumps(fixture, sort_keys=True).encode()).hexdigest(),
            "report_schema": research.VERSION, "structured_mode": mode,
            "state": "claimed", "maximum_posts": 1, "maximum_exa": 0,
        })
        key = config["OPENROUTER_API_KEY"]
        transport = CaptureTransport(httpx2.AsyncHTTPTransport(retries=0), output, key)
        result = asyncio.run(run_probe(output, fixture, transport, key, OnePost(ledger), mode))
        print(json.dumps({"status": result["status"],
                          "remaining": [ledger.requests, ledger.exa_posts, ledger.searches]}))


if __name__ == "__main__":
    main()
