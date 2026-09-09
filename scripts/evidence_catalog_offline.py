"""Offline audit of preserved capture: old rejection and explicitly synthetic v1 draft."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

import comparison_report_probe as probe
from app.services.research_evidence import ComparisonDraft, build_catalog, resolve


def audit(capture: Path, output: Path):
    # Never edit capture, instantiate a live transport, load credentials or use a ledger.
    output.mkdir(parents=True, exist_ok=False)
    fixture_bytes = (capture / "fixture.json").read_bytes()
    sources_bytes = (capture / "comparison-sources.json").read_bytes()
    response_bytes = (capture / "response-body.bin").read_bytes()
    request_bytes = (capture / "request-body.json").read_bytes()
    fixture = json.loads(fixture_bytes)
    assert fixture["sources"] == json.loads(sources_bytes)
    metadata = json.loads((capture / "manifest.json").read_bytes())
    http_status = json.loads((capture / "http.json").read_bytes())["status"]
    assert json.loads((capture / "stream.json").read_bytes())["complete"]
    old = output / "historical"
    old.mkdir()

    def historical(request):
        assert request.content == request_bytes, "Historical serialized request changed"
        return probe.httpx2.Response(http_status, content=response_bytes)

    rejected = asyncio.run(probe.run_probe(
        old, fixture, probe.CaptureTransport(probe.httpx2.MockTransport(historical), old),
        "offline", None, metadata["structured_mode"], "opportunity-comparison-v0.2"))
    assert rejected["status"] == "failed"
    assert rejected["audit"]["calls"][-1]["validation_error_code"] == "evidence_not_literal"
    sources = [probe.research.Source.model_validate(s) for s in fixture["sources"]]
    catalog = build_catalog(sources, "offline-synthetic-execution")
    assert catalog == build_catalog(sources, catalog.run_id)
    for entry in catalog.entries:
        source = next(s for s in sources if s.source_id == entry.source_id)
        passage = next(p for p in source.passages if p.anchor == entry.anchor)
        assert entry.quote == passage.text[entry.start:entry.end]
    regressions = json.loads((probe.ROOT /
        "evaluation/opportunity-research/v0/captured-comparison-rejection.json").read_text())
    for sid, literal in regressions["passages"].items():
        assert any(e.source_id == sid and literal in e.quote for e in catalog.entries), sid
    selected = [next(e for e in catalog.entries if e.source_id == sid).evidence_id
                for sid in dict.fromkeys(e.source_id for e in catalog.entries)]
    synthetic = ComparisonDraft(schema_version="afos.opportunity-comparison/v1", opportunities=[{
        "temporal_status": "UNKNOWN", "questions": ["Output sintetico: verificare il supporto."],
        "claims": [{"field": "conditions", "text": "Claim sintetica per testare i riferimenti.",
                    "nature": "UNVERIFIED", "evidence_ids": selected}],
    }])
    resolved = resolve(synthetic, catalog, sources)
    assert {e.source_id for e in resolved.opportunities[0].claims[0].evidence} == {"s1", "s2"}
    # Valid IDs from another execution must never resolve, even with identical sources.
    try:
        resolve(synthetic, build_catalog(sources, "different-execution"), sources)
    except ValueError:
        pass
    else:
        raise AssertionError("Foreign execution accepted")
    fixture["catalog_run_id"] = catalog.run_id
    fixture["output_note"] = "Synthetic v1 output, not model-produced or semantically verified"
    new = output / "synthetic-v1"
    new.mkdir()
    response = {"model": probe.openrouter.PAID_MODEL, "choices": [{"finish_reason": "stop",
        "message": {"role": "assistant", "content": synthetic.model_dump_json()}}]}
    result = asyncio.run(probe.run_probe(new, fixture, probe.CaptureTransport(
        probe.httpx2.MockTransport(lambda request: probe.httpx2.Response(200, json=response)), new),
        "offline", None, metadata["structured_mode"], "afos.opportunity-comparison/v1"))
    assert result["status"] == "validated"
    expected = (new / "request-body.json").read_bytes()
    replay = output / "synthetic-v1-replay"
    replay.mkdir()

    def replay_response(request):
        assert request.content == expected
        return probe.httpx2.Response(200, json=response)

    replayed = asyncio.run(probe.run_probe(replay, fixture, probe.CaptureTransport(
        probe.httpx2.MockTransport(replay_response), replay), "offline", None,
        metadata["structured_mode"], "afos.opportunity-comparison/v1"))
    assert replayed["status"] == "validated"
    summary = {
        "note": "v1 output is synthetic; no inference or semantic attestation",
        "historical": "exact request, unchanged output rejected: evidence_not_literal",
        "synthetic_v1": "resolved, report validated, exact request replayed",
        "source_sha256": hashlib.sha256(sources_bytes).hexdigest(),
        "response_sha256": hashlib.sha256(response_bytes).hexdigest(),
        "catalog_entries": len(catalog.entries), "coverage": catalog.coverage,
        "captured_regression_spans_covered": list(regressions["passages"]),
        "omitted_characters": catalog.omitted_characters,
        "serialized_request_bytes": len(expected), "live_posts": 0,
    }
    probe.write_json(output / "summary.json", summary)
    print(json.dumps(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    audit(args.capture, args.output)
