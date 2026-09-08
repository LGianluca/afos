"""Explicit local smoke capture. No effect unless installed by the opt-in launcher."""

import json
import subprocess
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from app.adapters import openrouter
from app.adapters.openrouter_research import OpenRouterResearchProvider
from app.adapters.research_sources import IsolatedSourceReader
from app.services import conversation_orchestrator, opportunity_research, research_drafting
from comparison_report_probe import ROOT, CaptureTransport, write_json

ACTIVE = ContextVar("synthetic_smoke_capture", default=False)
COMPARING = ContextVar("synthetic_smoke_comparing", default=False)


@contextmanager
def capture_synthetic_research(output: Path, config: dict):
    """Capture at most one exact synthetic message; other requests never enter the capture."""
    # Resolve SDK HTTP subclasses before the local transport factory is installed.
    # research_from_env imports this adapter lazily during API lifespan startup.
    from app.adapters.openai_research import OpenAIResearchProvider  # noqa: F401

    output = output.resolve()
    if output.exists() or any((p / ".git").exists() for p in (output, *output.parents)):
        raise ValueError("Capture must be a new directory outside Git")
    if config.get("AFOS_ENV") != "local" or \
       config.get("AFOS_RESEARCH_DISCOVERY_PROVIDER") != "exa":
        raise ValueError("Synthetic capture only supports local direct Exa smoke")
    expected = json.loads((ROOT / "evaluation/opportunity-research/v0/synthetic-smoke-profile.json")
                          .read_text(encoding="utf-8"))["content"]
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    secrets = [config[k] for k in ("OPENROUTER_API_KEY", "EXA_API_KEY") if config.get(k)]
    claimed = False
    captured_result = None
    comparison_schema = None
    fixture = {}

    def save(name, value):
        # Only this explicit synthetic capture can serialize full errors/inputs.
        text = json.dumps(value, ensure_ascii=True, default=str)
        for secret in secrets:
            text = text.replace(secret, "[REDACTED]")
        write_json(output / name, json.loads(text))

    runner_generate = opportunity_research.ResearchRunner.generate
    discover = OpenRouterResearchProvider.discover
    compare = research_drafting.ResearchDrafting.compare
    structured = OpenRouterResearchProvider._structured
    read = IsolatedSourceReader.read
    report_type = opportunity_research.ResearchReport
    final_validate = conversation_orchestrator._validated_research_result
    async_client = openrouter.httpx2.AsyncClient

    async def generate(self, messages):
        nonlocal claimed, fixture, captured_result
        matches = len(messages) == 1 and messages[0].role == "user" and \
            " ".join(messages[0].content.split()) == " ".join(expected.split())
        if not matches or claimed:
            return await runner_generate(self, messages)
        claimed = True
        output.mkdir(parents=True, exist_ok=False)
        fixture = {"message": messages[0].content, "message_id": messages[0].message_id,
                   "as_of": datetime.now(UTC).isoformat(), "sources": []}
        save("fixture.json", fixture)
        save("manifest.json", {
            "head": head, "kind": "explicit-synthetic-full-smoke",
            "comparison_prompt": research_drafting.COMPARISON_PROMPT,
            "comparison_schema": research_drafting.DRAFT_VERSION,
            "structured_mode": config.get("AFOS_OPENROUTER_STRUCTURED_OUTPUT", "json_object"),
            "report_schema": opportunity_research.VERSION,
            "fixture_reference": "evaluation/opportunity-research/v0/synthetic-smoke-profile.json",
        })
        token = ACTIVE.set(True)
        try:
            result = await runner_generate(self, messages)
            captured_result = result
            save("runner-outcome.json", {"status": "returned", "audit": result.provider_audit})
            return result
        except BaseException as error:
            save("runner-outcome.json", {"status": "failed", "type": type(error).__name__,
                                         "code": getattr(error, "code", None),
                                         "audit": getattr(error, "audit", None)})
            raise
        finally:
            ACTIVE.reset(token)

    async def discovery(self, profile, limits):
        if ACTIVE.get():
            # Runner invokes discovery only AFTER its profile provenance checks.
            fixture["profile"] = profile.model_dump(mode="json")
            save("validated-profile.json", fixture["profile"])
            save("fixture.json", fixture)
        hits, audit = await discover(self, profile, limits)
        if ACTIVE.get():
            fixture["hits"] = [hit.model_dump(mode="json") for hit in hits]
            save("exa-results.json", {"hits": fixture["hits"], "audit": audit})
            save("fixture.json", fixture)
        return hits, audit

    async def source_read(self, hit, source_id, limits):
        source = await read(self, hit, source_id, limits)
        if ACTIVE.get():
            # source_id is supplied by the runner, never used as an untrusted path.
            index = len(list(output.glob("reader-*.json")))
            save(f"reader-{index}.json", source.model_dump(mode="json"))
        return source

    async def structured_capture(self, schema, instructions, payload):
        nonlocal comparison_schema
        if ACTIVE.get() and COMPARING.get():
            comparison_schema = schema
            save("schemas.json", {"comparison": schema.model_json_schema(),
                                  "report": report_type.model_json_schema()})
        return await structured(self, schema, instructions, payload)

    async def comparison(self, profile, sources):
        if not ACTIVE.get():
            return await compare(self, profile, sources)
        fixture["sources"] = [s.model_dump(mode="json") for s in sources]
        save("comparison-sources.json", fixture["sources"])
        save("fixture.json", fixture)
        token = COMPARING.set(True)
        try:
            return await compare(self, profile, sources)
        except BaseException as error:
            save("comparison-error.json", {"type": type(error).__name__,
                                           "code": getattr(error, "code", None),
                                           "audit": getattr(error, "audit", None)})
            raise
        finally:
            COMPARING.reset(token)
            request_path = output / "request-body.json"
            if request_path.exists():
                request = json.loads(request_path.read_bytes())
                payload = json.loads(request["messages"][-1]["content"])
                fixture["as_of"] = payload["as_of"]
                fixture["catalog_run_id"] = payload["catalog"]["run_id"]
                save("catalog.json", payload["catalog"])
                save("fixture.json", fixture)
            response_path = output / "response-body.bin"
            if response_path.exists():
                try:
                    response = json.loads(response_path.read_bytes())
                    content = response["choices"][0]["message"]["content"]
                    save("model-output.json", content)
                    comparison_schema.model_validate_json(content)
                except Exception as error:
                    save("comparison-validation.json", {
                        "type": type(error).__name__,
                        "errors": error.errors(include_url=False)
                        if callable(getattr(error, "errors", None)) else [],
                    })

    class CapturedReport(report_type):
        def __init__(self, **kwargs):
            if ACTIVE.get():
                save("report-input.json", kwargs)
            try:
                super().__init__(**kwargs)
            except Exception as error:
                if ACTIVE.get():
                    save("report-validation.json", {
                        "status": "failed", "type": type(error).__name__,
                        "errors": error.errors(include_url=False)
                        if callable(getattr(error, "errors", None)) else [],
                    })
                raise
            if ACTIVE.get():
                save("report-validation.json", {"status": "validated"})

    def final(result):
        if result is not captured_result:
            return final_validate(result)
        try:
            validated = final_validate(result)
            save("report.json", validated.model_dump(mode="json"))
            save("final-validation.json", {"status": "validated"})
            return validated
        except Exception as error:
            save("final-validation.json", {"status": "failed", "type": type(error).__name__})
            raise

    def client(**kwargs):
        if not (ACTIVE.get() and COMPARING.get()):
            return async_client(**kwargs)
        return async_client(**kwargs, transport=CaptureTransport(
            openrouter.httpx2.AsyncHTTPTransport(retries=0), output,
            config.get("OPENROUTER_API_KEY", ""), (config.get("EXA_API_KEY", ""),),
        ))

    with ExitStack() as stack:
        for target, name, replacement in (
            (opportunity_research.ResearchRunner, "generate", generate),
            (OpenRouterResearchProvider, "discover", discovery),
            (OpenRouterResearchProvider, "_structured", structured_capture),
            (research_drafting.ResearchDrafting, "compare", comparison),
            (IsolatedSourceReader, "read", source_read),
            (opportunity_research, "ResearchReport", CapturedReport),
            (conversation_orchestrator, "_validated_research_result", final),
            (openrouter.httpx2, "AsyncClient", client),
        ):
            stack.enter_context(patch.object(target, name, replacement))
        yield
