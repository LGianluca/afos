# Executable Rule Pack Runtime Evaluation v0

## Scopo

`evaluate_executable_rule_pack(executable_rule_pack, facts, context)` è il boundary
puro che collega per la prima volta:

```text
ExecutableRulePack → evaluate_rule → RuleResult[] → aggregate_results
                   → AggregateResult → RuntimeEvaluationReport
```

Non persiste né autorizza il pack e non seleziona una release attiva.

## Input e trust boundary

Gli input pubblici sono esclusivamente `ExecutableRulePack`, `FactSet` ed
`EvaluationContext`. Ciascuno attraversa separatamente
`Model.model_validate_json(value.model_dump_json())` dentro un boundary fail-closed.
Oggetti estranei, subclass e proxy, accessi ostili, JSON invalido, extra field, hash o
schema incoerenti ed errori inattesi producono un finding statico. Testo di eccezioni,
path, dati cliente e contenuti documentali non vengono restituiti.

Il round-trip verifica le invarianti e tutti i digest già autonomamente validati da
`ExecutableRulePack`. Ciò prova coerenza interna, non autenticità o attivazione.

## Algoritmo

1. Rivalidare separatamente pack, fatti e contesto.
2. Verificare prima di hash ed evaluation i limiti di 1.000 facts, 10.000 observation
   e 10.000 evidence ID.
3. Raccogliere ogni `evidence_id` da tutte le observation; bloccare collisioni globali
   cross-fact; produrre uno snapshot ordinato e univoco e la mappa deterministica
   `fact_path → evidence ID`.
4. Calcolare `fact_set_sha256` sulla proiezione semantica ordinata.
5. Percorrere le entry nell'ordine canonico. Per ciascuna chiamare una sola volta
   `evaluate_rule(entry.rule, facts, context)`.
6. Rivalidare ogni risultato via JSON e verificare evaluation ID, `as_of`, rule
   ID/versione, severity, expected, riferimenti normativi, message ed evidence binding
   al fact path relativo allo stage. Fermarsi al primo errore.
7. Richiedere corrispondenza completa e ordinata tra catalogo e risultati.
8. Eseguire una sola invocazione di orchestrazione di `aggregate_results`; rivalidare
   l'aggregate e confrontarlo con replay puri deterministici sul catalogo completo.
9. Costruire identità delle regole valutate, report e digest; rivalidare nuovamente il
   report via JSON.

Nessun risultato o aggregate parziale viene inserito in un outcome bloccato.

## State machine e reason code

```text
COMPLETED = report presente + zero blocking finding
BLOCKED   = report assente  + almeno un blocking finding
```

I reason code chiusi distinguono input pack, FactSet e context incoerenti; collisione
degli evidence ID; superamento dei limiti del FactSet; errore di evaluation; mismatch
del binding del risultato; errore di aggregazione; mismatch dell'aggregate; errore di
costruzione del report. Ogni code ha un messaggio statico, non blank, bounded e privo
di input o dettagli interni. I finding sono unici e ordinati per code.

## Fact hash ed evidence snapshot

`fact_set_sha256` usa `afos.sha256/v0`, artifact type `fact-set`, schema
`afos.fact-set/v0`, JSON canonico UTF-8 e proiezione esplicita. Facts sono ordinati per
path e observation per evidence ID. Valore tipizzato, provenienza completa,
`observed_at`, `effective_date` e `observation_version` sono hash-relevant; un semplice
riordino non lo è. `observed_at` è convertito in UTC e serializzato con suffisso `Z`,
quindi offset equivalenti rappresentano lo stesso istante. I float sono vietati.

I Decimal sono proiettati direttamente da segno, cifre ed esponente, senza passare da
float o da operazioni dipendenti dalla precisione del context. La forma risultante non
usa notazione scientifica, elimina gli zeri finali e normalizza ogni zero a `0`. La
stessa funzione è usata per valori dei facts e per `observed` ed `expected` nei
`RuleResult`. Gli zeri finali non codificano precisione o scala contabile; un futuro
requisito in tal senso richiederà un campo esplicito e versionato.

Il report conserva soltanto gli evidence ID disponibili, ordinati e univoci. Ogni ID
usato nei tre campi evidence di un `RuleResult` deve appartenere allo snapshot e al
fact path ammesso dallo stage. Il confronto è per uguaglianza esatta con l'intero set,
non per subset: `TEMPORAL` richiede tutti i campi vuoti; `APPLICABILITY` richiede nei
campi applicability e used l'intero set del fact path di applicabilità;
`REQUIREMENT` richiede l'intero set del requisito, unito all'intero set di
applicabilità per una `PredicateApplicability`. `conflicting_evidence_ids` coincide
con l'intero set relativo allo stage soltanto per `CONFLICT`, altrimenti è vuoto.
L'unione è ordinata e deduplicata, incluso quando applicability e requirement usano lo
stesso fact path. Un fact mancante corrisponde a un set vuoto. Facts, observation
complete, documenti, YAML e path non sono copiati nel report.

## Report hash e invarianti

`runtime_evaluation_report_sha256` usa artifact type `runtime-evaluation-report` e
schema `afos.runtime-evaluation-report/v0`. La proiezione esplicita include tutti i
binding release/pack/misura, catalog hash, pack hash, evaluation context, fact hash,
evidence snapshot, identità con executable rule hash, risultati completi e aggregate;
esclude soltanto il proprio digest.

Il report strict, frozen ed extra-forbid contiene da 1 a 100 regole. Identità e
risultati devono essere unici, nello stesso ordine canonico e senza due versioni dello
stesso rule ID. Ogni risultato è legato al contesto e alle evidenze disponibili.
L'aggregate viene ricalcolato autonomamente e il digest verificato con
`hmac.compare_digest`.

La singola chiamata di orchestrazione produce l'aggregate candidato. Seguono replay
puri espliciti: uno nel boundary per classificare un mismatch e altri durante la
costruzione e la rivalidazione autonoma del report. I replay sono intenzionali e i test
contano separatamente chiamata di orchestrazione e chiamate di validazione.

## Fail-closed e limiti

Il runtime non legge clock, filesystem, environment, rete, database o stato globale e
non chiama test runner, policy, approval o release builder. Non implementa tenancy,
autenticazione, autorizzazione, endpoint, UI, OCR, ingestion, LLM, agenti, scoring,
dossier, firme o lifecycle operativo.

I limiti condivisi sono `MAX_RUNTIME_FACTS = 1000`,
`MAX_RUNTIME_OBSERVATIONS = 10000` e `MAX_RUNTIME_EVIDENCE_IDS = 10000`. Il loro
superamento produce `INPUT_FACT_SET_LIMIT_EXCEEDED` prima di hashing, Rule Engine o
aggregazione.

La selezione automatica delle observation in base a `effective_date` resta al
chiamante, come nel Rule Engine v0. Un futuro boundary di persistenza/API dovrà
verificare l'origine attendibile del pack, applicare autorizzazione tenant-scoped,
selezionare la release attiva e conservare report e provenienza senza indebolire questi
contratti.
