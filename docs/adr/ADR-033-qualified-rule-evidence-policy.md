# ADR-033 — Qualified Rule Evidence Policy v0

## Stato

Accepted

## Contesto

`EvidenceRef` descrive già tipo di fonte e metodo di estrazione, ma ogni evidenza
strutturalmente valida poteva sostenere qualsiasi regola. Questo non consente di
esprimere requisiti normativi come “solo dato di registro importato” o “documento
verificato da una persona” e rischia di far dipendere l'esito da provenienze non
appropriate pur restando tecnicamente valide.

Il requisito riguarda sia l'applicabilità sia il predicato principale. Le due fasi
possono richiedere provenienze diverse e devono rimanere tracciabili separatamente.

## Decisione

Introduciamo due allowlist opzionali sulla `Rule`:
`applicability_evidence_policy` e `requirement_evidence_policy`. Ogni elemento ammesso
è una coppia esatta `(source_type, extraction_method)`; non adottiamo liste indipendenti
che produrrebbero combinazioni cartesiane implicite.

La policy è non vuota, senza duplicati e canonicalizzata per coppia. Si applica a tutte
le osservazioni attive del fatto. La presenza di una sola osservazione non ammessa
produce `UNKNOWN / EVIDENCE_NOT_QUALIFIED`, conserva tutti gli evidence ID esaminati e
precede null, conflitto e type mismatch. Un fatto mancante conserva la reason legacy.

Le posizioni applicability e requirement sono indipendenti. Una policy di
applicabilità è invalida con applicability `always`.

La policy entra in tutte le proiezioni semantiche e di release. I campi assenti sono
omessi per preservare byte preimage e hash legacy. La promozione usa una ricostruzione
completa della `Rule` e verifica la parità di ogni campo salvo la transizione prevista
`DRAFT / UNVALIDATED` verso `APPROVED / VALIDATED`.

## Conseguenze

- L'idoneità della provenienza diventa decisionale, deterministica e auditabile.
- Cambiare una coppia o spostare una policy tra le due fasi cambia gli hash derivati e
  richiede il normale ciclo di governance della regola.
- I Rule Pack privi di policy mantengono comportamento, serializzazione e hash.
- Evidenze miste non vengono filtrate o selezionate: il risultato è fail-closed.
- Non vengono introdotti punteggi, ranking, fallback, quorum o risoluzione conflitti.
- Le combinazioni strutturalmente impossibili per `EvidenceRef` restano inutilizzabili;
  la policy non amplia il dominio delle evidenze valide.
