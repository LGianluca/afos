# Iperammortamento publication readiness v0

## Scopo e data flow

PR44 è il boundary misura-specifico di readiness per `IT.NAT.IPERAMM2026@0.3.0`,
misura `IT.NAT.IPERAMM2026@LEGAL_BASELINE_2026-07-20`. Consuma esclusivamente da
stdin l'envelope JSON serialized-first prodotto da PR43. Non accetta una root, non
rilegge il Rule Pack, non ricostruisce la candidate e non riesegue il runner.

PR42 serializza il candidate snapshot; PR43 legge quel JSON, esegue una sola volta il
runner e serializza candidate e report; PR44 rivalida l'intero envelope e applica una
sola volta la publication policy generica.

## Ordine dei controlli e anchor

L'ordine fail-closed è: parser stdin; round-trip strict dell'envelope; validator
pubblico PR43 ancorato; anchor esterni PR44; invarianti misura-specifiche; singola
chiamata alla policy; round-trip strict dell'outcome generico; verifica di status,
decisione, identità, metadata, policy e fingerprint; binding integrale evidence-report;
costruzione, fingerprint e round-trip dell'outcome readiness.

Il validator PR43 non può essere invocato senza `expected_run_id`,
`expected_executed_at` ed `expected_executed_by`. Il percorso nominale PR43 gli passa i
metadata originariamente ricevuti dal boundary, mai valori estratti dal report. PR44
riceve gli stessi anchor dalla CLI. Lo smoke governato usa:

- run ID `IT.NAT.IPERAMM2026.RUN.001`;
- executed at `2026-08-17T11:31:00Z`;
- executed by `YEPA_RESEARCH_GIANLUCA_LAMMINO`.

PR44 richiede inoltre candidate ID/SHA-256 e test-report SHA-256 esterni. I golden
interni sono candidate `f7b0cc2b05db6ebff3609e723d2ab0d6ceccdc423db139125c5ea6caf46c3232`,
artifact-set `1ad5625d3e1a7991ebfa11b14aee6dd2ea00a4718289d1cf9969f26d7d2ff75d`,
report `8948b9021c06da459b7ece3109fc1e361007f39bf5ae6efc7382d77685ceeea7` ed
execution vector `5f0eb10058335a7d9f515a09fde2c2f62a8175743d0237a45fc41dd7a502e904`.
I digest sono confrontati con `hmac.compare_digest`.

## Policy ed evidence non fidata

La policy richiede report `PASSED`, coverage direct ed execution 10.000/10.000,
almeno cinque casi direct per ciascuna delle 17 regole, 26 casi aggregate e i cataloghi
governati di stati e reason code. Solo `COMPLETED/SATISFIED`, senza violation o blocking
finding, può diventare `READY_FOR_HUMAN_REVIEW`.

L'outcome della policy resta non fidato anche se Pydantic-valid e coerentemente
re-hashato. Dopo l'unica chiamata, PR44 deriva autonomamente dal report PR43 la snapshot
evidence completa prevista dal modello generico. Il confronto usa un catalogo univoco
per rule ID/version e copre identità e digest candidate/report, pack/misura, status,
coverage, conteggio aggregate, conteggio direct per ogni regola, stati e reason code
direct e aggregate.

La tassonomia segue l'ordine runtime. Alterazioni di candidate/report identity o
digest, oppure dello scope pack/misura, sono fermate prima dal binding strutturale con
`PUBLICATION_POLICY_BINDING_MISMATCH`. Solo dopo quel controllo, alterazioni del
contenuto evidence — cataloghi rule ID/version, conteggi direct o aggregate, coverage,
stati, reason code ed entry mancanti o aggiuntive — producono
`POLICY_EVIDENCE_BINDING_MISMATCH`. Non ogni modifica interna a `evaluation.evidence`
può quindi produrre il secondo reason code. I duplicati non rappresentabili dal
modello generico sono rifiutati dal round-trip dell'outcome e non raggiungono il
binding evidence.

## Fingerprint

I tre golden sono literal locali di acceptance, non importati dai helper di produzione.
Sono stati derivati costruendo separatamente i tre payload nominali, applicando la
projection documentata, la canonicalizzazione JSON UTF-8 AFOS e il relativo dominio
`afos.sha256/v0`; i test li confrontano sia direttamente sia nel pipe reale
PR42 → PR43 → PR44. Questo fornisce indipendenza dall'oracle importato a runtime, non
una certificazione indipendente: non esiste un artifact separato di attestazione.

1. Policy: `cdce8988e76b00b55555fbbe98057db22d5c0e7a68e509d9ff3b50a396ad30df`.
   Usa hash contract `afos.sha256/v0`, artifact type `publication-policy`, schema
   `afos.publication-policy/v0`; include l'intera projection esplicita della policy ed
   esclude soltanto `policy_sha256`. Non dipende dai metadata della valutazione.
2. Evaluation: `dfc6d9d5f8f697c131782edf341352e9fc7702b93fcdc68b9f6f350370d600e1`.
   Usa lo stesso hash contract, artifact type `publication-policy-evaluation`, schema
   `afos.publication-policy-evaluation/v0`; include contratti, decisione, metadata,
   identità, policy completa e digest, evidence e violation; esclude soltanto
   `policy_evaluation_sha256`. Cambia al cambiare di evaluation ID, timestamp o actor.
3. Readiness: `95601bef009d9852c68661985effcde24e3c099c1a7aa2e7fcfb73cbbeee0326`.
   Usa hash contract `afos.sha256/v0`, artifact type
   `iperammortamento-publication-readiness`, schema
   `afos.iperammortamento-publication-readiness/v0`; include stato, scope, anchor,
   metadata, policy SHA ed evaluation SHA. Esclude il proprio digest e l'outcome
   generico completo, già transitivamente legato dall'evaluation SHA.

Tutte le projection usano la canonicalizzazione AFOS JSON UTF-8. Nessun fingerprint
dipende da clock, UUID, path, ordine del filesystem o ambiente. Policy non dipende dai
metadata di valutazione; evaluation e readiness dipendono da evaluation ID, timestamp
e actor. Le uguaglianze strutturali dei round-trip verificano esclusivamente stabilità
di schema e serializzazione: i confronti digest autorevoli restano separati e usano
`hmac.compare_digest`.

## Parser, trasporto e confini

La CLI limita stdin a 4 MiB, usa UTF-8 strict, vieta BOM, duplicate key anche annidate,
float, valori non finiti, trailing garbage, top-level errato, extra e strutture
patologiche. Serializza interamente prima della singola write stdout, verifica
short-write e aggiunge newline; stderr è statico e non contiene payload.

Readiness non è approvazione, pubblicazione o release. PR44 non modifica lifecycle o
registry, non crea release, non invoca runtime, dossier o altri downstream e non
persiste artifact. Gli import eager preesistenti del package restano un limite storico;
il modulo PR44 non introduce inizializzazione o side effect di import propri.

Il test end-to-end copia sorgenti e Rule Pack necessari in un albero temporaneo
controllato, disabilita i bytecode, esegue lì PR42 e PR43 ed esegue PR44 da una
directory separata senza Rule Pack. Un inventario completo `path relativo + SHA-256`
di ogni file, inclusi gli eventuali ignored presenti nella copia, deve essere identico
prima e dopo la pipeline.
