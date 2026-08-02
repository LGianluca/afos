# Human Approval Record v0

> Contratto legacy: rimane soltanto un validator v0 e non e' accettato dalla
> catena governed. Vedere [Approval Governance Profiles v0](approval-governance-profiles-v0.md).

## Scopo e confini

`evaluate_approval_record(candidate, test_report, policy, policy_evaluation,
attestations, *, approval_record_id, recorded_at, recorded_by)` costruisce un artifact
immutabile della decisione umana. È una funzione pura: non usa filesystem, rete,
database, clock, random, variabili d'ambiente o side effect.

Il boundary non pubblica, non crea release o `ExecutableRulePack`, non modifica regole,
lifecycle o binding e non esegue Rule Engine o test runner. Un esito `APPROVED` resta
quindi distinto da pubblicazione e rilascio.

## Rivalidazione e replay

Candidate, report, policy, evaluation e attestazioni sono dati non fidati. Ciascun
modello attraversa un vero round-trip `model_dump_json()` / `model_validate_json()`.
Oggetti estranei, property ostili ed eccezioni vengono trasformati in finding statici
senza esporre messaggi, path o dati ricevuti.

Il boundary confronta identità, versioni e digest tra candidato, report, policy ed
evaluation. Poi riesegue deterministicamente `evaluate_publication_policy` usando
`evaluation_id`, `evaluated_at` ed `evaluated_by` ricevuti. Il replay deve essere
`COMPLETED` e identico alla evaluation originale. Questa verifica dimostra che anche
l'evidence snapshot deriva dal report ricevuto; non basta confrontare i digest.
L'intera chiamata di replay, incluso l'accesso al relativo outcome, è a sua volta un
boundary fail-closed: qualsiasi eccezione o comportamento ostile produce un finding
statico di replay mismatch senza evaluation o record parziale.

## Attestazioni

Nel v0 sono ammessi soltanto i ruoli `MEASURE_OWNER` e `INDEPENDENT_REVIEWER`. Ogni
attestazione contiene decisione `APPROVE` o `REJECT`, actor e timestamp, riferimento al
record motivazionale esterno e binding esatto a:

- candidate ID e `candidate_sha256`;
- test run ID e `test_report_sha256`;
- policy ID/versione e `policy_sha256`;
- policy evaluation ID e `policy_evaluation_sha256`.

Prima dell'ordinamento vengono rilevati `attestation_id` e ruoli duplicati. Il set può
contenere al massimo due attestazioni. L'output le ordina per ruolo e ID; permutare
l'input non cambia record o hash. `attested_at` non può essere successivo a
`recorded_at`. Timestamp e ID sono canonici, bounded e senza normalizzazione.
Il container pubblico deve essere esattamente una `tuple` built-in: liste, sottoclassi
di tuple e altri container vengono rifiutati prima di invocare `len`, iterazione o
property definite dal chiamante.

L'attestazione non è una firma crittografica, un certificato o una firma elettronica.
Non prova il controllo di una chiave: registra un'affermazione hash-bound proveniente
dal processo supervisionato esterno.

## State machine e decisione

```text
COMPLETED ⇔ approval_record presente e zero blocking finding
BLOCKED   ⇔ approval_record assente e almeno un blocking finding

APPROVED     ⇔ zero violazioni
NOT_APPROVED ⇔ almeno una violazione
```

`APPROVED` richiede evaluation autentica `SATISFIED`, entrambi i ruoli con `APPROVE`,
actor differenti, binding e hash validi e nessuna attestazione extra. Policy
`NOT_SATISFIED`, ruolo mancante, `REJECT` o actor coincidenti producono
`COMPLETED / NOT_APPROVED` con violazioni deduplicate e ordinate.

Input non validabile, digest o identità divergenti, replay divergente, hash
attestazione errato, duplicati o timestamp successivo al record producono `BLOCKED`.
Nessun artifact parziale attraversa il boundary.

## Hash

Gli hash usano SHA-256 sul JSON canonico UTF-8 AFOS e confronto constant-time nei
modelli pubblici. Gli envelope sono:

```json
{"hash_contract":"afos.sha256/v0","artifact_type":"approval-attestation","schema_version":"afos.approval-attestation/v0","payload":{}}
```

```json
{"hash_contract":"afos.sha256/v0","artifact_type":"approval-record","schema_version":"afos.approval-record/v0","payload":{}}
```

Le proiezioni sono esplicite. L'attestation hash esclude solo
`attestation_sha256`; il record hash esclude solo `approval_record_sha256` e include
metadata, identità, i quattro digest, decisione della policy, attestazioni complete e
violazioni.

## Limiti e handoff

ID e versioni introdotte sono limitati a 100 caratteri; sono ammesse al massimo due
attestazioni, cinque violazioni e venti blocking finding. Il record non contiene facts,
osservazioni, evidenze, YAML, path, contenuti candidati, regole o release metadata.

La futura PR #2F riceverà questo artifact come handoff verificabile, ma non potrà
fidarsi del solo `ApprovalRecord`: dovrà rivalidare e cross-bindare anche candidato,
report, policy ed evaluation upstream, oltre ad applicare un boundary separato per
pubblicazione e release.

Il [Rule Pack Publication & Release v0](rule-pack-publication-release-v0.md) implementa
ora questo handoff: rivalida e cross-binda tutti gli artifact upstream, riesegue sia la
policy evaluation sia l'approval record e promuove esclusivamente nuove copie delle
regole dopo il superamento di tutti i gate. L'approval record originale resta immutato
e distinto dalla release tecnica.
