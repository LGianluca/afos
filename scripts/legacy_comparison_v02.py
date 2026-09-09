"""Frozen v0.2 comparison for explicit offline historical replay only."""
from datetime import UTC, datetime

from app.services.opportunity_research import Comparison, Profile, Source


class LegacyComparison:
    async def compare(self, profile: Profile, sources: list[Source]):
        return await self._structured(
            Comparison,
            "Confronta al massimo tre opportunità SOLO dalle fonti acquisite. Ogni fatto "
            "sostanziale, compresi nome misura/ente/territorio/date/beneficiari/spese/importi/"
            "condizioni, è una claim con source_id, anchor e quote letterale. Distingui "
            "SOURCE_FACT, INFERENCE di pertinenza e UNVERIFIED. Indica informazioni mancanti "
            "in questions. Non inventare esiti deterministici. OPEN richiede fonte ufficiale "
            "con condizioni temporali attuali, considerati proroghe, sospensioni, esaurimento. "
            "OFFICIALLY_ANNOUNCED richiede annuncio esplicito di futura apertura della misura, "
            "non generici programmi o ricorrenze. CLOSED richiede evidenza ufficiale. "
            "Per questi tre stati aggiungi claim temporal_status con evidenza ufficiale. "
            "Senza prova usa UNKNOWN; contraddizioni non risolte CONFLICT con entrambe le "
            "evidenze. Date riferite a Europe/Rome. Se non emergono opportunità pertinenti "
            "restituisci lista vuota: non prova assenza assoluta di opportunità. "
            "Ogni evidence copia source_id dalla Source e anchor dal suo Passage; quote "
            "è un sottotesto contiguo esatto del text di quel Passage, senza normalizzare "
            "spazi, accenti o punteggiatura. Usa solo Source con status READ o PARTIAL. "
            "SOURCE_FACT e INFERENCE richiedono evidence; UNVERIFIED può avere evidence "
            "vuota, ma eventuali riferimenti devono comunque essere validi. Per OPEN, "
            "OFFICIALLY_ANNOUNCED e CLOSED la claim temporal_status deve avere nature "
            "SOURCE_FACT ed evidence da una Source con official_basis non vuoto. "
            "CONFLICT richiede almeno due triple distinte (source_id, anchor, quote) "
            "nelle claim temporal_status, oltre a una contraddizione realmente supportata: "
            "due riferimenti da soli non provano semanticamente un conflitto.",
            {
                "profile": profile.model_dump(),
                "sources": [s.model_dump(mode="json") for s in sources],
                "as_of": datetime.now(UTC).isoformat(),
            },
        )
