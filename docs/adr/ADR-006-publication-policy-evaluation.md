# ADR-006 — Publication Policy Evaluation v0

- Stato: Accepted
- Data: 2026-08-01

## Contesto

Il deterministic test runner produce un report riproducibile, ma un report `PASSED`
non stabilisce da solo se il candidato soddisfa le condizioni editoriali minime per il
successivo processo di pubblicazione. Test execution, policy editoriale e approvazione
umana sono responsabilità diverse e devono restare verificabili separatamente.

## Decisione

AFOS introduce `PublicationPolicyV0` e un valutatore puro che lega candidato, report,
policy e metadata espliciti. L'outcome è `COMPLETED` con decisione `SATISFIED` o
`NOT_SATISFIED`, oppure `BLOCKED` senza valutazione quando input, contratti, identità,
cataloghi o scope sono strutturalmente incoerenti.

`NOT_SATISFIED` non è `BLOCKED`: il primo dichiara che evidenze valide non raggiungono
una o più condizioni della policy; il secondo dichiara che una valutazione affidabile
non può essere costruita. Un report `FAILED` è quindi evidenza valida e genera una
violazione, non un errore strutturale.

Il catalogo del report viene confrontato con una proiezione ricostruita direttamente
dalla `PublicationCandidate`. Il digest del report dimostra l'integrità del report, ma
non basta a dimostrare che quel catalogo rappresenti il candidato ricevuto dal
valutatore. Il confronto copre identità e versioni delle regole, kind e identità delle
suite, semantic hash di suite e casi e completezza dei casi.

La coverage diretta usata dalla policy viene ricostruita dai soli
`rule_case_results`. `RuleCoverage.actual_rule_states` e `actual_reason_codes` includono
anche le esecuzioni aggregate e non possono simulare prova diretta di una regola.
Le evidenze aggregate provengono invece dai risultati aggregate effettivi.

Policy e valutazione hanno SHA-256 domain-separated su proiezioni canoniche esplicite.
La policy esclude soltanto il proprio digest; la valutazione esclude soltanto il digest
della valutazione e include policy completa, digest della policy, evidenze, decisione,
violazioni, identità e metadata. I modelli pubblici ricalcolano hash e invarianti con
confronto constant-time.

## Conseguenze e limiti

- una decisione `SATISFIED` significa soltanto che le condizioni dichiarate sono
  soddisfatte;
- il valutatore non riesegue test e non chiama il Rule Engine;
- non vengono prodotti approvazioni, firme, lifecycle persistenti, release o
  `ExecutableRulePack`;
- non esistono scoring, probabilità, tolleranze implicite o DSL generiche;
- il v0 supporta al massimo 100 regole, 1.000 casi e collezioni chiuse dagli enum dei
  contratti correnti;
- candidato, report e policy attraversano un round-trip JSON reale e ogni errore al
  boundary è sanitizzato;
- la futura PR #2E dovrà effettuare review e approval umane legando almeno i quattro
  digest di candidato, report, policy e valutazione.
