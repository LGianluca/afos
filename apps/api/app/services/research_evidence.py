"""AFOS-owned exact excerpt catalog; integrity is not semantic entailment."""

import json
import re
from hashlib import sha256
from typing import Literal

from pydantic import Field

from app.services.opportunity_research import (
    Claim,
    Comparison,
    Opportunity,
    ResearchModel,
    Source,
    Text,
)

DRAFT_VERSION = "afos.opportunity-comparison/v1"
CATALOG_VERSION = "afos.evidence-catalog/v1"
MAX_ENTRIES = 64
MAX_CHARACTERS = 32000
MAX_EXCERPT = 1600


ClaimField = Claim.model_fields["field"].annotation
ClaimNature = Claim.model_fields["nature"].annotation
TemporalStatus = Opportunity.model_fields["temporal_status"].annotation


class DraftClaim(ResearchModel):
    field: ClaimField
    text: Text
    nature: ClaimNature
    evidence_ids: list[str] = Field(max_length=4)


class DraftOpportunity(ResearchModel):
    claims: list[DraftClaim] = Field(min_length=1, max_length=14)
    temporal_status: TemporalStatus
    questions: list[Text] = Field(max_length=8)


class ComparisonDraft(ResearchModel):
    schema_version: Literal["afos.opportunity-comparison/v1"]
    opportunities: list[DraftOpportunity] = Field(max_length=3)


class Excerpt(ResearchModel):
    evidence_id: str
    source_id: str
    content_version: str
    anchor: str
    start: int
    end: int
    quote: Text


class Catalog(ResearchModel):
    schema_version: Literal["afos.evidence-catalog/v1"] = CATALOG_VERSION
    run_id: str
    entries: list[Excerpt]
    omitted_characters: int
    coverage: list[dict]


def digest(value: object) -> str:
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def ranges(text: str):
    """Pack whole sentences, preserving original offsets and one-sentence overlap.

    Newlines alone are not boundaries (HTML extraction breaks inline phrases).
    Oversized sentences are omitted whole, never cut to manufacture evidence.
    """
    boundaries = [0, *(m.end() for m in re.finditer(r"[.!?](?:\s+|$)", text))]
    if boundaries[-1] != len(text):
        boundaries.append(len(text))
    units = list(zip(boundaries, boundaries[1:], strict=False))
    index = 0
    while index < len(units):
        start, end = units[index]
        if end - start > MAX_EXCERPT:
            index += 1
            continue
        stop = index + 1
        while stop < len(units) and units[stop][1] - start <= MAX_EXCERPT:
            end = units[stop][1]
            stop += 1
        if text[start:end].strip():
            yield start, end
        if stop == len(units):
            break
        index = max(index + 1, stop - 1)


def build_catalog(sources: list[Source], run_id: str) -> Catalog:
    if not run_id or len({s.source_id for s in sources}) != len(sources):
        raise ValueError("ambiguous catalog")
    entries, coverage = [], []
    total, omitted = 0, 0
    for source in sources:
        if len({p.anchor for p in source.passages}) != len(source.passages):
            raise ValueError("ambiguous passage")
        version = digest(source.model_dump(mode="json"))
        for passage in source.passages:
            covered = set()
            if source.status in {"READ", "PARTIAL"}:
                for start, end in ranges(passage.text):
                    if len(entries) >= MAX_ENTRIES or total + end - start > MAX_CHARACTERS:
                        continue
                    identity = [CATALOG_VERSION, run_id, source.source_id, version,
                                passage.anchor, start, end]
                    entries.append(Excerpt(
                        evidence_id="ev_" + digest(identity), source_id=source.source_id,
                        content_version=version, anchor=passage.anchor, start=start, end=end,
                        quote=passage.text[start:end],
                    ))
                    total += end - start
                    covered.update(range(start, end))
            missing = len(passage.text) - len(covered)
            omitted += missing
            coverage.append({"source_id": source.source_id, "anchor": passage.anchor,
                             "characters": len(passage.text), "omitted_characters": missing})
    return Catalog(run_id=run_id, entries=entries, omitted_characters=omitted, coverage=coverage)


def resolve(draft: ComparisonDraft, catalog: Catalog, sources: list[Source]) -> Comparison:
    # Rebuild from the same source snapshots: reject tampering, stale versions,
    # ambiguous IDs/anchors, offsets, quotes and unavailable sources without fallback.
    if catalog != build_catalog(sources, catalog.run_id):
        raise ValueError("inconsistent catalog")
    entries = {e.evidence_id: e for e in catalog.entries}
    opportunities = []
    for opportunity in draft.opportunities:
        claims = []
        for claim in opportunity.claims:
            if len(set(claim.evidence_ids)) != len(claim.evidence_ids):
                raise ValueError("duplicate evidence reference")
            evidence = []
            for evidence_id in claim.evidence_ids:
                if evidence_id not in entries:
                    raise ValueError("unknown evidence reference")
                entry = entries[evidence_id]
                evidence.append({"source_id": entry.source_id, "anchor": entry.anchor,
                                 "quote": entry.quote})
            claims.append(claim.model_dump(exclude={"evidence_ids"}) | {"evidence": evidence})
        opportunities.append(opportunity.model_dump(exclude={"claims"}) | {"claims": claims})
    return Comparison(opportunities=opportunities)
