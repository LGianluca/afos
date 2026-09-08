"""Versioned research evidence contract and bounded, tool-mediated orchestration.

No eligibility decisions. Providers propose text; server-owned evidence is authoritative
for acquisition/provenance, not for semantic or legal correctness.
"""

import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.services.llm_provider import LLMMessage, LLMResult, ProviderCancelled, ProviderFailure

Text = Annotated[str, Field(min_length=1, max_length=1600)]
URL = Annotated[str, Field(min_length=1, max_length=2048)]
VERSION = "afos.opportunity-research/v0"
PROMPT = "opportunity-research-v0.2"

# Only application-owned messages may become diagnostic codes. Never serialize
# ValidationError input, context, arbitrary locations, or untrusted exception text.
REPORT_ERRORS = {
    "duplicate source": "duplicate_source",
    "unsupported claim": "unsupported_claim",
    "unread source": "unread_source",
    "invented evidence": "evidence_not_literal",
    "unverified temporal status": "unverified_temporal_status",
    "conflict requires distinct temporal evidence": "conflict_evidence_not_distinct",
    "report limit": "report_size_limit",
    "invalid research text": "invalid_research_text",
}


def report_validation_code(error: ValidationError) -> str:
    for item in error.errors(include_input=False, include_url=False):
        cause = item.get("ctx", {}).get("error")
        if isinstance(cause, ValueError):
            code = REPORT_ERRORS.get(str(cause))
            if code:
                return code
    return "report_schema_invalid"


def validate_jsonb_text(value: object) -> None:
    """Reject text PostgreSQL cannot store, including untrusted keys and audit values."""
    if isinstance(value, str):
        if "\x00" in value:
            raise ValueError("invalid research text")
        value.encode("utf-8", errors="strict")
    elif isinstance(value, dict):
        for key, item in value.items():
            validate_jsonb_text(key)
            validate_jsonb_text(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            validate_jsonb_text(item)


class ResearchModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ProfileFact(ResearchModel):
    field: Literal["territory", "activity", "size", "investment", "amount", "timing"]
    value: Text
    nature: Literal["USER_DECLARED", "INFERRED"]
    message_id: str
    quote: Text


class Profile(ResearchModel):
    facts: list[ProfileFact] = Field(max_length=12)


class SearchHit(ResearchModel):
    url: URL
    title: Text
    query: Text
    rank: int = Field(ge=1, le=30)
    snippet: str = Field(default="", max_length=1600)


class Passage(ResearchModel):
    anchor: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=12000)


class Source(ResearchModel):
    source_id: str
    requested_url: URL
    final_url: URL
    title: Text
    acquired_at: datetime
    status: Literal["READ", "PARTIAL", "INACCESSIBLE", "UNSUPPORTED", "ERROR"]
    http_status: int | None = None
    mime: str = Field(default="", max_length=100)
    byte_sha256: str | None = None
    extractor: str = "stdlib-html-v1/pypdf-6.17.0"
    passages: list[Passage] = Field(default_factory=list, max_length=20)
    limitation: str = Field(default="", max_length=1600)
    official_basis: str = Field(default="", max_length=300)


class Evidence(ResearchModel):
    source_id: str
    anchor: str
    quote: Text


class Claim(ResearchModel):
    field: Literal[
        "measure",
        "authority",
        "territory",
        "dates",
        "beneficiaries",
        "investment",
        "support",
        "amounts",
        "conditions",
        "relevance",
        "temporal_status",
    ]
    text: Text
    nature: Literal["SOURCE_FACT", "INFERENCE", "UNVERIFIED"]
    evidence: list[Evidence] = Field(max_length=4)


class Opportunity(ResearchModel):
    claims: list[Claim] = Field(min_length=1, max_length=14)
    temporal_status: Literal["OPEN", "OFFICIALLY_ANNOUNCED", "CLOSED", "UNKNOWN", "CONFLICT"]
    questions: list[Text] = Field(max_length=8)


class Comparison(ResearchModel):
    opportunities: list[Opportunity] = Field(max_length=3)


class ResearchReport(ResearchModel):
    schema_version: Literal["afos.opportunity-research/v0"] = VERSION
    status: Literal["NEEDS_INFORMATION", "COMPLETED", "PARTIAL"]
    profile: Profile
    profile_hash: str
    started_at: datetime
    finished_at: datetime
    missing_information: list[Text] = Field(default_factory=list, max_length=8)
    hits: list[SearchHit] = Field(default_factory=list, max_length=30)
    sources: list[Source] = Field(default_factory=list, max_length=5)
    opportunities: list[Opportunity] = Field(default_factory=list, max_length=3)
    limitations: list[Text] = Field(default_factory=list, max_length=15)
    notice: str = (
        "Ricerca assistita: non certifica la pre-ammissibilità né la completezza delle opportunità."
    )

    @model_validator(mode="after")
    def evidence_matches(self):
        validate_jsonb_text(self.model_dump())
        sources = {s.source_id: s for s in self.sources}
        if len(sources) != len(self.sources):
            raise ValueError("duplicate source")
        for opportunity in self.opportunities:
            temporal_official = False
            temporal_evidence = set()
            for claim in opportunity.claims:
                if claim.nature != "UNVERIFIED" and not claim.evidence:
                    raise ValueError("unsupported claim")
                for ref in claim.evidence:
                    source = sources.get(ref.source_id)
                    if source is None or source.status not in {"READ", "PARTIAL"}:
                        raise ValueError("unread source")
                    if not any(
                        p.anchor == ref.anchor and ref.quote in p.text for p in source.passages
                    ):
                        raise ValueError("invented evidence")
                    if claim.field == "temporal_status":
                        temporal_evidence.add((ref.source_id, ref.anchor, ref.quote))
                    if (
                        claim.field == "temporal_status"
                        and source.official_basis
                        and claim.nature == "SOURCE_FACT"
                    ):
                        temporal_official = True
            if opportunity.temporal_status in {"OPEN", "OFFICIALLY_ANNOUNCED", "CLOSED"}:
                if not temporal_official:
                    raise ValueError("unverified temporal status")
            if opportunity.temporal_status == "CONFLICT" and len(temporal_evidence) < 2:
                # Distinct valid references are necessary, not semantic proof of conflict.
                raise ValueError("conflict requires distinct temporal evidence")
        if len(self.model_dump_json().encode()) > 131072:
            raise ValueError("report limit")
        return self


@dataclass(frozen=True)
class ResearchLimits:
    timeout_seconds: int = 45
    tool_calls: int = 3
    results: int = 10
    sources: int = 5
    download_bytes: int = 5_000_000
    pages: int = 20
    text_characters: int = 60000
    source_seconds: int = 8

    def __post_init__(self):
        maxima = (330, 3, 30, 5, 5_000_000, 20, 60000, 10)
        if any(
            type(v) is not int or not 1 <= v <= m
            for v, m in zip(self.__dict__.values(), maxima, strict=True)
        ):
            raise ValueError("invalid research limits")


class ResearchProvider(Protocol):
    model: str

    async def profile(self, messages: tuple[LLMMessage, ...]) -> tuple[Profile, dict]: ...
    async def discover(
        self, profile: Profile, limits: ResearchLimits
    ) -> tuple[list[SearchHit], dict]: ...
    async def compare(self, profile: Profile, sources: list[Source]) -> tuple[Comparison, dict]: ...


class SourceReader(Protocol):
    async def read(self, hit: SearchHit, source_id: str, limits: ResearchLimits) -> Source: ...


MISSING = {
    "territory": "In quale regione/comune si trova la sede dell’investimento?",
    "activity": "Quale attività svolge l’azienda (ATECO, se noto)?",
    "investment": "Quali beni, servizi o lavori intendi finanziare?",
}


class WebDiscovery(Protocol):
    async def discover(
        self, profile: Profile, limits: ResearchLimits,
    ) -> tuple[list[SearchHit], dict]:
        ...


class ResearchRunner:
    def __init__(self, provider: ResearchProvider, reader: SourceReader, limits: ResearchLimits):
        self.provider, self.reader, self.limits = provider, reader, limits

    async def generate(self, messages: tuple[LLMMessage, ...]) -> LLMResult:
        audit: list[dict] = []
        try:
            return await self._generate(messages, audit)
        except ProviderFailure as error:
            if error.audit:
                audit.append(error.audit)
            raise ProviderFailure(error.code, error.request_id, audit={"calls": audit}) from None
        except asyncio.CancelledError as error:
            if isinstance(error, ProviderCancelled):
                audit.append(error.audit)
            raise ProviderCancelled({"calls": audit}) from None
        except TimeoutError as error:
            if isinstance(error.__cause__, ProviderCancelled):
                audit.append(error.__cause__.audit)
            raise ProviderFailure("timeout", audit={"calls": audit}) from None
        except (ValueError, TypeError):
            raise ProviderFailure("invalid_output", audit={"calls": audit}) from None

    async def _generate(self, messages: tuple[LLMMessage, ...], audit: list[dict]) -> LLMResult:
        started = datetime.now(UTC)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.limits.timeout_seconds

        def require_time(until=deadline):
            if loop.time() >= until:
                raise TimeoutError
        sources: list[Source] = []
        hits: list[SearchHit] = []
        opportunities: list[Opportunity] = []
        limitations = [
            "Copertura limitata alle fonti consultate; "
            "query interne del motore non sempre osservabili.",
            "Stati e pertinenza sono interpretazioni LLM da verificare sulle evidenze, "
            "non esiti del Rule Engine.",
        ]
        async with asyncio.timeout_at(deadline):
            profile, meta = await self.provider.profile(messages)
            audit.append(meta | {"phase": "profile"})
            require_time()
            user_messages = {m.message_id: m.content for m in messages if m.role == "user"}
            for index, fact in enumerate(profile.facts):
                validation_error = None
                if fact.message_id not in user_messages:
                    validation_error = "unknown_user_message"
                elif fact.quote not in user_messages[fact.message_id]:
                    validation_error = "quote_not_literal"
                # Declared values must be literal, not a model's normalized guess.
                elif fact.nature == "USER_DECLARED" and fact.value not in fact.quote:
                    validation_error = "declared_value_not_literal"
                if validation_error:
                    # Only fixed codes, bounded schema field and index; no fact text/quote.
                    audit[-1].update(
                        validation_stage="profile_provenance",
                        validation_error_code=validation_error,
                        validation_field=fact.field,
                        validation_fact_index=index,
                    )
                    raise ProviderFailure("invalid_output", meta.get("request_id"))
            declared: dict[str, set[str]] = {}
            for fact in profile.facts:
                if fact.nature == "USER_DECLARED":
                    declared.setdefault(fact.field, set()).add(fact.value)
            confirmed = {field for field, values in declared.items() if len(values) == 1}
            missing = [q for f, q in MISSING.items() if f not in confirmed]
            status = "NEEDS_INFORMATION" if missing else "COMPLETED"
            if not missing:
                # Reserve time to persist a useful partial result before the chat deadline.
                try:
                    phase_deadline = deadline - 2
                    require_time(phase_deadline)
                    async with asyncio.timeout_at(phase_deadline):
                        hits, meta = await self.provider.discover(profile, self.limits)
                        audit.append(meta | {"phase": "discovery"})
                        require_time(phase_deadline)
                        hits = hits[: self.limits.results]
                        for hit in hits[: self.limits.sources]:
                            require_time(phase_deadline)
                            read_started = loop.time()
                            source = await self.reader.read(
                                hit, f"s{len(sources) + 1}", self.limits
                            )
                            # Bounded metadata survives a later report rejection. No
                            # URL/query/title/quote or source text enters this audit.
                            audit.append({
                                "phase": "source_acquisition",
                                "source_index": len(sources),
                                "duration_ms": int((loop.time() - read_started) * 1000),
                                "source_status": source.status,
                                "http_status": source.http_status,
                                "text_characters": sum(len(p.text) for p in source.passages),
                            })
                            require_time(phase_deadline)
                            remaining = self.limits.text_characters - sum(
                                len(p.text) for s in sources for p in s.passages
                            )
                            passages = []
                            for p in source.passages:
                                if remaining <= 0:
                                    break
                                passages.append(p.model_copy(update={"text": p.text[:remaining]}))
                                remaining -= len(passages[-1].text)
                            if passages != source.passages:
                                source = source.model_copy(
                                    update={
                                        "passages": passages,
                                        "status": "PARTIAL",
                                        "limitation": "Limite complessivo di testo raggiunto.",
                                    }
                                )
                            sources.append(source)
                            audit[-1]["retained_text_characters"] = sum(
                                len(p.text) for p in source.passages
                            )
                        readable = [s for s in sources if s.passages]
                        if hits and not readable:
                            raise ProviderFailure("incomplete_output")
                        if readable:
                            require_time(phase_deadline)
                            comparison, meta = await self.provider.compare(profile, sources)
                            audit.append(meta | {"phase": "comparison"})
                            require_time(phase_deadline)
                            opportunities = comparison.opportunities
                            if meta.get("research_as_of"):
                                limitations.append(
                                    "Data di riferimento del confronto: " + meta["research_as_of"]
                                )
                            if meta.get("semantic_incomplete"):
                                status = "PARTIAL"
                                limitations.append(
                                    "Requisiti dei beneficiari non verificati integralmente."
                                )
                            if meta.get("catalog_omitted", 0):
                                status = "PARTIAL"
                                limitations.append(
                                    "Catalogo evidenze incompleto: alcuni estratti non sono "
                                    "rappresentabili entro i limiti di contesto/payload."
                                )
                except (TimeoutError, ProviderFailure) as error:
                    failure_audit = (
                        error.audit if isinstance(error, ProviderFailure) else
                        error.__cause__.audit if isinstance(error.__cause__, ProviderCancelled)
                        else None
                    )
                    if not any(s.passages for s in sources):
                        raise ProviderFailure(
                            "timeout" if isinstance(error, TimeoutError) else error.code,
                            audit=failure_audit,
                        ) from None
                    if failure_audit:
                        audit.append(failure_audit)
                    status = "PARTIAL"
                    limitations.append(
                        "Confronto non completato: sono disponibili solo le fonti acquisite."
                    )
                if len(hits) > len(sources) or any(s.status != "READ" for s in sources):
                    status = "PARTIAL"
                if not hits:
                    limitations.append(
                        "Nessun risultato nelle fonti consultate: "
                        "non prova l’assenza di opportunità."
                    )
        require_time()
        validation_started = loop.time()
        try:
            report = ResearchReport(
                status=status,
                profile=profile,
                profile_hash=sha256(profile.model_dump_json().encode()).hexdigest(),
                started_at=started,
                finished_at=datetime.now(UTC),
                missing_information=missing,
                hits=hits,
                sources=sources,
                opportunities=opportunities,
                limitations=limitations,
            )
        except ValidationError as error:
            audit.append({
                "phase": "report_validation",
                "validation_error_code": report_validation_code(error),
                "duration_ms": int((loop.time() - validation_started) * 1000),
                "http_requests": 0,
            })
            raise ProviderFailure("invalid_output") from None
        content = (
            (
                "Per cercare opportunità pertinenti, servono queste informazioni:\n"
                + "\n".join(missing)
            )
            if missing
            else (
                "Ricerca documentata salvata. "
                + (
                    "Risultato parziale: consulta fonti e limiti."
                    if status == "PARTIAL"
                    else "Consulta il report e verifica le evidenze prima di procedere."
                )
            )
        )
        require_time()
        return LLMResult(
            content,
            self.provider.model,
            provider_audit={"calls": audit},
            research_report=json.loads(report.model_dump_json()),
            research_audit={
                "prompt_version": PROMPT,
                "calls": audit,
                "limits": self.limits.__dict__,
            },
        )
