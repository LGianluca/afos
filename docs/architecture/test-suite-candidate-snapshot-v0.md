# Test Suite Contract & Candidate Snapshot v0

## Scopo

Questo contratto trasforma una `DraftRulePackValidation` strutturalmente valida e gli
artifact locali corrispondenti in una `PublicationCandidate` immutabile nello stato di
boundary `READY_FOR_TEST`.

Il candidato non è approvato, pubblicato o eseguibile. Conserva esclusivamente regole
`DRAFT / UNVALIDATED` e prepara una snapshot verificabile per il
[`Deterministic Test Runner v0`](deterministic-test-runner-v0.md).

Il boundary non usa rete, database, LLM, clock implicito o input come codice. Non chiama
`evaluate_rule` o `aggregate_results`.

## Suite editoriali

Sono supportati due documenti YAML versionati:

- `afos.rule-test-suite/v0`;
- `afos.aggregate-test-suite/v0`.

Ogni suite contiene da 1 a 64 casi. Il candidato contiene al massimo 1.000 casi, almeno
una rule suite e zero o più aggregate suite. `suite_id` e `test_case_id` condividono un
namespace pack-level univoco.

I documenti vengono parsati esclusivamente tramite il `RestrictedSafeLoader` esistente.
I DTO sono strict, frozen ed extra-forbid e convertono esplicitamente verso:

- `EvaluationContext`;
- `FactSet`, `Fact`, `Observation` ed `EvidenceRef`;
- typed value string, boolean, integer, Decimal e date;
- `RuleResult` e `AggregateResult` attesi.

Non esistono adapter generici, espressioni, callback, template, import dinamici o loader
YAML alternativi.

## Tempo editoriale

I timestamp editoriali restano stringhe e accettano soltanto
`YYYY-MM-DDTHH:MM:SSZ`. Sono vietati datetime Python diretti, offset, frazioni,
whitespace e normalizzazioni. La conversione a datetime UTC avviene soltanto in
`to_engine()`.

## Coerenza degli expected result

Un rule case richiede identità e versione target esatte. Context ed expected devono
avere gli stessi `evaluation_id` e `as_of`; severity, operand expected e riferimenti
normativi devono coincidere con la regola. Tutti gli evidence ID citati devono esistere
nelle observation del caso, dove gli ID sono globalmente unici.

Un aggregate case richiede `total_rules` ed `evaluated_rule_ids` uguali all'intera
snapshot delle regole. I modelli pubblici `RuleResult` e `AggregateResult` validano
inoltre tutte le proprie invarianti.

Questa fase non stabilisce che i facts producano il risultato atteso: l'esecuzione è
rinviata al runner.

## Rivalidazione degli input

Le istanze Pydantic ricevute sono non fidate. Ogni boundary esegue un vero round-trip:

```python
ValidatedModel.model_validate_json(supplied.model_dump_json())
```

Un errore di serializzazione o validazione produce un report `BLOCKED`. La sola
`model_validate(existing_instance)` non è una rivalidazione sufficiente. Anche i
modelli nuovi impostano `revalidate_instances="always"`. `model_copy(update=...)` non
è usato come validazione.

## Snapshot dei documenti

L'helper pubblico carica `manifest.yaml`, tutti i rule file e tutti i test file
dichiarati. Ogni chiamata valida autonomamente la root tramite le API del Draft
Boundary.

`prepare_candidate` non si fida dei `LoadedEditorialDocument`: valida nuovamente i
path, richiede byte, ricomputa SHA-256 dal contenuto e confronta il digest con oggetto,
manifest, draft report e compiled rule. Duplicati, extra, mancanti e collisioni
case-insensitive bloccano. Applica inoltre in modo autonomo i limiti per singolo
manifest, regola e test vector, per dimensione complessiva del pack e numero di file,
prima di qualsiasi parsing. I limiti di profondità e nodi YAML restano applicati dal
parser ristretto. Manifest e regole vengono riletti per legare gli esatti byte, ma non
vengono parsati da un secondo validator.

## Readiness

Prima di produrre il candidato il boundary verifica:

1. coerenza reale della `DraftRulePackValidation`;
2. report strutturalmente valido, manifest e pack semantic hash;
3. pack non vuoto e corrispondenza dichiarazioni/compiled rules;
4. regole uniche, `DRAFT / UNVALIDATED`, non eseguibili;
5. source e semantic hash ricomputati;
6. fonti `VERIFIED`, complete e senza `PENDING`;
7. `official_uri`, content hash e `retrieved_at` presenti;
8. interpretazioni `APPROVED` con review indipendente e decision record;
9. catena fonte → interpretazione → regola completa e non ambigua;
10. expected source hash di rule e test completi;
11. caricamento e parsing di tutti e soli i test dichiarati;
12. almeno una rule suite, target esatti ed expected coerenti;
13. unicità di suite, casi e test-case semantic hash.

Gli unici warning draft risolvibili sono:

- `PUBLICATION_GATE_NOT_EVALUATED`;
- `TEST_VECTOR_CONTENT_NOT_EVALUATED`, dopo inclusione verificata di tutti i test.

Ogni altro warning blocca, inclusi warning futuri sconosciuti.

## Canonicalizzazione e hash

Tutti i digest sono SHA-256 lowercase. Gli hash semantici riusano
`canonicalize_semantic_projection` e un envelope con `hash_contract`, artifact type,
schema version e payload.

Sono definiti soltanto:

- source hash dei byte test;
- suite semantic hash;
- test-case semantic hash;
- artifact-set hash;
- candidate hash.

Prima si rilevano duplicati, poi si ordinano le collezioni set-like:

- casi per `test_case_id`;
- facts per path;
- observations per evidence ID;
- riferimenti normativi per chiave completa;
- evidence ID, regole, artifact e suite per chiavi stabili.

L'ordine dei valori expected dell'operatore `in` resta significativo.

Il test-case semantic hash usato per la deduplica esclude suite ID, test case ID,
`evaluation_context.evaluation_id`, `expected_result.evaluation_id`, path, source hash e
metadata candidato. I tre ID esclusi sono identificatori di correlazione e il modello
richiede che siano uguali. Il payload conserva kind, pack, target eventuale e tutti gli
altri campi di context, facts ed expected, quindi rileva copie rinominate o spostate.

Il suite semantic hash e la suite inclusa nella candidate snapshot continuano invece a
includere integralmente suite ID, test case ID ed entrambi gli evaluation ID. I due hash
hanno quindi scopi distinti: identità completa della suite e deduplica semantica del
singolo caso.

Permutare casi nel file cambia source hash, artifact-set hash e candidate hash, perché
la snapshot lega anche gli esatti byte. Suite semantic hash e test-case semantic hash
restano invariati.

Il candidate hash include candidate ID, timestamp e autore: rappresenta l'intero record
immutabile, non soltanto il contenuto normativo.

## Candidato e report

`PublicationCandidate` contiene schema/contract version, stato `READY_FOR_TEST`,
metadata espliciti, pack identity, `measure_id`, `measure_version`, draft pack hash,
artifact-set hash, snapshot di regole e suite e candidate hash. Identità e versione
della misura partecipano al candidate hash. Il modello è strict, frozen, non vuoto,
ordinato, bounded e completamente hash-bound.

Le invarianti cross-pack e cross-target sono applicate sia dalla preparation sia dal
modello pubblico tramite la stessa funzione pura: suite e candidato devono condividere
pack e versione; ogni target ed expected rule deve riferire una rule snapshot esatta;
context, expected, evidence, operand, severity e riferimenti normativi devono essere
coerenti; gli aggregate expected devono coprire tutte e sole le regole candidate. Ogni
rule snapshot deve inoltre appartenere al `measure_id` del candidato.

`CandidatePreparationReport` contiene reason code chiusi, messaggi statici, contatori e
massimo 1.000 finding in ordine deterministico. Non include raw YAML, facts, valori,
path assoluti, stack trace, messaggi di eccezione o input malevoli.

`CandidatePreparationOutcome` applica:

```text
READY   ⇔ candidate presente e zero errori
BLOCKED ⇔ candidate assente e almeno un errore
```

Un report `READY` richiede candidate ID, pack ID e pack version. L'outcome richiede che
tutti e tre coincidano con il candidato.

## Runner implementato e incrementi successivi

La PR #2C implementa il runner deterministico separato: rivalida il candidato, crea
copie temporanee realmente validate senza `model_copy(update=...)`, chiama
`evaluate_rule` e `aggregate_results`, calcola direct/execution coverage e produce un
test report hash-bound. Predicate applicability con lo stesso fact path del requisito
blocca fail-closed; non viene introdotto un solver generale same-path.

La PR #2D introdurrà approval legata almeno a candidate hash, test report hash e
publication policy version, lifecycle, release ed `ExecutableRulePack`.
