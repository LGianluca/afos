# Pre-Eligibility Evaluation v0

## Contratto

```python
evaluate_pre_eligibility_case(
    snapshot: PreEligibilityCaseSnapshot,
    executable_rule_pack: ExecutableRulePack,
) -> PreEligibilityEvaluationOutcome
```

Il chiamante seleziona l'`ExecutableRulePack`. Il coordinatore è un boundary puro e
deterministico: non seleziona una release attiva e non consulta servizi esterni.

## Trust boundary e preflight

I due input sono non fidati anche se già istanziati. Sono ammessi soltanto i tipi
pubblici esatti e ciascuno attraversa un round-trip JSON separato. Subclass, proxy,
artifact legacy, `model_construct` incoerenti e serializzazione ostile bloccano.

Il coordinatore verifica:

- pack ID/versione e `draft_pack_semantic_sha256`;
- integrità degli hash incorporati nel pack;
- regole uniche, APPROVED, VALIDATED ed eseguibili;
- periodo uniforme, uguale alla snapshot e contenente `as_of`;
- catalogo ricostruito da requirement e `PredicateApplicability`, con tipo e ruolo;
- corrispondenza esatta con `expected_fact_catalog`;
- coerenza di FactSet, path presenti/mancanti ed EvaluationContext.

`Operator.EXISTS` blocca perché non dichiara un tipo ricostruibile. Cataloghi copiati
negli artifact non sostituiscono la ricostruzione dalle regole.

## Runtime e fail-closed

Dopo i preflight viene chiamato esattamente una volta il solo boundary pubblico
`evaluate_executable_rule_pack(pack, facts, context)`. Un preflight fallito comporta
zero chiamate. Outcome e report runtime vengono rivalidati e confrontati con pack,
FactSet, context, regole e aggregato. Runtime `BLOCKED`, eccezioni o mismatch non
producono artifact parziali.

I finding sono enum chiusi, statici, bounded, unici e ordinati. Nessun messaggio di
eccezione o dato ricevuto attraversa il boundary.

### Copertura dei campi del RuntimeEvaluationReport

Il coordinatore confronta con snapshot o pack:

- `runtime_contract_version`;
- `release_id`, `release_sha256`;
- `pack_id`, `pack_version`, `measure_id`, `measure_version`;
- `executable_catalog_sha256`, `executable_rule_pack_sha256`;
- `evaluation_id`, `as_of`, `fact_set_sha256`;
- `available_evidence_ids`, ricostruiti globalmente dalle observation della snapshot;
- ogni `evaluated_rules` come terna esatta `rule_id`, `rule_version`,
  `executable_rule_sha256`;
- `aggregate_result.evaluated_rule_ids` e `aggregate_result.total_rules`.

Il modello pubblico `RuntimeEvaluationReport` verifica autonomamente:

- il literal `schema_version` e le forme dei campi;
- unicità e ordine canonico di evidence e identità delle regole;
- corrispondenza fra identità valutate e `rule_results`;
- context ed evidence usate dai risultati;
- coerenza dell'`aggregate_result` con i risultati;
- `runtime_evaluation_report_sha256` sulla proiezione completa.

Il coordinatore affida al runtime boundary deterministico la produzione semantica dei
`rule_results` e dell'aggregato, inclusi stati, reason code, conteggi e liste di
classificazione. Li rivalida tramite il modello pubblico ma non richiama direttamente
`evaluate_rule` o `aggregate_results` e non riesegue il Rule Engine.

## Output e hash

`PreEligibilityEvaluation` conserva identità del caso, pack e provenance, digest di
snapshot/release/pack/runtime, tempi espliciti, report runtime, aggregate state,
conteggio e ID delle regole, fact mancanti e digest finale. `RuleResult` e
`AggregateResult` esistono soltanto nel report runtime.

Il digest usa canonical JSON AFOS e envelope `afos.sha256/v0` con artifact type
`pre-eligibility-evaluation`. La proiezione è esplicita e non include il report completo,
ma il suo digest validato.

## Integrità, non autenticità

Il coordinatore rileva incoerenze fra snapshot, pack e runtime ricevuti. Gli hash non
sono firme: non provano origine da un registry autorizzato e non impediscono a chi
sostituisce simultaneamente tutti gli input di ricalcolare digest non firmati.

## Handoff

Il futuro Dossier AFOS di Pre-Ammissibilità userà l'artifact come input decisionale
tracciabile. Prima dell'esposizione esterna serviranno registry, selezione/attivazione
della release, autorizzazione tenant-scoped e revisione umana.
# Collegamento al dossier

Una evaluation `COMPLETED` può essere trasformata, senza nuova decisione o
reinterpretazione delle regole, nel Dossier di Pre-Ammissibilità descritto in
[`pre-eligibility-dossier-v0.md`](pre-eligibility-dossier-v0.md). Il boundary del dossier
rivalida gli artifact, verifica il cross-binding e ripete una sola volta questo coordinatore
pubblico; l'outcome fornito deve coincidere integralmente con il replay.

## Measure binding v0

Prima del runtime il coordinatore richiede uguaglianza esatta di `measure_id` e
`measure_version` fra snapshot ed executable pack. Un mismatch produce
`CASE_MEASURE_BINDING_MISMATCH` e zero chiamate runtime. L'evaluation propaga i valori
dallo snapshot coerente, li include nella propria proiezione hash esplicita e li
confronta con il runtime report rivalidato.
