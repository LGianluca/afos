# ADR-035 — Iperammortamento Governed Runner Boundary

## Stato

Accepted

## Contesto

PR41 ha dimostrato il deterministic runner sul Rule Pack reale, ma soltanto nei test.
PR42 ha introdotto un boundary operativo candidate-only che emette un
`CandidatePreparationOutcome` canonico su stdout. Il runner generico accetta invece
una `PublicationCandidate` in memoria: mancava un boundary operativo tra l'artifact
serializzato PR42 e il report necessario alle fasi successive.

Ricostruire il candidate dalla root ripeterebbe due osservazioni del filesystem, il
caricamento dei 36 documenti e il candidate core. Soprattutto, non garantirebbe che il
candidate eseguito sia l'artifact precedentemente revisionato.

## Decisione

Introduciamo un boundary serialized-candidate-first misura-specifico. Riceve l'intero
`CandidatePreparationOutcome`, lo rivalida tramite una funzione pubblica condivisa con
PR42 e richiede candidate ID e SHA-256 attesi come anchor deliberati esterni.
L'anchor non deve essere derivato o copiato automaticamente dallo stesso stdin: deve
arrivare da una revisione o registrazione indipendente. La validazione pinna inoltre
l'artifact set governato a
`1ad5625d3e1a7991ebfa11b14aee6dd2ea00a4718289d1cf9969f26d7d2ff75d`, cosi' un
candidate alternativo ma internamente coerente non puo' ridefinire la baseline.

L'input operativo arriva esclusivamente da stdin bounded. Un file path aggiungerebbe
stato mutabile, problemi TOCTOU e path leakage senza offrire valore al runner puro. Il
parser rifiuta encoding ambiguo, duplicate key, valori numerici non ammessi, trailing
data, forma errata e payload oltre limite.

Dopo l'anchor check il boundary invoca il runner generico esattamente una volta. Un
report è esportabile solo se è `PASSED`, contiene 128 casi tutti passati, coverage
diretta ed execution al 100%, rispetta le cardinalità golden e risulta completamente
bound al candidate. Il binding comprende i metadata richiesti e ogni expected result
diretto e aggregate, confrontato uno-a-uno per kind, suite e caso. Il digest nominale
del report e' fissato nei test a
`8948b9021c06da459b7ece3109fc1e361007f39bf5ae6efc7382d77685ceeea7` tramite
oracle locale distinto dal ricalcolo applicativo. Un risultato diverso blocca: il boundary rappresenta lo smoke
governato PR43, non un runner diagnostico generale.

I quattro fingerprint delle fixture governate documentate, e non default applicativi,
sono:

- candidate SHA-256:
  `f7b0cc2b05db6ebff3609e723d2ab0d6ceccdc423db139125c5ea6caf46c3232`;
- artifact-set SHA-256:
  `1ad5625d3e1a7991ebfa11b14aee6dd2ea00a4718289d1cf9969f26d7d2ff75d`;
- test-report SHA-256:
  `8948b9021c06da459b7ece3109fc1e361007f39bf5ae6efc7382d77685ceeea7`;
- execution-vector SHA-256:
  `5f0eb10058335a7d9f515a09fde2c2f62a8175743d0237a45fc41dd7a502e904`.

Il candidate hash dipende dai metadata candidate e il test-report hash dai metadata
runner. L'artifact-set hash e' metadata-independent; l'execution-vector hash e'
runner-metadata-independent. Quest'ultimo usa una projection versionata e
domain-separated dei model dump completi dei risultati direct e aggregate, inclusi
tutti i `rule_results` annidati, senza metadata di run o report hash.

L'expected-result binding restituisce `EXPECTED_RESULT_BINDING_MISMATCH`. Protegge gli
expected result direct e aggregate top-level e rifiuta casi mancanti, aggiuntivi,
duplicati o sostituiti. Precede il controllo execution-vector e resta il reason code
corretto per modifiche coordinate di actual ed expected nei direct result.

L'execution-vector binding restituisce `EXECUTION_VECTOR_MISMATCH` e protegge
integralmente direct result, aggregate result e `rule_results` annidati. Viene valutato
dopo l'expected-result binding e prima dell'envelope, intercettando anche campi
annidati aggregate che possono restare Pydantic-valid senza cambiare l'esito aggregate
top-level.

Il fingerprint execution-vector e' un controllo aggiuntivo di defense-in-depth
misura-specifica. Non sostituisce Pydantic strict validation, candidate/report identity
binding, metadata binding, catalog binding, expected-result binding o report SHA-256.
Questo ordine preserva i reason code specifici e la mutation-sensitivity delle singole
protezioni.

L'output è un envelope Pydantic `{candidate, test_report}` canonico su stdout. Non
esiste persistenza implicita.

## Conseguenze

- l'identità del candidate PR42 viene preservata fino al report;
- una root cambiata richiede rigenerazione e nuova revisione PR42;
- ID e digest attesi devono provenire dall'operatore o da un processo esterno fidato;
- metadata di run partecipano al report hash e non sono generati implicitamente;
- metadata ed expected result non possono essere sostituiti conservando un report
  strutturalmente valido e `PASSED`;
- failure e transport error sono sanitizzati e fail-closed;
- la funzione pubblica PR42 evita una seconda implementazione delle invarianti
  post-costruzione;
- il core candidate, il runner generico e i relativi modelli non cambiano.

Il controllo del report avviene dopo l'unica invocazione del runner. Non e' una
sandbox contro side effect di un runner compromesso: la decisione presuppone il
runner deterministico in-process, senza accesso diretto a rete, database o strumenti.
Il facade conserva l'import eager preesistente del runner generico: gli import
definiscono modelli e funzioni, senza letture filesystem, esecuzione del pack o altri
side effect concreti osservati. Non viene quindi promessa una lazy-import boundary.

## Non-obiettivi

PR43 non rilegge il Rule Pack, non ricostruisce candidate, non ricostruisce il catalogo
warning e non introduce publication policy, readiness, approval, release, executable
pack, registry, runtime, dossier, API HTTP, frontend o storage.
