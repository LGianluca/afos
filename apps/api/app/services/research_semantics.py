"""Typed extraction and conservative temporal derivation, not general NLI."""

import re
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, model_validator

from app.services.opportunity_research import Comparison, ResearchModel, Source, Text
from app.services.research_evidence import (
    Catalog,
    ClaimNature,
    ComparisonDraft,
    build_catalog,
    resolve,
)

SEMANTIC_VERSION = "afos.opportunity-comparison/v2"


class Fact(ResearchModel):
    text: str = Field(min_length=1, max_length=1400)
    nature: ClaimNature
    evidence_ids: list[str] = Field(max_length=4)


class AtomicClaim(Fact):
    field: Literal[
        "measure",
        "authority",
        "territory",
        "investment",
        "support",
        "amounts",
        "relevance",
        "conditions",
    ]


class DocumentedDate(ResearchModel):
    local_date: date
    evidence_ids: list[str] = Field(min_length=1, max_length=4)


class TemporalFacts(ResearchModel):
    opening: DocumentedDate | None
    closing: DocumentedDate | None
    suspensions: list[Fact] = Field(max_length=2)
    early_closures: list[Fact] = Field(max_length=2)
    conditions: list[Fact] = Field(max_length=2)
    conflicts: list[Fact] = Field(max_length=2)
    unresolved: bool


class Beneficiaries(ResearchModel):
    categories: list[Fact] = Field(max_length=2)
    requirements: list[Fact] = Field(max_length=3)
    limitations: list[Fact] = Field(max_length=3)
    coverage: Literal["INCOMPLETE", "EXTRACTED"]


class SemanticOpportunity(ResearchModel):
    claims: list[AtomicClaim] = Field(max_length=10)
    beneficiaries: Beneficiaries
    temporal: TemporalFacts
    questions: list[Text] = Field(max_length=8)

    @model_validator(mode="after")
    def public_fact_limit(self):
        count = (
            len(self.claims)
            + sum(
                len(group)
                for group in (
                    self.beneficiaries.categories,
                    self.beneficiaries.requirements,
                    self.beneficiaries.limitations,
                    self.temporal.suspensions,
                    self.temporal.early_closures,
                    self.temporal.conditions,
                    self.temporal.conflicts,
                )
            )
            + int(self.temporal.opening is not None)
            + int(self.temporal.closing is not None)
        )
        if not 1 <= count <= 14:
            raise ValueError("public fact limit")
        return self


class SemanticComparison(ResearchModel):
    schema_version: Literal["afos.opportunity-comparison/v2"]
    opportunities: list[SemanticOpportunity] = Field(max_length=3)


MONTHS = dict(
    zip(
        (
            "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre "
            "novembre dicembre"
        ).split(),
        range(1, 13),
        strict=True,
    )
)


def documented_dates(text: str) -> set[date]:
    """Exact supported date tokens only; no fuzzy search or cross-source fallback.

    Finding a date does not prove its role (opening vs closing), measure identity
    or relation to a clause. Those extraction judgments still need review.
    """
    values = set()
    patterns = (
        (r"(?<!\w)(\d{4})-(\d{2})-(\d{2})(?!\w)", "iso"),
        (r"(?<!\w)(\d{1,2})/(\d{1,2})/(\d{4})(?!\w)", "numeric"),
        (r"(?<!\w)(\d{1,2})\s+(" + "|".join(MONTHS) + r")\s+(\d{4})(?!\w)", "month"),
    )
    for pattern, kind in patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            a, b, c = match.groups()
            try:
                value = (
                    date(int(a), int(b), int(c))
                    if kind == "iso"
                    else date(int(c), MONTHS[b.lower()] if kind == "month" else int(b), int(a))
                )
                values.add(value)
            except ValueError:
                continue
    return values


def resolve_semantic(
    draft: SemanticComparison,
    catalog: Catalog,
    sources: list[Source],
    as_of: datetime,
) -> tuple[Comparison, list[dict]]:
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("reference time must be timezone aware")
    if catalog != build_catalog(sources, catalog.run_id):
        raise ValueError("inconsistent catalog")
    entries = {e.evidence_id: e for e in catalog.entries}
    official = {s.source_id for s in sources if s.official_basis}
    today = as_of.astimezone(ZoneInfo("Europe/Rome")).date()
    opportunities, decisions = [], []
    for item in draft.opportunities:
        claims = [c.model_dump() for c in item.claims]
        for group, label in (
            (item.beneficiaries.categories, "Categoria beneficiari"),
            (item.beneficiaries.requirements, "Requisito beneficiari"),
            (item.beneficiaries.limitations, "Limitazione beneficiari"),
        ):
            for fact in group:
                claims.append(
                    fact.model_dump()
                    | {
                        "field": "beneficiaries",
                        "text": f"{label}: {fact.text}",
                    }
                )
        temporal = item.temporal
        # Persist each extracted qualification separately, without treating absence
        # of an extracted qualification as proof of absence in the source.
        for group, label in (
            (temporal.suspensions, "Sospensione"),
            (temporal.early_closures, "Chiusura anticipata"),
            (temporal.conditions, "Condizione temporale"),
            (temporal.conflicts, "Contraddizione temporale"),
        ):
            for fact in group:
                claims.append(
                    fact.model_dump()
                    | {
                        "field": "temporal_status" if group is temporal.conflicts else "conditions",
                        "text": f"{label}: {fact.text}",
                    }
                )
        dates = {}
        for kind, fact in (("opening", temporal.opening), ("closing", temporal.closing)):
            if fact is None:
                continue
            if len(set(fact.evidence_ids)) != len(fact.evidence_ids):
                raise ValueError("duplicate date reference")
            selected = [entries.get(i) for i in fact.evidence_ids]
            if any(e is None or fact.local_date not in documented_dates(e.quote) for e in selected):
                raise ValueError("date not in selected evidence")
            dates[kind] = (fact, all(e.source_id in official for e in selected))
            claims.append(
                {
                    "field": "dates",
                    "text": (
                        f"{'Apertura' if kind == 'opening' else 'Chiusura'} documentata: "
                        f"{fact.local_date.isoformat()} (Europe/Rome; precisione giorno)."
                    ),
                    "nature": "SOURCE_FACT",
                    "evidence_ids": fact.evidence_ids,
                }
            )
        state, reason = "UNKNOWN", "operational_status_not_proven"
        opening = dates.get("opening")
        closing = dates.get("closing")
        if temporal.conflicts:
            state, reason = "CONFLICT", "extracted_conflict_requires_review"
        elif (
            temporal.unresolved
            or temporal.suspensions
            or temporal.early_closures
            or temporal.conditions
        ):
            reason = "unresolved_temporal_qualifications"
        elif opening and closing and opening[0].local_date > closing[0].local_date:
            reason = "inconsistent_date_order"
        elif opening and opening[1] and opening[0].local_date > today:
            state, reason = "OFFICIALLY_ANNOUNCED", "official_future_opening"
            # Use the actual grounded opening-date fact as temporal evidence under
            # the existing public contract. No invented OPEN/status assertion.
            next(c for c in claims if c["field"] == "dates")["field"] = "temporal_status"
        opportunities.append(
            {"claims": claims, "temporal_status": state, "questions": item.questions}
        )
        decisions.append(
            {"status": state, "reason": reason, "beneficiary_coverage": item.beneficiaries.coverage}
        )
    # Reuse exact ID resolution, public bounds, and ResearchReport validation.
    comparison = resolve(
        ComparisonDraft(
            schema_version="afos.opportunity-comparison/v1", opportunities=opportunities
        ),
        catalog,
        sources,
    )
    return comparison, decisions
