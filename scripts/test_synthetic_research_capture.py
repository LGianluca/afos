"""Offline full capture and replay, including real Exa/OpenRouter adapter contracts."""

import asyncio
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import comparison_report_probe as probe
import synthetic_research_capture as capture
from app.adapters.exa_discovery import ExaWebDiscovery


class FullCapture(unittest.TestCase):
    def test_fresh_process_can_construct_research_with_capture(self):
        # A fresh interpreter is essential: other tests may already import the SDK.
        code = '''
import tempfile
from pathlib import Path
import comparison_report_probe as probe
from synthetic_research_capture import capture_synthetic_research
from app.api.lib.research_config import research_from_env
config = {"AFOS_ENV":"local", "AFOS_RESEARCH_PROVIDER":"openrouter",
          "AFOS_RESEARCH_MODEL":probe.openrouter.PAID_MODEL,
          "AFOS_OPENROUTER_ENDPOINT":"streamlake/fp8",
          "AFOS_RESEARCH_DISCOVERY_PROVIDER":"exa", "AFOS_OPENROUTER_WEB_SEARCH":"disabled",
          "OPENROUTER_API_KEY":"synthetic", "EXA_API_KEY":"synthetic-exa"}
with tempfile.TemporaryDirectory() as temporary:
    output=Path(temporary)/"not-created"
    with capture_synthetic_research(output, config):
        runner, settings=research_from_env(config)
        assert runner is not None and settings is not None
        assert type(runner.provider.discovery).__name__ == "ExaWebDiscovery"
        assert not output.exists()
'''
        subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parent, check=True)

    def exercise(self, invalid=False, unrelated=False):
        seed = json.loads(probe.FIXTURE.read_text(encoding="utf-8"))
        full_path = probe.ROOT / "evaluation/opportunity-research/v0/synthetic-smoke-profile.json"
        full = json.loads(full_path.read_text(encoding="utf-8"))
        text = "unrelated user" if unrelated else full["content"]
        profile = {"facts": [{"field": f, "value": v, "quote": v,
                              "message_id": "live-synthetic-id", "nature": "USER_DECLARED"}
                             for f, v in {"territory": "Torino", "activity": "manifatturiera",
                                          "investment": "ERP"}.items()]}
        if unrelated:
            profile = {"facts": []}
        draft = seed["expected_comparison"]

        source = probe.research.Source.model_validate(seed["sources"][0])
        calls = []
        def response(request):
            calls.append(str(request.url))
            if request.url.host == "api.exa.ai":
                return probe.httpx2.Response(200, json={"results": [{
                    "url": source.requested_url, "title": source.title,
                }]})
            body = json.loads(request.content)
            name = body["response_format"]["json_schema"]["name"]
            value = profile
            if name != "Profile":
                payload = json.loads(body["messages"][-1]["content"])
                value = json.loads(json.dumps(draft))
                value["schema_version"] = "afos.opportunity-comparison/v1"
                for opportunity in value["opportunities"]:
                    for claim in opportunity["claims"]:
                        claim.pop("evidence")
                        claim["evidence_ids"] = [payload["catalog"]["entries"][0]["evidence_id"]]
                if invalid:
                    # Synthetic semantic/structural error after faithful resolution.
                    value["opportunities"][0]["temporal_status"] = "CONFLICT"
            return probe.httpx2.Response(200, json={"model": probe.openrouter.PAID_MODEL,
                "choices": [{"finish_reason": "stop", "message": {
                    "role": "assistant", "content": json.dumps(value),
                }}]})
        real_client = probe.httpx2.AsyncClient
        class client(real_client):
            def __init__(self, **kwargs):
                kwargs.setdefault("transport", probe.httpx2.MockTransport(response))
                super().__init__(**kwargs)
        config = {"AFOS_ENV": "local", "AFOS_RESEARCH_DISCOVERY_PROVIDER": "exa",
                  "AFOS_OPENROUTER_STRUCTURED_OUTPUT": "json_schema",
                  "OPENROUTER_API_KEY": "model-secret", "EXA_API_KEY": "exa-secret"}
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary) / "capture"
            with patch.object(probe.httpx2, "AsyncClient", client), \
                 patch.object(probe.httpx2, "AsyncHTTPTransport",
                              return_value=probe.httpx2.MockTransport(response)), \
                 patch.object(capture.IsolatedSourceReader, "read",
                              new=AsyncMock(return_value=source)):
                model = probe.openrouter.OpenRouterClient(
                    "model-secret", probe.openrouter.PAID_MODEL, 100, endpoint="streamlake/fp8")
                provider = probe.OpenRouterResearchProvider(
                    model, ExaWebDiscovery("exa-secret", 100), "json_schema")
                runner = probe.research.ResearchRunner(provider, capture.IsolatedSourceReader(),
                    probe.research.ResearchLimits(timeout_seconds=330, text_characters=20000))
                with capture.capture_synthetic_research(directory, config):
                    try:
                        result = asyncio.run(runner.generate((probe.LLMMessage(
                            "user", text, "live-synthetic-id"),)))
                        capture.conversation_orchestrator._validated_research_result(result)
                    except probe.ProviderFailure:
                        self.assertTrue(invalid)
                if unrelated:
                    self.assertFalse(directory.exists())
                    self.assertEqual(len(calls), 1)
                    return
            self.assertEqual(len(calls), 3)
            self.assertEqual(sum("exa.ai" in url for url in calls), 1)
            for name in ("validated-profile.json", "exa-results.json", "reader-0.json",
                         "comparison-sources.json", "request-body.json", "response-body.bin",
                         "report-input.json", "report-validation.json"):
                self.assertTrue((directory / name).exists(), name)
            self.assertEqual((directory / "report.json").exists(), not invalid)
            for file in directory.iterdir():
                self.assertNotIn(b"model-secret", file.read_bytes())
                self.assertNotIn(b"exa-secret", file.read_bytes())
            fixture = json.loads((directory / "fixture.json").read_text())
            replay_dir = Path(temporary) / "replay"
            replay_dir.mkdir()
            expected = (directory / "request-body.json").read_bytes()
            body = (directory / "response-body.bin").read_bytes()
            def replay_response(request):
                self.assertEqual(request.content, expected)
                return probe.httpx2.Response(200, content=body)
            outcome = asyncio.run(probe.run_probe(replay_dir, fixture,
                probe.CaptureTransport(probe.httpx2.MockTransport(replay_response), replay_dir),
                "offline", None))
            self.assertEqual(outcome["status"], "failed" if invalid else "validated")
            if invalid:
                self.assertEqual(outcome["audit"]["calls"][-1]["validation_error_code"],
                                 "conflict_evidence_not_distinct")

    def test_full_capture_and_exact_replay(self):
        self.exercise()

    def test_rejection_keeps_capture_without_valid_report(self):
        self.exercise(invalid=True)

    def test_other_user_content_is_never_captured(self):
        self.exercise(unrelated=True)


if __name__ == "__main__":
    unittest.main()
