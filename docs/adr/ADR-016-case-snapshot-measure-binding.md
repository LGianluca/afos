# ADR-016 — Case Snapshot Measure Binding v0

- Stato: Accepted
- Data: 2026-08-02

## Contesto

La `PreEligibilityCaseSnapshot` conserva identità e semantic hash del Rule Pack, ma
non l'identità normativa della misura. `pack_id` e `pack_version` non sono
equivalenti a `measure_id` e `measure_version`; le versioni hanno semantica e formato
distinti. Senza un binding esplicito, lo snapshot non può alimentare autonomamente
una futura richiesta di risoluzione al Release Registry.

## Decisione

Lo snapshot v0 acquisisce `measure_id` e `measure_version` obbligatori. Entrambi
provengono esclusivamente da `DraftRulePackValidation.manifest` dopo il round-trip
JSON dell'artifact. L'intake non espone questi campi e continua a rifiutarli come
extra. Non esistono default, fallback, valori `PENDING` o derivazioni da pack ID e
versione.

`measure_id` deve coincidere con quello di ogni compiled rule rivalidata.
`measure_version` resta metadata esclusivo del manifest e non viene aggiunto alle
compiled rule. Il manifest e i nuovi campi downstream accettano al massimo 100
caratteri; il testo non blank viene preservato senza normalizzazione.

I campi entrano in `case_snapshot_sha256`, sono propagati nella
`PreEligibilityEvaluation` e inclusi nel relativo hash. L'evaluation li confronta
con `ExecutableRulePack` prima del runtime e con il runtime report dopo la chiamata.
Il dossier richiede uguaglianza lungo snapshot, pack, evaluation e runtime report;
il workflow outcome confronta autonomamente evaluation e dossier.

Un mismatch snapshot–pack produce `CASE_MEASURE_BINDING_MISMATCH` e ferma il
runtime. Nessun percorso bloccato conserva artifact parziali.

## Compatibilità e hash

Schema e contract restano `/v0`. La modifica è intenzionalmente breaking: artifact
legacy privi di uno o entrambi i campi sono rifiutati. Cambiano soltanto
`case_snapshot_sha256` e, transitivamente, evaluation hash, dossier identity, dossier
hash e rappresentazioni che li includono.

Semantic hash draft, release, executable pack, runtime report e registry restano
invariati. Il Release Registry standalone non riceve snapshot e non viene modificato;
il cross-binding snapshot–registry appartiene al successivo coordinatore
registry-backed.

## Conseguenze

La misura diventa provenance decisionale esplicita senza ampliare l'autorità
dell'intake. Gli hash provano integrità e binding, non autenticità; il registry resta
un futuro input server-controlled.
