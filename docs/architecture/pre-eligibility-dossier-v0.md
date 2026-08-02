# Pre-Eligibility Dossier v0

## Responsabilità

Il Dossier AFOS di Pre-Ammissibilità rappresenta una
`PreEligibilityEvaluationOutcome(COMPLETED)` già prodotta dal coordinatore deterministico.
Non valuta regole, non modifica l'esito aggregato e non interpreta fonti normative.

L'API pubblica è:

```python
build_pre_eligibility_dossier(
    snapshot: PreEligibilityCaseSnapshot,
    executable_rule_pack: ExecutableRulePack,
    evaluation_outcome: PreEligibilityEvaluationOutcome,
) -> PreEligibilityDossierOutcome

render_pre_eligibility_dossier_markdown(
    dossier: PreEligibilityDossier,
) -> str
```

## Trust boundary e replay

Il boundary accetta solo istanze dei tipi pubblici esatti; subclass, proxy e oggetti
estranei sono rifiutati prima dell'accesso ai loro attributi. Snapshot, pack e outcome sono
rivalidati separatamente con serializzazione e parsing JSON strict. I validator verificano
digest di snapshot, fact set, entry, catalogo, executable pack, runtime report ed evaluation.

Una volta superati i controlli preliminari, il boundary chiama esattamente una volta il
coordinatore pubblico `evaluate_pre_eligibility_case`. L'outcome rivalidato del replay deve
essere uguale integralmente a quello fornito. Il dossier non importa né chiama direttamente
funzioni del Rule Engine.

Il limite dossier di 1.000 observation coincide con `MAX_CASE_EVIDENCE_IDS`. Il boundary
non accede alla struttura annidata non trusted: prima completa il round-trip JSON dello
snapshot, poi conta le observation rivalidate e comunque prima del replay. Poiché 1.001 non
è rappresentabile da uno snapshot upstream valido, un artifact costruito fuori contratto
produce `INPUT_REVALIDATION_FAILED` senza invocare coordinatore o runtime.

## Cross-binding

Sono verificati identità di caso e valutazione, pack e misura con relative versioni,
contesto (`evaluation_id`, `as_of`), periodo di efficacia, catalogo ordinato delle regole
(`rule_id`, `rule_version`, `executable_rule_sha256`), catalogo completo dei `RuleResult`,
esito aggregato e conteggi. Sono inoltre legati e verificati:

- `pack_semantic_sha256` e `draft_pack_semantic_sha256`;
- `release_sha256` e `executable_rule_pack_sha256`;
- `case_snapshot_sha256` e `fact_set_sha256`;
- `applicant_id`, `project_id`, `release_id` e `document_catalog_sha256`;
- `runtime_evaluation_report_sha256`;
- `pre_eligibility_evaluation_sha256`;
- evidenze disponibili, usate, di applicabilità e conflittuali.

Un mismatch produce `BLOCKED` senza dossier. La provenienza completa è copiata soltanto
dagli artifact rivalidati e inclusa nel digest, così il dossier resta autonomamente legato a
snapshot, catalogo documenti, release, richiedente e progetto.

## State machine

- `COMPLETED`: dossier presente, finding bloccanti assenti; eligibility state `ELIGIBLE`,
  `NOT_ELIGIBLE` oppure `NOT_DETERMINABLE`.
- `BLOCKED`: dossier assente e almeno un finding statico e sanitizzato.

## Proiezione del dossier

Identità e tracciabilità includono schema/contratto, dossier ID deterministico, caso,
valutazione, misura, Rule Pack, timestamp, data di riferimento, efficacia e digest. La
sintesi copia l'esito aggregato e ricostruisce conteggi e regole bloccanti. `FAIL` implica
`NOT_ELIGIBLE`; `UNKNOWN` o `CONFLICT` implicano `NOT_DETERMINABLE`; senza stati irrisolti
l'esito è `ELIGIBLE`, salvo il caso upstream di sole regole `NOT_APPLICABLE`, che resta
`NOT_DETERMINABLE`. ID dossier, scope, periodo, hash, conteggi e checklist devono essere
coerenti anche quando il digest è stato ricalcolato.

Ogni regola genera un `RequirementFinding` ordinato con identità/versione/hash, titolo,
fact path, stato, fase, reason code, messaggio esatto, riferimenti normativi completi,
evidenze, indicatore hard e classificazione operativa chiusa:

| Rule state | Classificazione |
|---|---|
| `PASS` | `SATISFIED` |
| `FAIL` | `NOT_SATISFIED` |
| `UNKNOWN` | `INFORMATION_REQUIRED` |
| `CONFLICT` | `CONFLICT_REQUIRES_REVIEW` |
| `NOT_APPLICABLE` | `NOT_APPLICABLE` |

La checklist associa `FAIL` alla verifica del requisito non soddisfatto, `UNKNOWN`
all'acquisizione dell'informazione e `CONFLICT` alla risoluzione dell'evidenza conflittuale.
Ogni azione conserva `rule_id` e fact path; `PASS` e `NOT_APPLICABLE` non generano azioni.

## Evidence inventory, privacy e minimizzazione

L'inventario contiene solo `evidence_id`, fact path, source type, eventuali document ID e
versione, ed extraction method. Contenuto documentale, OCR, binari e valori osservati non
entrano nell'inventario né nel Markdown. Il renderer mostra esclusivamente questi metadati.
Gli evidence ID sono globalmente unici. `available_evidence_ids` proviene dal runtime report
rivalidato e coincide esattamente con gli ID dell'inventario, che contiene tutte e sole le
evidenze disponibili nel Case Snapshot. Gli ID usati, di applicabilità o conflittuali devono
essere un sottoinsieme degli ID disponibili: un'evidenza può essere disponibile senza essere
usata. Source type, identità documento e metodo di estrazione rispettano la matrice del
contratto Evidence upstream.

## Canonicalizzazione e hash

La proiezione hash elenca esplicitamente tutti i campi semantici. È serializzata con il JSON
canonico AFOS (`sort_keys`, separatori compatti, UTF-8, nessun float/non-finite) dentro un
envelope domain-separated `pre-eligibility-dossier`, quindi sottoposta a SHA-256. Solo
`pre_eligibility_dossier_sha256` è escluso perché autoriferito. Gli ordini di requirement,
azioni e inventario sono semantici e validati; riferimenti presentati nel Markdown sono
deduplicati e ordinati senza cambiare l'artifact.

## Markdown e limiti intenzionali

Il renderer è deterministico, fa escaping di pipe, backtick, backslash e newline nei dati,
mantiene distinti i tre eligibility state e termina con una sola newline. L'output è limitato
a 200.000 byte UTF-8. Il contratto accetta al massimo 100 regole, 1.000 evidenze, 100 azioni
e 20 finding bloccanti; tutte le collezioni pubbliche immutabili sono tuple built-in. Il
limite azioni coincide con quello delle regole perché ogni regola genera al massimo
un'azione.

La neutralizzazione distingue testo normale, list item, inline code e celle. `<`, `>`, `&`,
backslash, backtick, pipe, parentesi, parentesi quadre, asterisco, underscore e marker di
heading/blockquote diventano entità; CR/LF diventano spazi. Nessun dato controllabile può
introdurre HTML, link, sezioni, quote, code fence o un falso blocco “Esito”.

La coerenza del digest attesta integrità della proiezione, non autenticità esterna, che
dipende dalla custodia e autenticazione server-side di snapshot, release e relativi digest.

Il v0 non genera PDF, non persiste dossier, non espone API e non sostituisce la decisione
amministrativa. Un handoff futuro aggiungerà rendering PDF, persistenza/API e revisione e
rilascio umano obbligatori senza modificare la semantica della valutazione.

## Measure binding v0

Il dossier richiede uguaglianza esatta di `measure_id` e `measure_version` lungo
snapshot, executable pack, evaluation, runtime report, dossier e relativa sezione
scope. Un mismatch blocca prima della costruzione e non produce dossier o Markdown
parziali.
