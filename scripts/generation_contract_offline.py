"""Exact v2 replay plus explicitly synthetic v3 wire checks. Mock transport only."""

import argparse
import asyncio
import copy
import hashlib
import json
from pathlib import Path

import comparison_report_probe as probe


def audit(capture: Path, output: Path):
    output.mkdir(parents=True, exist_ok=False)
    fixture = probe.load_captured_inputs(capture)
    metadata = json.loads((capture / "manifest.json").read_text())
    assert metadata["comparison_schema"] == "afos.opportunity-comparison/v2"
    assert metadata["comparison_prompt"] == "opportunity-comparison-v0.4"
    expected = (capture / "request-body.json").read_bytes()
    response = (capture / "response-body.bin").read_bytes()
    assert json.loads((capture / "stream.json").read_text())["complete"]
    historical = output / "historical-v2"
    historical.mkdir()

    def replay(request):
        assert request.content == expected, "Historical request differs"
        return probe.httpx2.Response(200, content=response)

    outcome = asyncio.run(probe.run_probe(
        historical, fixture,
        probe.CaptureTransport(probe.httpx2.MockTransport(replay), historical),
        "offline", None, metadata["structured_mode"], "afos.opportunity-comparison/v2",
    ))
    assert outcome["status"] == "comparison_failed"
    assert (historical / "response-body.bin").read_bytes() == response
    errors = json.loads((historical / "comparison-validation-errors.json").read_text())
    assert any("public fact limit" in e["msg"] for e in errors)
    historical_report = json.loads((historical / "report.json").read_text())
    captured_report = json.loads((capture / "report.json").read_text())
    # Replay execution timestamps differ; all report contents must be unchanged.
    for key in ("started_at", "finished_at"):
        historical_report.pop(key)
        captured_report.pop(key)
    assert historical_report == captured_report
    cat = json.loads((capture / "catalog.json").read_text())
    selected = next(e for e in cat["entries"] if e["source_id"] == "s1"
                    and "13/10/2026" in e["quote"] and "29 ottobre 2028" in e["quote"])
    # Constructed for v3 only, never labelled as model output or semantic success.
    synthetic = {
        "schema_version": "afos.opportunity-comparison/v3", "opportunities": [{
            "facts": [{"kind": "opening", "local_date": "2026-10-13",
                       "evidence_ids": [selected["evidence_id"]]},
                      {"kind": "closing", "local_date": "2028-10-29",
                       "evidence_ids": [selected["evidence_id"]]}],
            "beneficiary_coverage": "INCOMPLETE", "temporal_unresolved": True,
            "questions": ["Output sintetico: condizioni e beneficiari da revisionare."],
        }],
    }
    sizes = []
    for case in ("synthetic-v3", "synthetic-v3-fifteen-facts", "synthetic-v3-unknown-id"):
        directory = output / case
        directory.mkdir()
        draft = copy.deepcopy(synthetic)
        if case.endswith("fifteen-facts"):
            draft["opportunities"][0]["facts"] += [{
                "kind": "conditions", "text": "Synthetic unverified fact.",
                "nature": "UNVERIFIED", "evidence_ids": [],
            }] * 13
        if case.endswith("unknown-id"):
            draft["opportunities"][0]["facts"][0]["evidence_ids"] = ["ev_invented"]
        body = {"model": probe.openrouter.PAID_MODEL, "choices": [{
            "finish_reason": "stop", "message": {
                "role": "assistant", "content": json.dumps(draft),
            },
        }]}

        def respond(request, body=body):
            wire = json.loads(request.content)
            payload = json.loads(wire["messages"][-1]["content"])
            definitions = wire["response_format"]["json_schema"]["schema"]["$defs"]
            assert definitions["GenerationOpportunity"]["properties"]["facts"]["maxItems"] == 14
            assert definitions["EvidenceId"]["enum"] == [
                e["evidence_id"] for e in payload["catalog"]["entries"]
            ]
            assert payload["as_of"] == fixture["as_of"]
            assert payload["catalog"] == cat
            assert len(request.content) <= probe.openrouter.MAX_INPUT_BYTES
            sizes.append(len(request.content))
            return probe.httpx2.Response(200, json=body)

        transport = probe.CaptureTransport(probe.httpx2.MockTransport(respond), directory)
        result = asyncio.run(probe.run_probe(directory, fixture, transport, "offline", None))
        assert transport.calls == 1  # Simulated POST, no network, retry or ledger.
        report = json.loads((directory / "report.json").read_text())
        if case == "synthetic-v3":
            assert result["status"] == "validated"
            assert report["status"] == "PARTIAL"
            assert report["opportunities"][0]["temporal_status"] == "UNKNOWN"
            for claim in report["opportunities"][0]["claims"]:
                assert claim["evidence"][0]["quote"] == selected["quote"]
        else:
            assert result["status"] == "comparison_failed"
            assert report["opportunities"] == [] and report["status"] == "PARTIAL"
        probe.write_json(directory / "synthetic-note.json", {
            "synthetic": True, "not_live_output": True, "semantic_certification": False,
        })
    summary = {
        "historical_v2": "exact request/response; same public fact limit and source-only report",
        "response_sha256": hashlib.sha256(response).hexdigest(),
        "synthetic_v3": "exact quotes, PARTIAL/UNKNOWN; rejects 15 facts and unknown ID",
        "as_of": fixture["as_of"], "request_bytes": sizes,
        "live_posts": 0, "grants": 0, "catalog_omitted": cat["omitted_characters"],
    }
    probe.write_json(output / "summary.json", summary)
    print(json.dumps(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    audit(args.capture, args.output)
