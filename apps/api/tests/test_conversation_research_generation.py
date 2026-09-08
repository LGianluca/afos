"""Captured v2 stays rejected; every constructed v3 response is synthetic."""

import asyncio
import copy
import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic import Field, ValidationError, create_model
from test_conversation_research import profile, source
from test_conversation_research_evidence import report

from app.services.opportunity_research import Passage, ResearchModel
from app.services.research_evidence import Catalog, build_catalog
from app.services.research_generation import TEXT_GROUPS, generation_schema, to_semantic
from app.services.research_semantics import (
    SemanticComparison,
    SemanticOpportunity,
    resolve_semantic,
)

ROOT = Path(__file__).parents[3]
CAPTURE = json.loads(
    (ROOT / "evaluation/opportunity-research/v0/captured-generation-v2.json").read_text()
)


def flatten_synthetic(v2):
    """Test-only lossless re-encoding; never repair historical IDs or drop facts."""
    result = {"schema_version": "afos.opportunity-comparison/v3", "opportunities": []}
    for item in v2["opportunities"]:
        facts = []
        for claim in item["claims"]:
            fact = copy.deepcopy(claim)
            fact["kind"] = fact.pop("field")
            facts.append(fact)
        for kind, (section, group) in TEXT_GROUPS.items():
            facts.extend(copy.deepcopy(f) | {"kind": kind} for f in item[section][group])
        for kind in ("opening", "closing"):
            if item["temporal"][kind] is not None:
                facts.append(copy.deepcopy(item["temporal"][kind]) | {"kind": kind})
        result["opportunities"].append({
            "facts": facts, "beneficiary_coverage": item["beneficiaries"]["coverage"],
            "temporal_unresolved": item["temporal"]["unresolved"],
            "questions": copy.deepcopy(item["questions"]),
        })
    return result


def assert_wire_schema(schema, catalog):
    definitions = schema["$defs"]
    facts = definitions["GenerationOpportunity"]["properties"]["facts"]
    assert facts["maxItems"] == 14 and facts["minItems"] == 1
    assert definitions["EvidenceId"]["enum"] == [e["evidence_id"] for e in catalog["entries"]]
    for name in ("GenerationFact", "GenerationDate"):
        refs = definitions[name]["properties"]["evidence_ids"]
        assert refs["maxItems"] == 4
        assert refs["items"] == {"$ref": "#/$defs/EvidenceId"}
    assert definitions["GenerationDate"]["properties"]["evidence_ids"]["minItems"] == 1


def test_captured_schema_lacks_both_constraints_and_local_v2_still_rejects():
    wire = CAPTURE["response_format"]
    assert wire["type"] == "json_schema" and wire["json_schema"]["strict"] is True
    assert CAPTURE["provider"]["require_parameters"] is True
    assert wire["json_schema"]["schema"] == SemanticComparison.model_json_schema()
    # Recreate ONLY the exported field constraints, omitting the after validator.
    # Exact schema equality makes this a check of this captured schema, not a
    # general JSON Schema validator or a claim about the provider implementation.
    wire_opportunity = create_model(
        "SemanticOpportunity", __base__=ResearchModel,
        **{name: (field.annotation, field)
           for name, field in SemanticOpportunity.model_fields.items()},
    )
    wire_comparison = create_model(
        "SemanticComparison", __base__=ResearchModel,
        schema_version=(SemanticComparison.model_fields["schema_version"].annotation, ...),
        opportunities=(list[wire_opportunity], Field(max_length=3)),
    )
    assert wire_comparison.model_json_schema() == wire["json_schema"]["schema"]
    wire_comparison.model_validate(CAPTURE["draft"])
    with pytest.raises(ValidationError, match="public fact limit"):
        SemanticComparison.model_validate(CAPTURE["draft"])
    schema_text = json.dumps(wire["json_schema"]["schema"])
    assert '"maxItems": 14' not in schema_text
    for name in ("Fact", "AtomicClaim", "DocumentedDate"):
        assert wire["json_schema"]["schema"]["$defs"][name]["properties"]["evidence_ids"][
            "items"
        ] == {"type": "string"}


def test_new_schema_counts_all_historical_facts_and_rejects_every_invented_id():
    catalog = Catalog.model_validate(CAPTURE["catalog"])
    schema = generation_schema(catalog)
    assert_wire_schema(schema.model_json_schema(), CAPTURE["catalog"])
    synthetic = flatten_synthetic(CAPTURE["draft"])
    assert len(synthetic["opportunities"][0]["facts"]) == 15
    with pytest.raises(ValidationError):
        schema.model_validate(synthetic)
    known = {e.evidence_id for e in catalog.entries}
    invalid = []
    # Independently check all references without slicing the historical output
    # to make it pass or assigning a similar valid ID to an invalid reference.
    for fact in synthetic["opportunities"][0]["facts"]:
        one = copy.deepcopy(synthetic)
        one["opportunities"][0]["facts"] = [fact]
        if any(i not in known for i in fact["evidence_ids"]):
            invalid.extend(i for i in fact["evidence_ids"] if i not in known)
            with pytest.raises(ValidationError):
                schema.model_validate(one)
        else:
            schema.model_validate(one)
    assert len(invalid) == 3 and len(set(invalid)) == 2


def synthetic(catalog):
    return json.loads(
        (ROOT / "evaluation/opportunity-research/v0/synthetic-generation-comparison.json")
        .read_text().replace("EV_SYNTHETIC", catalog.entries[0].evidence_id)
    )


def test_lossless_fourteen_fact_projection_keeps_each_group_and_local_limits():
    cat = Catalog.model_validate(CAPTURE["catalog"])
    payload = synthetic(cat)
    item = payload["opportunities"][0]
    fact = item["facts"][0]
    kinds = ["measure", "authority", "territory", "investment", "support", *TEXT_GROUPS]
    item["facts"] = [fact | {"kind": kind, "text": f"Synthetic {kind}"} for kind in kinds]
    item["facts"] += [{"kind": kind, "local_date": "2026-10-13",
                       "evidence_ids": fact["evidence_ids"]} for kind in ("opening", "closing")]
    assert len(item["facts"]) == 14
    typed = generation_schema(cat).model_validate(payload)
    before = typed.model_dump(mode="json")
    semantic = to_semantic(typed)
    assert flatten_synthetic(semantic.model_dump(mode="json")) == payload
    assert typed.model_dump(mode="json") == before
    item["facts"].append(fact)
    with pytest.raises(ValidationError):
        generation_schema(cat).model_validate(payload)
    item["facts"] = [fact | {"kind": "beneficiary_requirement"}] * 4
    # Subgroup maxima are still v2 local checks; not claimed wire constraints.
    with pytest.raises(ValidationError):
        to_semantic(generation_schema(cat).model_validate(payload))
    item["facts"] = [{"kind": "opening", "local_date": "2026-10-13",
                      "evidence_ids": fact["evidence_ids"]}] * 2
    with pytest.raises(ValueError, match="duplicate documented date"):
        to_semantic(generation_schema(cat).model_validate(payload))


def test_run_binding_empty_catalog_unknown_and_exact_resolution():
    sources = [source()]
    cat = build_catalog(sources, "synthetic-a")
    payload = synthetic(cat)
    with pytest.raises(ValidationError):
        generation_schema(build_catalog(sources, "synthetic-b")).model_validate(payload)
    typed = generation_schema(cat).model_validate(payload)
    comparison, _ = resolve_semantic(to_semantic(typed), cat, sources, datetime.now(UTC))
    report(comparison, sources)
    assert comparison.opportunities[0].claims[0].evidence[0].quote == cat.entries[0].quote
    empty = build_catalog([], "empty")
    with pytest.raises(ValidationError):
        generation_schema(empty).model_validate(payload)
    fact = payload["opportunities"][0]["facts"][0]
    fact.update(nature="UNVERIFIED", evidence_ids=[])
    typed = generation_schema(empty).model_validate(payload)
    comparison, _ = resolve_semantic(to_semantic(typed), empty, [], datetime.now(UTC))
    assert comparison.opportunities[0].claims[0].nature == "UNVERIFIED"
    assert comparison.opportunities[0].temporal_status == "UNKNOWN"


def test_valid_reference_does_not_certify_relevance_exceptions_or_exclusivity():
    # Deliberately false SYNTHETIC claim: deterministic validation is not NLI.
    sources = [source().model_copy(update={"passages": [Passage(
        anchor="text:1", text="Possibili sospensioni se fondi esauriti o in fase di esaurimento."
    )]})]
    cat = build_catalog(sources, "synthetic-semantic-negative")
    payload = synthetic(cat)
    fact = payload["opportunities"][0]["facts"][0]
    fact.update(kind="temporal_condition", text="Chiude anticipatamente solo se fondi esauriti.")
    comparison, _ = resolve_semantic(
        to_semantic(generation_schema(cat).model_validate(payload)), cat, sources, datetime.now(UTC)
    )
    report(comparison, sources)  # Accepted structurally; human semantic verdict is REJECT.
    assert comparison.opportunities[0].temporal_status == "UNKNOWN"


def test_projection_failure_is_audited_without_salvaging_facts(monkeypatch):
    from app.adapters.openrouter_research import OpenRouterResearchProvider
    from app.services import research_drafting
    from app.services.llm_provider import ProviderFailure

    monkeypatch.setattr(research_drafting, "uuid4", lambda: "synthetic-projection")
    sources = [source()]
    cat = build_catalog(sources, "synthetic-projection")
    payload = synthetic(cat)
    payload["opportunities"][0]["facts"] = [{
        "kind": "opening", "local_date": "2026-10-13",
        "evidence_ids": [cat.entries[0].evidence_id],
    }] * 2
    typed = generation_schema(cat).model_validate(payload)
    provider = object.__new__(OpenRouterResearchProvider)
    provider._structured = AsyncMock(return_value=(typed, {"request_id": "synthetic"}))
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(provider.compare(profile(), sources))
    assert caught.value.audit["validation_stage"] == "semantic_projection"
    assert caught.value.audit["validation_error_code"] == "invalid_semantic_structure"
    assert caught.value.audit["comparison_schema"] == "afos.opportunity-comparison/v3"
    assert typed.model_dump(mode="json") == payload
    provider._structured.assert_awaited_once()
