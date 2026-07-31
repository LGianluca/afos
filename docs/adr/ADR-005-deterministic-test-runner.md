# ADR-005 — Deterministic Test Runner & Coverage v0

- Stato: Accepted
- Data: 2026-07-31

## Contesto

La `PublicationCandidate` è una snapshot editoriale verificabile ma contiene regole
`DRAFT / UNVALIDATED`. Serve eseguire realmente i casi editoriali senza trasformare il
test in approvazione, pubblicazione o decisione di ammissibilità.

## Decisione

AFOS introduce un runner puro separato dal futuro publication gate. Il runner riceve
candidato, ID, timestamp UTC canonico e attore come input espliciti; non usa clock,
random, rete, database o filesystem. Rivalida il candidato con round-trip JSON e
restituisce `COMPLETED` con report oppure `BLOCKED` con finding statici e sanitizzati.

Le regole candidate non vengono mutate. Per la sola chiamata al Rule Engine il runner
ricostruisce copie in memoria, tramite vera validazione JSON, cambiando esclusivamente
`lifecycle_status` in `APPROVED` e `binding_level` in `VALIDATED`. Verifica identità,
contenuto e riferimenti prima dell'esecuzione; le copie non entrano nel candidato o nel
report e non costituiscono un artifact eseguibile.

Un confronto actual/expected diverso produce un caso `FAILED`: il motore ha completato
una valutazione strutturalmente valida e il mismatch è informazione di test. Input
incoerente, conversione non sicura o errore strutturale bloccano invece l'intero run e
non producono report parziali.

La coverage distingue:

- direct coverage: la regola è target esplicito di un rule case;
- execution coverage: la regola è stata valutata direttamente o in un aggregate case.

Un aggregate test esercita davvero le regole, ma non sostituisce la prova diretta della
singola regola. Anche un caso `FAILED` conta come esecuzione. Le percentuali sono basis
point calcolati con aritmetica intera e restano descrittive, senza soglie.

Il report conserva identità di candidato, suite, casi e regole, risultati completi,
mismatch chiusi, coverage e contatori. Un SHA-256 domain-separated lega la proiezione
canonica completa, escluso il digest stesso. In questo modo metadati espliciti e ogni
variazione semantica sono riproducibili e rilevabili.

## Conseguenze e limiti

- test execution e publication policy restano responsabilità separate;
- nessun ID o timestamp può essere generato implicitamente;
- un report `PASSED` non dichiara il candidato pubblicabile;
- `PredicateApplicability` sullo stesso fact path del requisito blocca fail-closed;
- il runner accetta al massimo 100 regole, come il limite predefinito del Draft
  Boundary, rendendo esplicita la complessità massima del v0; candidati creati con
  `LoaderLimits` più permissivi vengono bloccati prima dell'esecuzione;
- v0 è sequenziale e non implementa solver same-path, soglie coverage, approval,
  lifecycle persistente, release o `ExecutableRulePack`;
- la futura PR #2D potrà legare candidate hash, test report hash e policy version senza
  alterare il significato del runner.
