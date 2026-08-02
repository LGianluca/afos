# ADR-019 — Piemonte Rule Pack Publication Readiness

## Stato

Accepted

## Contesto

Il Rule Pack Piemonte contiene 12 regole e 48 casi editoriali validi, ma le 12
interpretazioni non sono ancora approvate. Il candidate core blocca correttamente la
pipeline prima del runner. Serve un artifact riproducibile che rappresenti sia questo
stato sia un futuro esito pronto per revisione umana, senza anticipare approval o release.

Inserire configurazione operativa nella root del Rule Pack produrrebbe un file orphan e
richiederebbe modifiche ai core consolidati. Allentare il candidate per eseguire i test
prima della review editoriale violerebbe il provenance gate esistente.

## Decisione

Introduciamo `PublicationReadinessBundleV0`, con modelli strict/frozen/extra-forbid,
proiezioni hash esplicite e un adapter specifico Piemonte. L'adapter:

1. rivalida draft, documenti e suite tramite contratti esistenti;
2. costruisce in codice la policy versionata e hash-bound;
3. chiama `prepare_candidate` senza trasformare il draft;
4. chiama runner e policy evaluator soltanto dopo il rispettivo upstream pubblico;
5. restituisce `READY_FOR_HUMAN_REVIEW` o `BLOCKED` con finding statiche.

Draft, documenti, suite e outcome upstream sono input non fidati. Il workflow applica
exact type check, cardinalità anticipate, round-trip JSON e cross-binding completo tra
byte documentali, dichiarazioni, artifact digest, manifest e compiled catalog. Gli
outcome candidate, runner e policy vengono rivalidati separatamente prima di accedere a
status o artifact.

La CLI è stdout-only e richiede ogni metadata temporale e actor. Nessun file di
configurazione viene aggiunto al pack e nessun output viene persistito automaticamente.

Il catalogo source del draft e il bundle usano SHA-256 domain-separated su canonical JSON
AFOS. Il bundle non incorpora artifact upstream completi: conserva identità, digest,
conteggi, riferimenti minimi, review catalog e checklist.

## Conseguenze

- Il pack reale produce oggi un bundle `BLOCKED` fedele, senza metriche ufficiali.
- Un futuro snapshot con review editoriali autentiche può attraversare candidate, runner
  e policy senza modificare il workflow.
- `READY_FOR_HUMAN_REVIEW` non è un'approvazione e non rende le regole eseguibili.
- La policy e il bundle sono intenzionalmente specifici per 12 regole, 12 suite e 48 casi.
- La state machine rifiuta transizioni manomesse anche con hash ricalcolato;
  `test_report_passed` resta null finché non esiste un report rivalidato e
  `publication_policy_satisfied` resta null finché non esiste una evaluation rivalidata.
- Approval, release, runtime, registry e API HTTP restano invariati e fuori scope.
