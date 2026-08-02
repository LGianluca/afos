# ADR-008 — Rule Pack Publication & Release v0

> ADR-022 introduce release ed executable pack governed v1. Gli artifact qui
> descritti restano validator legacy e non sono convertiti implicitamente.

- Stato: Accepted
- Data: 2026-08-01

## Contesto

Candidate snapshot, test report, policy evaluation e human approval record formano una
catena verificabile, ma nessuno di questi artifact autorizza da solo l'esecuzione. Gate
0 richiede un ultimo boundary deterministico che distingua un diniego autentico da una
catena non affidabile e che promuova le regole senza alterare gli artifact editoriali.

## Decisione

Introduciamo la funzione pura `build_publication_release`. Il boundary rivalida con un
round-trip JSON candidato, report, policy, evaluation e approval record; verifica
contratti, identità e cataloghi; quindi riesegue sia `evaluate_publication_policy` sia
`evaluate_approval_record` con i metadata originali. Entrambi i replay devono essere
completati e identici agli artifact ricevuti.

Gli esiti sono:

- `RELEASED`: tutti i gate sono superati e sono presenti `RulePackRelease` ed
  `ExecutableRulePack`;
- `NOT_RELEASED`: la catena è autentica ma policy o approval non autorizzano il
  rilascio;
- `BLOCKED`: la catena non consente una decisione affidabile.

La promozione parte esclusivamente dalle snapshot `DRAFT / UNVALIDATED`, costruisce una
nuova `Rule` campo per campo e cambia soltanto lifecycle in `APPROVED` e binding in
`VALIDATED`. Le regole originali rimangono immutate. Ogni promozione produce una
transizione chiusa `PUBLICATION_RELEASED` legata a release, decision record e approval
hash.

Gli hash SHA-256 domain-separated usano il JSON canonico UTF-8 AFOS e proiezioni
esplicite. L'ordine aciclico è: executable rule, catalogo eseguibile, release, pack
eseguibile. Gli hash garantiscono integrità deterministica, non firma crittografica.

## Conseguenze

Il boundary non usa filesystem, rete, database, clock, random o variabili d'ambiente;
non esegue Rule Engine o test runner e non produce side effect. Gli artifact vivono
soltanto in memoria. Un `ExecutableRulePack` certifica una snapshot tecnicamente
eseguibile, ma non è un deployment: non seleziona un ambiente runtime, non persiste,
non attiva traffico e non espone endpoint.

Retirement, rollback, firma, persistenza, API e distribuzione runtime restano rinviati.
