"""Offline v1 captured rejection and explicitly synthetic v2 comparison on saved sources."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

import comparison_report_probe as probe


def audit(capture: Path, output: Path):
    output.mkdir(parents=True, exist_ok=False)
    fixture = json.loads((capture / "fixture.json").read_text())
    metadata = json.loads((capture / "manifest.json").read_text())
    assert metadata["comparison_schema"] == "afos.opportunity-comparison/v1"
    assert metadata["comparison_prompt"] == "opportunity-comparison-v0.3"
    expected = (capture / "request-body.json").read_bytes()
    response = (capture / "response-body.bin").read_bytes()
    status = json.loads((capture / "http.json").read_text())["status"]
    assert json.loads((capture / "stream.json").read_text())["complete"]
    old = output / "historical-v1"
    old.mkdir()

    def replay(request):
        assert request.content == expected, "Historical request differs"
        return probe.httpx2.Response(status, content=response)

    outcome = asyncio.run(
        probe.run_probe(
            old,
            fixture,
            probe.CaptureTransport(probe.httpx2.MockTransport(replay), old),
            "offline",
            None,
            metadata["structured_mode"],
            "afos.opportunity-comparison/v1",
        )
    )
    assert outcome["status"] == "failed"
    assert outcome["audit"]["calls"][-1]["validation_error_code"] == "unverified_temporal_status"
    catalog = json.loads((capture / "catalog.json").read_text())
    entries = catalog["entries"]

    def reference(literal):
        # Test construction only, not a production correction/fallback.
        return next(
            e["evidence_id"] for e in entries if e["source_id"] == "s1" and literal in e["quote"]
        )

    def fact(text, literal):
        return {"text": text, "nature": "SOURCE_FACT", "evidence_ids": [reference(literal)]}

    beneficiaries = {
        "categories": [fact("PMI e mid-cap", "Possono accedere alle agevolazioni")],
        "requirements": [
            fact("Processo produttivo attivo", "processo produttivo attivo"),
            fact("Sede operativa o unita locale in Piemonte", "processo produttivo attivo"),
        ],
        "limitations": [fact("Mid-cap esclusivamente progetti green", "Nota per le mid-cap:")],
        "coverage": "INCOMPLETE",
    }
    temporal = {
        "opening": {"local_date": "2026-10-13", "evidence_ids": [reference("13/10/2026")]},
        "closing": {
            "local_date": "2028-10-29",
            "evidence_ids": [reference("12:00 del 29 ottobre 2028")],
        },
        "suspensions": [],
        "early_closures": [],
        "conflicts": [],
        "conditions": [
            fact("Possibili sospensioni per esaurimento delle risorse", "12:00 del 29 ottobre 2028")
        ],
        "unresolved": True,
    }
    synthetic = {
        "schema_version": "afos.opportunity-comparison/v2",
        "opportunities": [
            {
                "claims": [
                    fact("Linea A Digitalizzazione", "Sostegno all'adozione") | {"field": "measure"}
                ],
                "beneficiaries": beneficiaries,
                "temporal": temporal,
                "questions": ["Output v2 sintetico: requisiti e pertinenza da revisionare."],
            }
        ],
    }
    new = output / "synthetic-v2"
    new.mkdir()
    probe.write_json(
        new / "synthetic-output-note.json",
        {"synthetic": True, "not_live_output": True, "no_semantic_attestation": True},
    )
    body = {
        "model": probe.openrouter.PAID_MODEL,
        "choices": [
            {
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": json.dumps(synthetic)},
            }
        ],
    }
    result = asyncio.run(
        probe.run_probe(
            new,
            fixture,
            probe.CaptureTransport(
                probe.httpx2.MockTransport(lambda request: probe.httpx2.Response(200, json=body)),
                new,
            ),
            "offline",
            None,
            metadata["structured_mode"],
            "afos.opportunity-comparison/v2",
        )
    )
    assert result["status"] == "validated"
    report = json.loads((new / "report.json").read_text())
    assert report["opportunities"][0]["temporal_status"] == "UNKNOWN"
    assert report["status"] == "PARTIAL"
    meta = next(c for c in result["audit"]["calls"] if c.get("phase") == "comparison")
    assert meta["research_as_of"] == fixture["as_of"]
    assert any(fixture["as_of"] in x for x in report["limitations"])
    new_request = (new / "request-body.json").read_bytes()
    again = output / "synthetic-v2-replay"
    again.mkdir()

    def replay_v2(request):
        assert request.content == new_request
        return probe.httpx2.Response(200, json=body)

    repeated = asyncio.run(
        probe.run_probe(
            again,
            fixture,
            probe.CaptureTransport(probe.httpx2.MockTransport(replay_v2), again),
            "offline",
            None,
            metadata["structured_mode"],
            "afos.opportunity-comparison/v2",
        )
    )
    assert repeated["status"] == "validated"
    summary = {
        "historical_v1": "unchanged response, exact request, unverified_temporal_status",
        "response_sha256": hashlib.sha256(response).hexdigest(),
        "synthetic_v2": "PARTIAL / UNKNOWN; exact replay; as_of preserved in report and audit",
        "as_of": fixture["as_of"],
        "request_bytes": len(new_request),
        "catalog_omitted": catalog["omitted_characters"],
        "live_posts": 0,
    }
    probe.write_json(output / "summary.json", summary)
    print(json.dumps(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    audit(args.capture, args.output)
