"""Wire-visible bounds and run-scoped references; semantic validators stay in v2."""

from enum import StrEnum
from typing import Literal

from pydantic import Field, create_model

from app.services.opportunity_research import ResearchModel, Text
from app.services.research_evidence import Catalog
from app.services.research_semantics import (
    SEMANTIC_VERSION,
    DocumentedDate,
    Fact,
    SemanticComparison,
)

GENERATION_VERSION = "afos.opportunity-comparison/v3"
TEXT_GROUPS = {
    "beneficiary_category": ("beneficiaries", "categories"),
    "beneficiary_requirement": ("beneficiaries", "requirements"),
    "beneficiary_limitation": ("beneficiaries", "limitations"),
    "suspension": ("temporal", "suspensions"),
    "early_closure": ("temporal", "early_closures"),
    "temporal_condition": ("temporal", "conditions"),
    "conflict": ("temporal", "conflicts"),
}
TextKind = Literal[
    "measure", "authority", "territory", "investment", "support", "amounts",
    "relevance", "conditions", "beneficiary_category", "beneficiary_requirement",
    "beneficiary_limitation", "suspension", "early_closure", "temporal_condition", "conflict",
]


def generation_schema(catalog: Catalog) -> type[ResearchModel]:
    """The same catalog-bound type is serialized by adapters and validates output.

    A shared enum definition avoids repeating up to 64 long IDs in each branch.
    Empty catalogs permit only empty reference lists and no documented dates.
    """
    ids = [entry.evidence_id for entry in catalog.entries]
    evidence_type = StrEnum("EvidenceId", {f"E{i}": value for i, value in enumerate(ids)})
    references = list[evidence_type] if ids else list[str]
    text_fact = create_model(
        "GenerationFact", __base__=Fact,
        kind=(TextKind, ...),
        evidence_ids=(references, Field(max_length=4 if ids else 0)),
    )
    fact_type = text_fact
    if ids:
        date_fact = create_model(
            "GenerationDate", __base__=DocumentedDate,
            kind=(Literal["opening", "closing"], ...),
            evidence_ids=(references, Field(min_length=1, max_length=4)),
        )
        fact_type = text_fact | date_fact
    opportunity = create_model(
        "GenerationOpportunity", __base__=ResearchModel,
        facts=(list[fact_type], Field(min_length=1, max_length=14)),
        beneficiary_coverage=(Literal["INCOMPLETE", "EXTRACTED"], ...),
        temporal_unresolved=(bool, ...),
        questions=(list[Text], Field(max_length=8)),
    )
    return create_model(
        "GenerationComparison", __base__=ResearchModel,
        schema_version=(Literal["afos.opportunity-comparison/v3"], ...),
        opportunities=(list[opportunity], Field(max_length=3)),
    )


def to_semantic(draft: ResearchModel) -> SemanticComparison:
    """Lossless grouping, then the unchanged v2 bounds/validators. Never truncate."""
    opportunities = []
    for item in draft.model_dump(mode="json")["opportunities"]:
        grouped = {
            "claims": [],
            "beneficiaries": {
                "categories": [], "requirements": [], "limitations": [],
                "coverage": item["beneficiary_coverage"],
            },
            "temporal": {
                "opening": None, "closing": None, "suspensions": [], "early_closures": [],
                "conditions": [], "conflicts": [], "unresolved": item["temporal_unresolved"],
            },
            "questions": item["questions"],
        }
        for fact in item["facts"]:
            kind = fact.pop("kind")
            if kind in ("opening", "closing"):
                if grouped["temporal"][kind] is not None:
                    raise ValueError("duplicate documented date")
                grouped["temporal"][kind] = fact
            elif kind in TEXT_GROUPS:
                section, group = TEXT_GROUPS[kind]
                grouped[section][group].append(fact)
            else:
                grouped["claims"].append(fact | {"field": kind})
        opportunities.append(grouped)
    return SemanticComparison(schema_version=SEMANTIC_VERSION, opportunities=opportunities)
