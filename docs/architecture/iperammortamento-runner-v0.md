# Iperammortamento Governed Runner v0

## Scopo

`run_iperammortamento_candidate_snapshot` è il boundary misura-specifico che esegue
l'esatto `PublicationCandidate` serializzato dalla Candidate Snapshot PR42 per
`IT.NAT.IPERAMM2026@0.3.0`. Non ricostruisce il candidate e non osserva il Rule Pack.

Il boundary riceve un `CandidatePreparationOutcome` e cinque input deliberati:

- `expected_candidate_id`;
- `expected_candidate_sha256`;
- `run_id`;
- `executed_at`;
- `executed_by`.

Non esistono default, clock, UUID o metadata impliciti. Il candidate SHA-256 atteso è
un anchor esterno acquisito dall'artifact revisionato, non un valore derivato dal
payload durante l'esecuzione. L'operatore non deve copiare automaticamente
`candidate_sha256` dallo stesso stdin non fidato: l'anchor deve provenire da un
canale di revisione indipendente.

## Rivalidazione PR42

`validate_iperammortamento_candidate_snapshot_outcome` esegue un round-trip Pydantic
strict dell'outcome già costruito e riapplica le invarianti post-costruzione PR42:
preparation `READY`, candidate `READY_FOR_TEST`, identità pack/misura, pack semantic
hash, 36 artifact, 17 regole, 18 suite, 102 casi diretti, 26 aggregate, cataloghi e
manifest raw hash. Non legge filesystem, non carica documenti e non chiama candidate
core o runner.

La baseline accettata include il pin indipendente dell'artifact set
`1ad5625d3e1a7991ebfa11b14aee6dd2ea00a4718289d1cf9969f26d7d2ff75d`. Una
snapshot internamente coerente costruita da artifact diversi viene rifiutata prima
del runner, anche se i digest sono stati ricalcolati correttamente.

I warning draft restano una precondizione verificata dal boundary PR42. Il
`CandidatePreparationReport` non li incorpora. L'anchor esterno identifica l'esatto
candidate revisionato; una root cambiata richiede una nuova generazione e revisione
PR42. PR43 esegue la snapshot serializzata, non lo stato corrente del filesystem.

## Runner e binding

Dopo la rivalidazione, ID e digest del candidate devono coincidere con gli anchor
forniti. Il confronto del digest è constant-time. Soltanto allora il boundary chiama
una volta `run_candidate_tests` con i metadata espliciti.

Il `TestRunOutcome` attraversa un ulteriore round-trip strict. Il successo richiede:

- outcome `COMPLETED` e report `PASSED`;
- 17 regole e 18 suite;
- 128 casi, tutti passati e zero falliti;
- direct ed execution coverage pari a 10.000 basis point;
- candidate ID/hash, pack, misura e versioni identici nel report;
- `run_id`, `executed_at` ed `executed_by` identici agli input deliberati;
- cataloghi di regole, suite, casi e relativi semantic hash identici;
- expected result completi, diretti e aggregate, identici uno-a-uno a quelli del
  candidate per `(kind, suite_id, test_case_id)`;
- execution vector completo identico alla baseline governata;
- `test_report_sha256` rivalidato.

Il report nominale e' fissato nei test con oracle locale indipendente a
`8948b9021c06da459b7ece3109fc1e361007f39bf5ae6efc7382d77685ceeea7`. Il
ricalcolo applicativo resta un controllo d'integrita', non sostituisce il golden pin.
I fingerprint completi dello smoke controllato sono:

- candidate: `f7b0cc2b05db6ebff3609e723d2ab0d6ceccdc423db139125c5ea6caf46c3232`;
- artifact set: `1ad5625d3e1a7991ebfa11b14aee6dd2ea00a4718289d1cf9969f26d7d2ff75d`;
- report: `8948b9021c06da459b7ece3109fc1e361007f39bf5ae6efc7382d77685ceeea7`.
- execution vector:
  `5f0eb10058335a7d9f515a09fde2c2f62a8175743d0237a45fc41dd7a502e904`.

Candidate e report dipendono dai rispettivi metadata espliciti dello smoke
(metadata di costruzione candidate e metadata di run); l'artifact-set hash dipende
soltanto dai byte e dalle proiezioni semantiche degli artifact ed e'
metadata-independent.
L'execution-vector hash e' indipendente da `run_id`, `executed_at` ed `executed_by`.
La sua projection versionata
`afos.iperammortamento-execution-vector/v0`, nel dominio
`iperammortamento-governed-execution-vector`, contiene esclusivamente i model dump
completi di `rule_case_results` e `aggregate_case_results`, ordinati per kind, suite e
caso. I dump aggregate includono integralmente i `rule_results` annidati. Nessun
metadata di run, campo esterno ai result vector o `test_report_sha256` partecipa alla
projection.

### Reason code e ordine dei binding

L'expected-result binding usa il reason code
`EXPECTED_RESULT_BINDING_MISMATCH`. Protegge gli expected result direct e gli
expected result aggregate top-level, inclusi casi mancanti, aggiuntivi, duplicati o
sostituiti. Questo controllo precede l'execution-vector binding e resta il reason code
corretto quando actual ed expected di un direct result vengono modificati insieme.

L'execution-vector binding usa il reason code `EXECUTION_VECTOR_MISMATCH`. Protegge
l'intero execution vector, includendo integralmente direct result, aggregate result e
`rule_results` annidati. Intercetta in particolare modifiche a campi annidati aggregate
che possono restare Pydantic-valid senza influenzare l'esito aggregate top-level. Il
controllo viene valutato dopo l'expected-result binding e prima della costruzione
dell'envelope.

Il fingerprint execution-vector e' un controllo aggiuntivo e una defense-in-depth
misura-specifica. Non sostituisce Pydantic strict validation, candidate/report identity
binding, metadata binding, catalog binding, expected-result binding o report SHA-256.
L'ordine dei controlli preserva i reason code specifici e la mutation-sensitivity di
ciascuna protezione.

Il risultato è un `IperammortamentoRunnerEnvelope` strict, frozen ed extra-forbid con
esattamente `candidate` e `test_report`. Un outcome bloccato, un report fallito, una
metrica non golden o un binding incoerente non produce un envelope di successo.

## CLI stdin-first

Il comando è:

```powershell
python -m app.rule_packs.iperammortamento_candidate_snapshot_cli `
  --pack-root rule-packs/it/national/iperammortamento-2026-2028 `
  --candidate-id IT.NAT.IPERAMM2026.CANDIDATE.001 `
  --created-at 2026-08-17T11:30:00Z `
  --created-by YEPA_RESEARCH_GIANLUCA_LAMMINO |
python -m app.rule_packs.iperammortamento_runner_cli `
  --expected-candidate-id IT.NAT.IPERAMM2026.CANDIDATE.001 `
  --expected-candidate-sha256 f7b0cc2b05db6ebff3609e723d2ab0d6ceccdc423db139125c5ea6caf46c3232 `
  --run-id IT.NAT.IPERAMM2026.RUN.001 `
  --executed-at 2026-08-17T11:31:00Z `
  --executed-by YEPA_RESEARCH_GIANLUCA_LAMMINO
```

La CLI legge esclusivamente stdin, con limite di 4 MiB coerente con l'output PR42.
Vieta input vuoto, BOM, UTF-8 invalido, duplicate key a ogni livello, trailing data,
NaN, Infinity, float, top-level diversi dall'outcome e campi extra. Errori di parsing,
profondità o validazione sono sanitizzati.

In successo stdout contiene soltanto JSON canonico UTF-8 e newline finale; stderr è
vuoto ed exit code è zero. L'envelope viene serializzato integralmente prima di una
singola operazione logica di scrittura. Exception o short-write producono exit non
zero, nessun retry stdout e un tentativo di errore statico su stderr. Byte già accettati
dal transport non possono essere ritirati: il consumer deve richiedere exit zero e JSON
completo.

Il limite e' inclusivo: un payload valido di esattamente 4 MiB e' accettato, mentre
4 MiB piu' un byte e' rifiutato. Sono rifiutati anche primitive top-level, esponenti,
interi patologici e strutture espansive entro il limite. Il whitespace JSON finale e'
ammesso, trailing data no.

La CLI non accetta file path o pack root e non persiste artifact.

## Failure e determinismo

Il boundary usa reason code chiusi e messaggi statici per input PR42 incoerente,
anchor o metadata invalidi, mismatch dell'anchor, failure o incoerenza del runner,
runner bloccato, report non passato, metriche non golden e binding incoerente. Nessun
errore espone facts, casi, path, eccezioni o stack trace.

Stesso outcome, anchor e metadata producono lo stesso envelope e report hash. Cambiare
uno dei metadata di run cambia il report hash, senza cambiare il candidate.

Il runner generico e' invocato prima che il report restituito possa essere verificato:
il binding protegge l'output, non elimina gli effetti di un runner compromesso. La
boundary resta valida con il runner deterministico in-process previsto
dall'architettura, privo di rete, database e strumenti esterni.

Il facade importa eager il runner generico, comportamento preesistente. L'import dei
moduli coinvolti definisce modelli e funzioni ma non legge filesystem, non esegue il
pack e non produce altri side effect concreti; l'esecuzione avviene solo alla chiamata
esplicita del boundary.

## Separazione

PR43 non valida filesystem, non chiama `prepare_candidate`, non modifica il candidate,
non aggiorna hash e non invoca publication policy, readiness, approval, release,
registry, runtime o dossier. L'envelope è l'handoff riproducibile a una futura
publication policy separata; non esprime pubblicabilità e non compie azioni esterne.
