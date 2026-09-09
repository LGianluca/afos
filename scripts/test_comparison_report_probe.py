"""Synthetic HTTP fixtures exercise real comparison/assembly; never live."""

import asyncio
import copy
import json
import tempfile
import unittest
from contextlib import nullcontext, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import comparison_report_probe as probe


class ProbeContracts(unittest.TestCase):
    def run_case(self, mutate=None, finish="stop"):
        fixture = json.loads(probe.FIXTURE.read_text(encoding="utf-8"))
        draft = copy.deepcopy(fixture["expected_comparison"])
        if mutate:
            mutate(draft, fixture)
        body = {"id": "synthetic-response", "model": probe.openrouter.PAID_MODEL,
                "provider": "StreamLake", "choices": [{"finish_reason": finish,
                "native_finish_reason": finish,
                "message": {"role": "assistant", "content": json.dumps(draft)}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 20}}
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            calls = []
            def respond(request):
                calls.append(request)
                return probe.httpx2.Response(200, json=body)
            transport = probe.CaptureTransport(probe.httpx2.MockTransport(respond), directory)
            outcome = asyncio.run(probe.run_probe(directory, fixture, transport,
                                                  "secret-placeholder", None,
                                                  contract="opportunity-comparison-v0.2"))
            self.assertEqual(len(calls), 1)
            request = json.loads((directory / "request-body.json").read_bytes())
            self.assertEqual(request["max_tokens"], 4000)
            self.assertEqual(request["provider"]["only"], ["streamlake/fp8"])
            self.assertNotIn("tools", request)
            self.assertFalse(request["reasoning"]["enabled"])
            instructions = request["messages"][0]["content"]
            self.assertIn("official_basis non vuoto", instructions)
            self.assertIn("due triple distinte", instructions)
            self.assertIn("sottotesto contiguo esatto", instructions)
            self.assertTrue((directory / "model-output.json").exists())
            for path in directory.iterdir():
                self.assertNotIn(b"secret-placeholder", path.read_bytes())
                self.assertNotIn(b"Authorization", path.read_bytes())
            # Offline replay through the same adapter and validators: zero network.
            replay = directory / "replay"
            replay.mkdir()
            expected = calls[0].content
            response = (directory / "response-body.bin").read_bytes()
            def replay_response(request):
                self.assertEqual(request.content, expected)
                return probe.httpx2.Response(200, content=response)
            replayed = asyncio.run(probe.run_probe(
                replay, fixture,
                probe.CaptureTransport(probe.httpx2.MockTransport(replay_response), replay),
                "offline", None, contract="opportunity-comparison-v0.2",
            ))
            self.assertEqual(replayed["status"], outcome["status"])
            if outcome["status"] == "validated":
                self.assertTrue((replay / "report.json").exists())
            if finish == "length":
                report = json.loads((directory / "report.json").read_text(encoding="utf-8"))
                self.assertEqual(report["opportunities"], [])
            return outcome, {p.name for p in directory.iterdir()}

    def test_valid_and_replay(self):
        outcome, _ = self.run_case()
        self.assertEqual(outcome["status"], "validated")

    def test_invented_evidence_diagnostic_and_replay(self):
        def mutate(draft, fixture):
            draft["opportunities"][0]["claims"][0]["evidence"][0]["quote"] = "invented"
        outcome, files = self.run_case(mutate)
        self.assertEqual(outcome["status"], "failed")
        self.assertIn("report-validation-errors.json", files)
        self.assertEqual(outcome["audit"]["calls"][-1]["validation_error_code"],
                         "evidence_not_literal")

    def test_schema_failure_keeps_output(self):
        def mutate(draft, fixture):
            draft["opportunities"][0]["temporal_status"] = "INVALID"
        _, files = self.run_case(mutate)
        self.assertIn("comparison-validation-errors.json", files)

    def test_invalid_references_and_temporal_contracts(self):
        for case in ("source", "anchor", "unofficial", "conflict", "duplicate", "unsupported"):
            with self.subTest(case=case):
                def mutate(draft, fixture, case=case):
                    opportunity = draft["opportunities"][0]
                    claim = opportunity["claims"][0]
                    if case == "source":
                        claim["evidence"][0]["source_id"] = "unknown"
                    elif case == "anchor":
                        claim["evidence"][0]["anchor"] = "wrong"
                    elif case == "unofficial":
                        fixture["sources"][0]["official_basis"] = ""
                    elif case == "unsupported":
                        claim["evidence"] = []
                    else:
                        opportunity["temporal_status"] = "CONFLICT"
                        if case == "duplicate":
                            claim["evidence"].append(copy.deepcopy(claim["evidence"][0]))
                outcome, files = self.run_case(mutate)
                self.assertEqual(outcome["status"], "failed")
                self.assertIn("report-validation-errors.json", files)

    def test_conflict_is_representable_with_two_distinct_evidences(self):
        def mutate(draft, fixture):
            source = fixture["sources"][0]
            quote = "Avviso sintetico incompatibile: domande chiuse dal 7 settembre 2026."
            source["passages"].append({"anchor": "fixture:p2", "text": quote})
            opportunity = draft["opportunities"][0]
            opportunity["temporal_status"] = "CONFLICT"
            opportunity["claims"][0]["evidence"].append({
                "source_id": source["source_id"], "anchor": "fixture:p2", "quote": quote,
            })
        outcome, _ = self.run_case(mutate)
        self.assertEqual(outcome["status"], "validated")

    def test_length_is_not_accepted(self):
        outcome, _ = self.run_case(finish="length")
        # Runner may publish a source-only PARTIAL, but it must not use the draft.
        self.assertEqual(outcome["status"], "comparison_failed")
        self.assertEqual(outcome["report_status"], "PARTIAL")
        self.assertTrue(any(a.get("error_code") == "incomplete_output" or
                            a.get("finish_reason") == "length"
                            for a in outcome["audit"]["calls"]))

    def test_one_post_no_search_no_retry(self):
        class Ledger:
            def __init__(self):
                self.calls = 0
            def consume(self, searches):
                self.calls += 1
                return "reserved"
        ledger = Ledger()
        budget = probe.OnePost(ledger)
        with self.assertRaises(probe.ProviderFailure):
            budget.consume(1)
        self.assertEqual(ledger.calls, 0)
        self.assertEqual(budget.consume(0), "reserved")
        with self.assertRaises(probe.ProviderFailure):
            budget.consume(0)
        self.assertEqual(ledger.calls, 1)

    def test_preflight_zero_budget_never_executes_or_creates_capture(self):
        class Ledger:
            requests = exa_posts = searches = 0
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "not-created"
            argv = ["probe", "--expected-head", "synthetic-head", "--output", str(output),
                    "--config", "unused", "--ledger", "unused", "--epoch", "unused"]
            config = {"AFOS_OPENROUTER_ENDPOINT": "streamlake/fp8",
                      "AFOS_RESEARCH_PROVIDER_TIMEOUT_SECONDS": "100"}
            with patch.object(probe.sys, "argv", argv), \
                 patch.object(probe.subprocess, "check_output", return_value="synthetic-head"), \
                 patch.object(probe, "configuration", return_value=config), \
                 patch.object(probe, "ledger_lock", return_value=nullcontext()), \
                 patch.object(probe, "PersistentSmokeBudget", return_value=Ledger()), \
                 patch.object(probe, "run_probe") as run, redirect_stdout(StringIO()):
                probe.main()
                run.assert_not_called()
                self.assertFalse(output.exists())
                argv.append("--execute-once")
                with self.assertRaises(SystemExit):
                    probe.main()
                run.assert_not_called()
                self.assertFalse(output.exists())

    def test_cli_replay_has_no_live_transport(self):
        fixture = json.loads(probe.FIXTURE.read_text(encoding="utf-8"))
        body = {"model": probe.openrouter.PAID_MODEL, "choices": [{
            "finish_reason": "stop", "message": {"role": "assistant",
            "content": json.dumps(fixture["expected_comparison"])}}]}
        with tempfile.TemporaryDirectory() as temporary:
            capture, output = Path(temporary) / "capture", Path(temporary) / "replay"
            capture.mkdir()
            transport = probe.CaptureTransport(probe.httpx2.MockTransport(
                lambda request: probe.httpx2.Response(200, json=body)), capture)
            asyncio.run(probe.run_probe(capture, fixture, transport, "offline", None,
                                         contract="opportunity-comparison-v0.2"))
            probe.write_json(capture / "fixture.json", fixture)
            probe.write_json(capture / "manifest.json", {
                "head": "synthetic-head", "structured_mode": "json_schema",
                "comparison_prompt": "opportunity-comparison-v0.2",
            })
            argv = ["probe", "--expected-head", "synthetic-head", "--output", str(output),
                    "--replay", str(capture)]
            with patch.object(probe.sys, "argv", argv), \
                 patch.object(probe.subprocess, "check_output", return_value="synthetic-head"), \
                 patch.object(probe.httpx2, "AsyncHTTPTransport",
                              side_effect=AssertionError("No live transport in replay")), \
                 redirect_stdout(StringIO()):
                probe.main()
            result = json.loads((output / "outcome.json").read_text())
            self.assertEqual(result["status"], "validated")

class CatalogProbeContracts(unittest.TestCase):
    def test_synthetic_v1_unknown_id_retains_only_sources_and_audit(self):
        fixture = json.loads(probe.FIXTURE.read_text(encoding="utf-8"))
        for invalid in (False, True):
            with self.subTest(invalid=invalid), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)
                calls = []
                def respond(request, calls=calls, invalid=invalid):
                    calls.append(request)
                    payload = json.loads(json.loads(request.content)["messages"][-1]["content"])
                    draft = {"schema_version": "afos.opportunity-comparison/v1", "opportunities": [{
                        "temporal_status": "UNKNOWN", "questions": [], "claims": [{
                            "field": "conditions", "text": "Synthetic output, not live evidence",
                            "nature": "SOURCE_FACT", "evidence_ids": ["ev_unknown" if invalid else
                                payload["catalog"]["entries"][0]["evidence_id"]]}]}]}
                    return probe.httpx2.Response(200, json={"model": probe.openrouter.PAID_MODEL,
                        "choices": [{"finish_reason": "stop", "message": {
                            "role": "assistant", "content": json.dumps(draft)}}]})
                outcome = asyncio.run(probe.run_probe(directory, fixture,
                    probe.CaptureTransport(probe.httpx2.MockTransport(respond), directory),
                    "offline", None, contract="afos.opportunity-comparison/v1"))
                self.assertEqual(len(calls), 1)
                self.assertTrue((directory / "catalog.json").exists())
                report = json.loads((directory / "report.json").read_text())
                if invalid:
                    self.assertEqual(report["opportunities"], [])
                    self.assertEqual(report["status"], "PARTIAL")
                    self.assertTrue(any(a.get("validation_error_code") ==
                        "invalid_evidence_reference" for a in outcome["audit"]["calls"]))
                else:
                    self.assertEqual(outcome["status"], "validated")
                    quote = report["opportunities"][0]["claims"][0]["evidence"][0]["quote"]
                    self.assertEqual(quote, fixture["sources"][0]["passages"][0]["text"])


class CapturedInputContracts(unittest.TestCase):
    def test_isolated_sources_are_bound_to_the_sent_catalog(self):
        fixture = json.loads(probe.FIXTURE.read_text(encoding="utf-8"))
        fixture["catalog_run_id"] = "synthetic-input-capture"
        sources = [probe.research.Source.model_validate(s) for s in fixture["sources"]]
        cat = probe.research_drafting.build_catalog(sources, fixture["catalog_run_id"])
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            probe.write_json(directory / "fixture.json", fixture)
            probe.write_json(directory / "manifest.json", {
                "comparison_schema": "afos.opportunity-comparison/v1"})
            probe.write_json(directory / "catalog.json", cat.model_dump())
            probe.write_json(directory / "request-body.json", {"messages": [{
                "content": json.dumps({"catalog": cat.model_dump()})}]})
            self.assertEqual(probe.load_captured_inputs(directory), fixture)
            fixture["sources"][0]["passages"][0]["text"] += " altered"
            probe.write_json(directory / "fixture.json", fixture)
            with self.assertRaisesRegex(ValueError, "catalog/source mismatch"):
                probe.load_captured_inputs(directory)


if __name__ == "__main__":
    unittest.main()
