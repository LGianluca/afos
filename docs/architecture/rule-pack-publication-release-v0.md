# Rule Pack Publication & Release v0

## Scopo e confini

`build_publication_release(candidate, test_report, policy, policy_evaluation,
approval_record, *, release_id, released_at, released_by, decision_record_id)` è
l'ultimo boundary deterministico del ciclo editoriale Gate 0. Produce esclusivamente
artifact immutabili in memoria. Non legge file, rete, database, clock, random o
variabili d'ambiente; non chiama Rule Engine o test runner e non modifica gli input.

## State machine

```text
RELEASED
  <=> RulePackRelease e ExecutableRulePack presenti
      e zero violation e zero blocking finding

NOT_RELEASED
  <=> nessun artifact di release
      e almeno una release violation e zero blocking finding

BLOCKED
  <=> nessun artifact di release
      e zero release violation e almeno un blocking finding
```

`NOT_RELEASED` è una decisione affidabile negativa: policy `NOT_SATISFIED` o approval
`NOT_APPROVED` sono state rivalidate e riprodotte. `BLOCKED` indica invece che non è
possibile fidarsi della catena, per esempio per input non validabile, mismatch, replay
divergente, timestamp incoerente o errore di costruzione. I modelli rifiutano anche
combinazioni contraddittorie con hash formalmente ricalcolati.

## Rivalidazione e replay completo

I cinque input attraversano separatamente
`Model.model_validate_json(value.model_dump_json())`. Oggetti estranei, property
ostili, errori di serializzazione e ogni eccezione inattesa diventano finding statici;
nessun messaggio grezzo o dato ricevuto attraversa il boundary.

La policy evaluation viene rieseguita con `evaluation_id`, `evaluated_at` ed
`evaluated_by` originali. L'approval record viene poi rieseguito con le attestazioni e
i metadata originali. Per entrambi sono richiesti outcome completato, artifact presente
e uguaglianza esatta. Chiamata, accesso alle property e confronto sono racchiusi in
boundary fail-closed distinti.

## Cross-binding

Il boundary confronta esattamente:

- candidate e report: candidate ID/hash, pack, misura e cataloghi di regole, suite e
  casi;
- candidate/report/policy ed evaluation: identità, digest, versioni di contratto,
  policy incorporata, pack e misura;
- evaluation e approval: evaluation ID/hash e decisione, oltre a tutti i digest
  upstream;
- release e pack: release ID/hash, pack, misura, catalog hash e identità completa di
  entries e transizioni;
- candidate, release e pack: `draft_pack_semantic_sha256`, propagato senza
  ricostruzione o fallback dalla candidate rivalidata fino al consumer runtime.

Un digest coerente con un payload manipolato non sostituisce replay e invarianti
semantiche. Qualunque divergenza blocca senza artifact parziali.

## Promozione e transizioni

Ogni snapshot sorgente deve essere `DRAFT / UNVALIDATED` e non eseguibile. Una nuova
`Rule` viene costruita esplicitamente copiando ID/versione, titolo, fact path, operatore,
expected, severity, applicability, messaggi, riferimenti normativi e date di efficacia.
Cambiano soltanto lifecycle in `APPROVED` e binding in `VALIDATED`. La nuova regola
attraversa un round-trip JSON, deve risultare eseguibile e deve conservare tutti gli
altri campi. La snapshot sorgente non è mutata.

Per ogni entry viene registrata una `RuleLifecycleTransition` da `DRAFT` ad `APPROVED`
e da `UNVALIDATED` a `VALIDATED`, con l'unico evento v0
`PUBLICATION_RELEASED`. La transizione è legata a release metadata, decision record e
approval record SHA-256.

## Hash

Tutti i digest usano `afos.sha256/v0`, JSON canonico UTF-8 e proiezioni esplicite:

1. `executable-rule`, schema `afos.executable-rule-entry/v0`, include la `Rule`
   promossa completa, identità, provenienza e interpretazione; esclude solo il proprio
   digest;
2. `executable-rule-catalog`, schema `afos.executable-rule-catalog/v0`, include le
   entry complete ordinate per rule ID/versione;
3. `rule-pack-release`, schema `afos.rule-pack-release/v0`, include metadata, digest
   upstream, `draft_pack_semantic_sha256`, catalog hash e transizioni; esclude solo
   `release_sha256`;
4. `executable-rule-pack`, schema `afos.executable-rule-pack/v0`, include release
   ID/hash, `draft_pack_semantic_sha256`, pack/misura, catalog hash ed entry complete;
   esclude solo il proprio digest.

I modelli pubblici ricalcolano i digest con `hmac.compare_digest`. L'ordine evita una
dipendenza circolare: rule → catalog → release → executable pack.

## Tempo, limiti e sicurezza

I timestamp accettano esclusivamente `YYYY-MM-DDTHH:MM:SSZ`. `released_at` non può
precedere `ApprovalRecord.recorded_at` né alcuna attestazione. Gli identificatori sono
ASCII, non blank, senza normalizzazione e lunghi al massimo 100 caratteri. Il pack
contiene da 1 a 100 regole; duplicati vengono rilevati prima dell'ordinamento e i
modelli richiedono ordine canonico.

Una release può contenere una sola versione per ciascun `rule_id`. L'unicità della
sola coppia `(rule_id, rule_version)` non è sufficiente: sia le entry eseguibili sia le
transizioni rifiutano due versioni dello stesso ID anche quando ordine e hash sono
formalmente validi.

Release e pack non contengono facts, documenti, YAML, input cliente o path locali. Non
vengono prodotti log, callback, template, DSL, firme o azioni esterne.

## Handoff futuro

`ExecutableRulePack` non equivale a deployment. Non è persistito, non è registrato in
un runtime, non abilita un endpoint e non seleziona una release attiva per tenant. API,
persistenza, autorizzazione tenant-scoped, distribuzione, retirement e rollback
richiederanno boundary separati e versionati.

Un consumer futuro non deve fidarsi del solo `ExecutableRulePack`: deve verificare
almeno il release hash, il catalog hash e il binding con un `RulePackRelease` ottenuto
da un record di release attendibile.

`draft_pack_semantic_sha256` rende disponibile anche senza la candidate l'anchor
semantico originario necessario al futuro confronto con una
`PreEligibilityCaseSnapshot`. Il valore non viene ricostruito dalle regole promosse:
la proiezione semantica draft comprende anche manifest, fonti, interpretazioni e
dichiarazioni non presenti nel pack eseguibile. Gli hash garantiscono integrità e
binding deterministico degli artifact, non autenticità esterna o autorizzazione.

## Collegamento al runtime evaluation

Un `ExecutableRulePack` può ora essere valutato dal boundary puro
`evaluate_executable_rule_pack`, descritto in
`executable-rule-pack-runtime-evaluation-v0.md`. Il boundary rivalida l'artifact,
esegue il Rule Engine e produce un report runtime completo oppure un outcome bloccato.

Questo collegamento non registra, persiste, autorizza o attiva il pack. La selezione di
una release attiva e attendibile resta fuori perimetro e richiederà un registry e un
boundary di autorizzazione separati.
