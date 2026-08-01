# ADR-012 — Pre-Eligibility Evaluation Coordinator v0

## Stato

Accettata.

## Contesto

La Case Intake produce una snapshot immutabile legata al semantic hash del Rule Pack
draft. La pubblicazione propaga lo stesso anchor in `ExecutableRulePack`. Serve un
boundary che verifichi la coerenza dei due artifact prima di invocare il runtime
deterministico, senza attribuire all'LLM alcuna decisione.

## Decisione

Introduciamo `evaluate_pre_eligibility_case(snapshot, executable_rule_pack)`. Il
coordinatore rivalida separatamente i tipi pubblici esatti con round-trip JSON,
ricostruisce il catalogo dei fact dalle regole eseguibili, verifica identità, provenance,
periodo, cataloghi, FactSet ed EvaluationContext e chiama una sola volta
`evaluate_executable_rule_pack` dopo tutti i preflight.

Il binding del report runtime comprende misura, insieme globale e canonico degli
evidence ID e identità completa di ogni regola valutata, incluso
`executable_rule_sha256`. Il modello runtime resta responsabile delle proprie
invarianti e del digest; stati e risultati decisionali sono affidati al runtime
deterministico senza rieseguire direttamente il Rule Engine.

`snapshot.pack_semantic_sha256` deve coincidere con
`executable_rule_pack.draft_pack_semantic_sha256`. Il pack è selezionato dal chiamante:
il boundary verifica integrità e binding degli input ricevuti, non autenticità esterna,
firma, attivazione della release, registry o autorizzazione tenant. Non può rilevare la
sostituzione simultanea di tutti gli input non firmati con tutti gli hash ricalcolati.

## State machine

```text
COMPLETED ⇔ evaluation presente, runtime completato, zero finding
BLOCKED   ⇔ evaluation assente, runtime report assente, almeno un finding
```

`ELIGIBLE`, `NOT_ELIGIBLE` e `NOT_DETERMINABLE` sono risultati aggregati validi dentro
un outcome `COMPLETED`. In particolare, dati mancanti possono produrre
`COMPLETED / NOT_DETERMINABLE`.

## Hash e purezza

Il risultato usa canonical JSON AFOS, SHA-256, envelope `afos.sha256/v0`, domain
separation e una proiezione esplicita. Lega identità del caso, snapshot, provenance,
release, pack eseguibile, runtime report, aggregato, regole valutate, fact mancanti e
tempi espliciti. Il modello ricalcola il digest con `hmac.compare_digest`.

Il coordinatore non legge filesystem, rete, database, environment, clock, random o
stato globale e non modifica gli input. Non chiama Rule Engine o workflow editoriali
direttamente.

## Conseguenze e limiti

Il risultato include il report runtime come unica sede di `RuleResult` e
`AggregateResult`; non copia documenti, observation o EvidenceRef completi. Errori e
oggetti ostili producono finding statici senza dettagli.

Il futuro dossier consumerà questo artifact, ma dovrà aggiungere revisione e rilascio
umano. Registry attendibile, tenant authorization e release activation restano
boundary futuri obbligatori prima di un uso esterno.
