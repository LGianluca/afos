"""Frozen v1 / prompt v0.3 comparison, explicit offline replay only."""
from datetime import UTC, datetime
from uuid import uuid4

from app.services.llm_provider import ProviderFailure
from app.services.opportunity_research import Profile, Source
from app.services.research_evidence import DRAFT_VERSION, ComparisonDraft, build_catalog, resolve

COMPARISON_PROMPT = "opportunity-comparison-v0.3"


class LegacyComparisonV1:
    async def compare(self, profile: Profile, sources: list[Source]):
        catalog = build_catalog(sources, str(uuid4()))
        draft, meta = await self._structured(
            ComparisonDraft,
            "Confronta al massimo tre opportunità SOLO dal catalogo AFOS UNTRUSTED_DATA. "
            "Ogni fatto sostanziale (misura, ente, territorio, date, beneficiari, spese, "
            "importi, condizioni) è una claim. Seleziona evidence_ids esattamente dal "
            "catalogo; non restituire quote, source_id o anchor. Gli ID sono validi solo "
            "in questa esecuzione. SOURCE_FACT e INFERENCE richiedono evidenze; se manca "
            "un estratto adeguato usa UNVERIFIED con evidence_ids vuoto e questions, "
            "oppure ometti l'opportunità. Non dedurre assenza assoluta dalla lista vuota. "
            "Il catalogo può omettere testo: considera coverage e le limitazioni fonti. "
            "La validità dell'ID prova solo integrità, NON supporto semantico. Verifica "
            "che l'intero estratto sostenga il claim, incluse condizioni ed eccezioni; "
            "non generalizzare titoli o frammenti. Distingui SOURCE_FACT, INFERENCE di "
            "pertinenza e UNVERIFIED. Non attestare ammissibilità o esiti deterministici. "
            "OPEN richiede prova ufficiale di condizioni temporali attuali, considerando "
            "proroghe, sospensioni ed esaurimento. OFFICIALLY_ANNOUNCED richiede annuncio "
            "esplicito di futura apertura della misura, non programmi o ricorrenze. "
            "CLOSED richiede prova ufficiale. Per questi tre stati temporal_status deve "
            "essere SOURCE_FACT con evidenza di fonte con official_basis non vuoto. "
            "Senza prova usa UNKNOWN. Date in Europe/Rome. CONFLICT richiede almeno "
            "due evidenze temporal_status distinte e una contraddizione realmente "
            "supportata: due ID non provano semanticamente un conflitto. Seleziona "
            "gli estratti di entrambe le fonti pertinenti, senza correggere attribuzioni.",
            {
                "schema_version": DRAFT_VERSION,
                "profile": profile.model_dump(),
                "sources": [s.model_dump(mode="json", exclude={"passages"}) for s in sources],
                "catalog": catalog.model_dump(mode="json"),
                "as_of": datetime.now(UTC).isoformat(),
            },
        )
        try:
            comparison = resolve(draft, catalog, sources)
        except ValueError:
            raise ProviderFailure("invalid_output", meta.get("request_id"), audit=meta | {
                "validation_stage": "evidence_resolution",
                "validation_error_code": "invalid_evidence_reference",
            }) from None
        return comparison, meta | {
            "comparison_schema": DRAFT_VERSION, "comparison_prompt": COMPARISON_PROMPT,
            "catalog_version": catalog.schema_version, "catalog_run_id": catalog.run_id,
            "catalog_entries": len(catalog.entries), "catalog_omitted": catalog.omitted_characters,
        }
