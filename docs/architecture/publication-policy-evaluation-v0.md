# Publication Policy Evaluation v0

> Il downstream governed e' ADR-022. Il requisito fisso dei due ruoli citato in
> questo documento appartiene esclusivamente al legacy approval v0.

## Scopo e confini

`evaluate_publication_policy(candidate, test_report, policy, *, evaluation_id,
evaluated_at, evaluated_by)` verifica deterministicamente condizioni editoriali
minime. Non pubblica, non approva, non crea regole eseguibili, non modifica lifecycle e
non usa filesystem, rete, database, LLM, clock, random o side effect.

Gli input sono una `PublicationCandidate`, un `TestRunReport`, una
`PublicationPolicyV0` e metadata espliciti. `evaluated_at` accetta esclusivamente
`YYYY-MM-DDTHH:MM:SSZ`; ID e attore sono identificatori sanitizzabili.

## State machine

```text
COMPLETED ⇔ evaluation presente e zero blocking finding
BLOCKED   ⇔ evaluation assente e almeno un blocking finding

SATISFIED     ⇔ zero violation
NOT_SATISFIED ⇔ almeno una violation
```

Il mancato raggiungimento di una soglia è una valutazione completata. Input non
validabile, relazione strutturale incoerente, contratto non supportato o scope errato
bloccano e non producono risultati parziali.

## Rivalidazione e contratti

Candidate, report e policy sono dati non fidati. Il boundary applica, separatamente:

```python
PublicationCandidate.model_validate_json(candidate.model_dump_json())
TestRunReport.model_validate_json(test_report.model_dump_json())
PublicationPolicyV0.model_validate_json(policy.model_dump_json())
```

Accessi ostili, oggetti estranei, errori di property o serializzazione ed eccezioni
inattese vengono convertiti in finding statici. Non vengono esposti messaggi grezzi.
Il v0 supporta i contratti candidate snapshot, deterministic runner e Rule Engine v0;
una policy che dichiara versioni diverse è `CONTRACT_VERSION_UNSUPPORTED`.

## Contratto della policy e scope

`PublicationPolicyV0` è strict, frozen, extra-forbid, versionata e hash-bound. Contiene
ID/versione SemVer, versioni dei tre contratti, requisito obbligatorio di report
`PASSED`, soglie coverage in basis point interi, minimi di casi, stati e reason code
diretti e aggregate richiesti e scope opzionale di pack e misura.

Le tuple set-like sono bounded, uniche e ordinate per valore enum. Non sono ammessi
float, callback, espressioni, template, codice o DSL. Le stringhe non blank vengono
conservate senza normalizzazione. Una versione target richiede il relativo ID. Ogni
target presente deve coincidere esattamente con il candidato; altrimenti l'outcome è
`BLOCKED / POLICY_SCOPE_MISMATCH`.

## Cross-binding candidato e report

Prima della policy vengono confrontati esattamente candidate ID e hash, pack ID e
versione, measure ID e versione e versioni di contratto. Il catalogo atteso è sempre
ricostruito dal candidato:

- regole ordinate per rule ID/versione, senza mancanti o extra;
- suite ordinate per kind/ID, con kind e suite semantic hash esatti;
- casi ordinati per test case ID, con semantic hash esatto;
- nessun duplicato, mancante o extra.

Qualunque divergenza è strutturale e produce `CANDIDATE_REPORT_IDENTITY_MISMATCH` o
`CANDIDATE_REPORT_CATALOG_MISMATCH`. Il valutatore non riesegue i casi.

## Evidence snapshot

La snapshot immutabile conserva identità e digest di candidato e report, pack e misura,
status del report, direct ed execution coverage, numero di casi aggregate e una entry
per ogni regola. Ogni entry contiene ID/versione, numero di casi diretti e stati/reason
code osservati direttamente. Conserva inoltre stati e reason code aggregate osservati.

Stati e reason code diretti sono ricostruiti esclusivamente da
`test_report.rule_case_results[].actual_result`; l'unione di `RuleCoverage` non viene
usata. Coverage e presenza di evidenze sono ricontrollate rispetto ai contatori. La
snapshot non contiene facts, valori osservati, evidenze documentali, path o YAML.

## Condizioni e violazioni

La policy controlla senza scoring o tolleranze:

1. report `PASSED`;
2. direct coverage minima;
3. execution coverage minima;
4. casi diretti minimi per ogni regola;
5. tutti gli stati diretti richiesti per ogni regola;
6. tutti i direct reason code richiesti per ogni regola;
7. casi aggregate minimi;
8. tutti gli aggregate state richiesti;
9. tutti gli aggregate reason code richiesti.

Le violation hanno enum chiusi e messaggi statici. Quelle per regola usano soltanto il
`rule_id` validato come subject. Sono deduplicate, bounded e ordinate per reason code e
subject ID. Il modello della valutazione le ricalcola dalla policy e dalla snapshot e
ricostruisce la decisione; combinazioni contraddittorie vengono rifiutate anche con hash
formalmente ricalcolato.

## Blocking finding

I reason code bloccanti v0 coprono input candidate/report/policy incoerenti, metadata
invalidi, contratti non supportati, mismatch di identità o catalogo, scope errato ed
errore di costruzione della valutazione. Finding e messaggi sono statici, sanitizzati,
deduplicati, bounded e ordinati. Un outcome bloccato non contiene una valutazione.

## Hash e determinismo

La policy usa l'envelope `afos.sha256/v0`, artifact type `publication-policy` e schema
`afos.publication-policy/v0`. La valutazione usa lo stesso hash contract, artifact type
`publication-policy-evaluation` e schema `afos.publication-policy-evaluation/v0`.

Le proiezioni sono esplicite e serializzate con il JSON canonico UTF-8 esistente. Ogni
modello pubblico ricalcola il digest con confronto constant-time. La valutazione lega
versioni, decisione, metadata, candidato, report, pack/misura, policy completa e digest,
snapshot e violazioni. L'unico campo escluso è il digest dell'artifact stesso.

Regole, suite, casi, enum, evidence, violation e finding sono ordinati per chiavi
stabili. Non si usa l'ordine di mapping o set Python e non si usa concorrenza.

## Sicurezza e handoff

Il valutatore non importa o interpreta contenuti editoriali, non accede agli artifact,
non chiama `evaluate_rule` o `aggregate_results`, non usa `eval`/`exec` e non espone
dati documentali. Non produce approvazioni, firme, release hash o
`ExecutableRulePack`.

L'[Human Approval Record v0](human-approval-record-v0.md) consuma
`candidate_sha256`, `test_report_sha256`, `policy_sha256` e
`policy_evaluation_sha256`, riproduce questa valutazione e registra separatamente la
decisione dei due ruoli umani. Anche un approval record `APPROVED` non pubblica né
rilascia il Rule Pack.
