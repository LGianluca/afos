"""Historical v3/v0.5 replay and explicitly synthetic v0.6 representability, no network."""

import argparse
import asyncio
import copy
import hashlib
import json
from pathlib import Path

import comparison_report_probe as probe

SYNTHETIC = probe.ROOT / "evaluation/opportunity-research/v0/synthetic-completeness-comparison.json"


def synthetic_draft(catalog):
    """Bind declared fixture slots by exact source/position, never repair model IDs."""
    template = json.loads(SYNTHETIC.read_text(encoding="utf-8"))
    assert template["synthetic"] is True
    slots = {}
    for name, position in template["reference_slots"].items():
        entries = [e for e in catalog["entries"] if all(e[k] == v for k, v in position.items())]
        assert len(entries) == 1
        slots[name] = entries[0]["evidence_id"]
    draft = copy.deepcopy(template["draft"])
    for item in draft["opportunities"]:
        for fact in item["facts"]:
            fact["evidence_ids"] = [slots[s] for s in fact["evidence_ids"]]
    return draft


def audit(capture, output):
    output.mkdir(parents=True, exist_ok=False)
    fixture = probe.load_captured_inputs(capture)
    meta = json.loads((capture / "manifest.json").read_text())
    assert meta["comparison_schema"] == "afos.opportunity-comparison/v3"
    assert meta["comparison_prompt"] == "opportunity-comparison-v0.5"
    assert json.loads((capture / "stream.json").read_text())["complete"]
    expected = (capture / "request-body.json").read_bytes()
    response = (capture / "response-body.bin").read_bytes()
    catalog = json.loads((capture / "catalog.json").read_text())
    summary = {}
    for historical in (True, False):
        directory = output / ("historical-v3-v05" if historical else "synthetic-v3-v06")
        directory.mkdir()

        def reply(request, historical=historical):
            if historical:
                assert request.content == expected, "Historical request differs"
                return probe.httpx2.Response(200, content=response)
            wire = json.loads(request.content)
            assert wire["response_format"] == json.loads(expected)["response_format"]
            assert json.loads(wire["messages"][-1]["content"])["catalog"] == catalog
            assert len(request.content) <= probe.openrouter.MAX_INPUT_BYTES
            return probe.httpx2.Response(200, json={"model": probe.openrouter.PAID_MODEL,
                "choices": [{"finish_reason": "stop", "message": {"role": "assistant",
                    "content": json.dumps(synthetic_draft(catalog))}}]})

        result = asyncio.run(probe.run_probe(
            directory, fixture,
            probe.CaptureTransport(probe.httpx2.MockTransport(reply), directory),
            "offline", None, "json_schema", "afos.opportunity-comparison/v3",
            "opportunity-comparison-v0.5" if historical else "opportunity-comparison-v0.6",
        ))
        assert result["status"] == "validated"
        report = json.loads((directory / "report.json").read_text())
        assert report["status"] == "PARTIAL"
        assert report["opportunities"][0]["temporal_status"] == "UNKNOWN"
        if historical:
            assert (directory / "response-body.bin").read_bytes() == response
            original = json.loads((capture / "report.json").read_text())
            for field in ("started_at", "finished_at"):
                original.pop(field)
                report.pop(field)
            assert report == original
        else:
            claims = report["opportunities"][0]["claims"]
            assert len(claims) == 14
            assert any(c["field"] == "relevance" and c["nature"] == "INFERENCE"
                       and "40.000 EUR" in c["text"] and "50.000 EUR" in c["text"]
                       and "Da verificare" in c["text"] for c in claims)
            for claim in claims:
                for evidence in claim["evidence"]:
                    assert any(e["quote"] == evidence["quote"]
                               and e["source_id"] == evidence["source_id"]
                               and e["anchor"] == evidence["anchor"] for e in catalog["entries"])
            probe.write_json(directory / "synthetic-note.json", {
                "synthetic": True, "live_improvement_proven": False,
                "monetary_decision": "Da verificare: base and applicability not certified",
            })
        summary[directory.name] = {
            "status": result["status"], "report": result["report_status"],
            "request_bytes": (directory / "request-body.json").stat().st_size,
        }
    summary.update(live_posts=0, grants=0, response_sha256=hashlib.sha256(response).hexdigest())
    probe.write_json(output / "summary.json", summary)
    print(json.dumps(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    audit(args.capture, args.output)
