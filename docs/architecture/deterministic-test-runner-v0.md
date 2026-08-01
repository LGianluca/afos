# Deterministic Test Runner v0

## Scopo e confini

`run_candidate_tests(candidate, *, run_id, executed_at, executed_by)` esegue i test di
una `PublicationCandidate` `READY_FOR_TEST`. È una funzione pura: non legge artifact,
non usa rete, database, LLM, clock, random o variabili d'ambiente e non produce azioni
esterne. Il contenuto candidato è dato non fidato, mai istruzione.

Gli input metadata sono obbligatori. `run_id` ed `executed_by` sono identificatori
chiusi; `executed_at` accetta soltanto `YYYY-MM-DDTHH:MM:SSZ`. L'output è sempre un
`TestRunOutcome`:

```text
COMPLETED ⇔ test_report presente e zero blocking finding
BLOCKED   ⇔ test_report assente e almeno un blocking finding
```

Un report completato è `PASSED` quando tutti i casi sono `PASSED`, altrimenti è
`FAILED`. Nessuno stato rappresenta pubblicabilità.

## Rivalidazione e preflight

Il runner esegue esattamente:

```python
PublicationCandidate.model_validate_json(candidate.model_dump_json())
```

Il round-trip riesegue hash candidato/artifact/suite/casi, ordinamento, unicità,
identità pack/misura e invarianti cross-target. Errori di serializzazione o validazione
producono `INPUT_CANDIDATE_INCOHERENT`. Uno stato diverso da `READY_FOR_TEST` produce
`CANDIDATE_NOT_READY`.

Prima di qualsiasi caso, ogni regola viene controllata. Una
`PredicateApplicability` con `applicability.fact_path == rule.fact_path` produce
`SAME_PATH_APPLICABILITY_UNSUPPORTED` e blocca l'intero run.

Il runner accetta al massimo 100 regole (`MAX_RUNNER_RULES`), in coerenza con il limite
predefinito del Draft Boundary. Il controllo avviene subito dopo la rivalidazione e
prima di preflight, conversione o esecuzione. Un candidato valido creato tramite
`LoaderLimits(max_rules > 100)` viene quindi bloccato esplicitamente con
`CANDIDATE_RULE_LIMIT_EXCEEDED`, non con un generico errore di costruzione report.

## Conversione temporanea

Per ogni regola, ordinata per ID e versione:

1. `model_dump(mode="json")` crea un payload in memoria;
2. solo lifecycle e binding diventano `APPROVED / VALIDATED`;
3. `Rule.model_validate_json(...)` ricostruisce la copia;
4. il runner verifica ID, versione, contenuto ripristinato byte-semantico, riferimenti,
   eseguibilità e permanenza `DRAFT / UNVALIDATED` della sorgente.

Qualunque errore produce `TEMPORARY_RULE_CONVERSION_FAILED`. Tutte le copie vengono
preparate prima dell'esecuzione: nessun caso parte se una conversione fallisce. Le copie
non sono serializzate né esposte.

## Esecuzione e confronto

Le suite sono ordinate per kind, suite ID e source file; i casi per `test_case_id`.
Context e facts usano esclusivamente i rispettivi `to_engine()`.

Un rule case seleziona la chiave esatta `(rule_id, rule_version)`, chiama
`evaluate_rule` e confronta tutti i campi pubblici di `RuleResult`. Un aggregate case
converte context/facts una volta, valuta tutte e sole le regole candidate in ordine
ID/versione, conserva i `RuleResult` e chiama `aggregate_results`; il confronto copre
l'intero `AggregateResult`.

Le mismatch field sono enum chiusi, uniche e ordinate. Uguaglianza completa implica
`PASSED` e lista vuota; ogni differenza implica `FAILED` e almeno una field. Un mismatch
non blocca il run. Eccezioni o errori strutturali producono `TEST_EXECUTION_ERROR`, senza
testo dell'eccezione o report parziale.

## Coverage

Per ogni `(rule_id, rule_version)` il report conserva casi diretti e aggregate,
contatori, stati/reason code effettivamente osservati e conteggi passed/failed. Il
summary calcola direct ed execution coverage separatamente:

```text
coverage_basis_points = covered_rule_count * 10000 // total_rules
```

ID ed enum set-like sono unici e lessicograficamente ordinati. Gli aggregate case
contribuiscono soltanto all'execution coverage. Un test fallito contribuisce perché il
motore è stato realmente esercitato. La coverage non è un gate.

## Report, canonicalizzazione e hash

`TestRunReport` è strict, frozen, extra-forbid, bounded e versionato. Include contratti
runner/engine, metadata espliciti, identità candidato/pack/misura, cataloghi identità di
regole/suite/casi, risultati completi, coverage e contatori. Il modello ricostruisce e
verifica status, contatori, completezza dei casi, target, aggregate rule set e coverage.

Il digest usa JSON canonico UTF-8 esistente dentro un envelope:

- `hash_contract = afos.sha256/v0`;
- `artifact_type = deterministic-test-run-report`;
- `schema_version = afos.test-run-report/v0`;
- payload esplicito completo, escluso `test_report_sha256`.

Sono vietati `repr`, `pickle`, `hash()`, float e mapping non canonici. Il modello
ricalcola il digest con confronto constant-time.

## Finding e sicurezza

I reason code bloccanti v0 sono:

- `INPUT_CANDIDATE_INCOHERENT`;
- `RUN_METADATA_INVALID`;
- `CANDIDATE_NOT_READY`;
- `CANDIDATE_RULE_LIMIT_EXCEEDED`;
- `SAME_PATH_APPLICABILITY_UNSUPPORTED`;
- `TEMPORARY_RULE_CONVERSION_FAILED`;
- `TEST_EXECUTION_ERROR`;
- `TEST_REPORT_BUILD_FAILED`.

I messaggi sono statici; subject ID è sanitizzato. Finding duplicati sono rimossi,
ordinati e limitati a 100. Nessun output contiene YAML, facts, documenti, path assoluti,
stack trace, messaggi grezzi, durata macchina o timestamp impliciti.

## Limiti e handoff

Il runner v0 è sequenziale, supporta `AlwaysApplicability` e predicate su fact path
diverso, e non risolve combinazioni same-path. Non approva regole, non crea pack
eseguibili e non applica soglie.

La [Publication Policy Evaluation v0](publication-policy-evaluation-v0.md) usa il report
hash-bound come input, lo confronta con il catalogo ricostruito dal candidato e applica
soglie e condizioni senza rieseguire test. Anche una policy soddisfatta resta distinta
dalla futura review e approval umana della PR #2E.
