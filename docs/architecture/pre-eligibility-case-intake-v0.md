# Pre-Eligibility Case Intake v0

## Scopo e confini

Il contract trasforma una `DraftRulePackValidation` e un
`PreEligibilityCaseIntakeV0` in una `PreEligibilityCaseSnapshot` immutabile:

```text
DraftRulePackValidation + PreEligibilityCaseIntakeV0
                    ↓ prepare_pre_eligibility_case
PreEligibilityCaseSnapshot + FactSet + EvaluationContext
```

Il boundary prepara dati per una valutazione futura, ma non esegue regole e non rende
eseguibile il pack draft. È puro: nessun filesystem, rete, database, environment,
clock implicito, random o workflow editoriale/runtime.

## Input

`PreEligibilityCaseIntakeV0` è strict, frozen, extra-forbid e contiene:

- identità case, applicant e project;
- identità, versione e semantic hash del pack;
- `as_of`, `prepared_at` esplicito e `prepared_by`;
- un catalogo documentale opzionale;
- zero o più fact con observation tipizzate ed evidence-backed.

`prepared_at` accetta esclusivamente `YYYY-MM-DDTHH:MM:SSZ`. Non esiste un fallback al
clock di sistema. Gli altri timestamp richiedono timezone esplicita; gli hash li
rappresentano in UTC canonico.

I valori AFOS ammessi dai DTO sono string, boolean, integer, Decimal e date. Float,
NaN, infinito, datetime naive e coercizioni tra tipi sono vietati. Il pack Piemonte
restringe il catalogo effettivo ai 12 requirement fact path delle compiled rule: il
requisito dimensionale usa `string`, gli altri undici usano `boolean`. Per una
`PredicateApplicability` viene incluso anche il relativo fact path quando differente;
il binding snapshot conserva per ciascuna coppia regola/path i ruoli `REQUIREMENT` e/o
`APPLICABILITY`. Stesso path e stesso tipo vengono deduplicati, mentre un conflitto di
tipo o un operatore come `exists`, che non consente di derivare un tipo, blocca con
`RULE_CATALOG_INVALID`. Il catalogo è sempre derivato dalle regole rivalidate e non da
una seconda tabella hardcoded.

## Documenti ed evidenze

Ogni `CaseDocument` conserva soltanto:

- `document_id`, `document_version`, `document_type` e `media_type`;
- `content_sha256`, `received_at` e una `source_label` non sensibile.

Byte, OCR, testo estratto, prompt, path locali, URL e payload upstream non fanno parte
del modello. Document ID duplicati sono vietati, anche con versioni diverse.
`received_at` deve essere precedente o uguale al `prepared_at` esplicito del caso;
offset diversi che rappresentano lo stesso istante sono equivalenti.

`EvidenceRef` riusa la matrice chiusa `source_type` / `extraction_method` del Rule
Engine. Una fonte `DOCUMENT` deve indicare coordinate valide e risolvere esattamente
ID e versione nel catalogo. Una dichiarazione umana non può simulare coordinate
documentali. Gli evidence ID sono globalmente unici, non soltanto unici nel fact.

## Rivalidazione e binding draft

Il boundary considera non fidate anche istanze già validate:

```python
ValidatedModel.model_validate_json(supplied.model_dump_json())
```

Subclass, proxy, oggetti estranei, serializzazione ostile e istanze mutate bloccano
senza esporre dettagli. La draft validation deve avere report valido, zero errori,
manifest e hash, compiled rule non vuote e soli warning draft in allowlist:
`PUBLICATION_GATE_NOT_EVALUATED`, `TEST_VECTOR_CONTENT_NOT_EVALUATED` e
`INTERPRETATION_NOT_APPROVED`. Ogni warning atteso coincide esattamente anche per
`source_file`, `field_path`, messaggio statico e `rule_id`; modifiche o rimozioni
bloccano.

Il semantic hash del pack e ogni semantic hash di regola vengono ricalcolati. Manifest,
report, intake, declaration e compiled rule devono coincidere per identità, versione,
source binding e periodo efficace. Rule ID, coppie ID/versione e requirement fact path
del catalogo compiled sono unici; tutte le regole restano
`DRAFT / UNVALIDATED / NOT_EXECUTABLE`.

Il binding ricostruisce inoltre la catena normativa completa. Le fonti sono uniche per
`source_id/source_version`; ogni `InterpretationSourceRef` deve risolvere quella coppia;
la compiled rule deve riferire una interpretazione esatta del manifest; ogni suo
riferimento normativo deve coincidere per `source_id`, `source_version` e `locator` con
un source ref della stessa interpretazione. Measure binding, declaration, source hash
e artifact semantic digest devono restare coerenti.

## Temporalità

- `as_of` è la data effettiva o pianificata di presentazione e deve cadere nel periodo
  inclusivo del manifest;
- `observed_at` non può superare `prepared_at`;
- `effective_date`, se presente, non può superare `as_of`;
- `received_at` di ogni documento non può superare `prepared_at`;
- la snapshot conserva `pack_effective_from` e `pack_effective_to` e riapplica
  autonomamente il controllo inclusivo del periodo;
- sospensioni e chiusure anticipate non sono modellate nel v0.

## Preparazione e stato

Facts e observation sono ordinati rispettivamente per path ed evidence ID. Un fact
mancante non blocca: non compare nel `FactSet` ed è elencato in
`missing_fact_paths`. Più observation discordanti vengono conservate; il boundary non
le classifica come `CONFLICT`.

Un errore produce soltanto finding:

```text
READY   ⇔ snapshot presente e zero blocking finding
BLOCKED ⇔ snapshot assente e almeno un blocking finding
```

Non esiste una snapshot parziale. I reason code sono enum chiusi, i messaggi sono
statici, bounded e ordinati per code, senza input, dati sensibili o eccezioni.

## Limiti

| Risorsa | Limite |
|---|---:|
| Fact path | 100 |
| Observation | 1.000 |
| Evidence ID | 1.000 |
| Documenti | 100 |
| Finding | 1.000 |

Il catalogo del pack reale restringe il primo limite a 12. I limiti sono riapplicati
sia dal boundary sia dal modello snapshot. Lo schema Pydantic dell'intake espone
inoltre `maxItems` assoluti pre-boundary: 101 documenti, 101 facts e 1.001 observation
per singolo fact. Il limite operativo +1 arriva quindi al boundary e produce
`INPUT_LIMIT_EXCEEDED`; payload ancora maggiori falliscono la rivalidazione con
`INPUT_REVALIDATION_FAILED` prima della preparazione.

## Hash

Gli hash usano canonical JSON AFOS, SHA-256 e l'envelope `afos.sha256/v0` con artifact
type e schema version:

1. `case-document-catalog`, schema `afos.case-document-catalog/v0`;
2. `fact-set`, schema `afos.fact-set/v0`, riusando la proiezione runtime;
3. `pre-eligibility-case-snapshot`, schema
   `afos.pre-eligibility-case-snapshot/v0`.

Il digest snapshot include identità, tempo, periodo efficace del pack, pack binding,
cataloghi con ruoli fact espliciti, facts, context, path presenti/mancanti e i digest
componenti. L'ordine di collezioni set-like non cambia gli hash; ogni modifica
semanticamente rilevante sì. Nessuna proiezione passa attraverso float.

## Funzionalità rinviate

- selezione di un `ExecutableRulePack` autorizzato e attivo;
- selezione/superseding delle observation;
- ingestion documentale, OCR, LLM e fact extraction;
- database, API HTTP, tenancy e autorizzazione;
- scoring, dossier, revisione e rilascio umano.

## Handoff alla valutazione

La snapshot può essere passata al boundary puro
`evaluate_pre_eligibility_case(snapshot, executable_rule_pack)`, descritto in
[`pre-eligibility-evaluation-v0.md`](pre-eligibility-evaluation-v0.md). Il coordinatore
confronta `pack_semantic_sha256` con il `draft_pack_semantic_sha256` propagato nel pack
eseguibile, ricostruisce il catalogo dalle regole e invoca il runtime deterministico.

La selezione del pack resta responsabilità del chiamante. Il coordinatore non prova
autenticità esterna, attivazione della release o autorizzazione tenant; questi boundary
restano necessari prima dell'uso del futuro dossier.

## Measure binding v0

L'intake non contiene `measure_id` o `measure_version`: entrambi sono extra vietati.
La snapshot li acquisisce esclusivamente dal manifest della
`DraftRulePackValidation` rivalidata. Non sono ammessi default, fallback, `PENDING` o
equivalenze implicite con pack ID/versione. `measure_id` coincide con ogni compiled
rule; `measure_version`, non blank e lunga al massimo 100 caratteri, resta esclusiva
del manifest ed è preservata senza normalizzazione.

Entrambi i campi partecipano alla proiezione esplicita di
`case_snapshot_sha256`. Pur mantenendo il literal `/v0`, gli artifact legacy privi
dei campi sono rifiutati.

## Handoff registry-backed

La snapshot alimenta ora il coordinator registry-backed. `measure_id`,
`measure_version` ed `evaluation_context` sono le sole fonti della resolution request;
pack ID, versione e semantic hash restano binding obbligatori per verificare il
risultato, non criteri di fallback. L'API pubblica non accetta più un
`ExecutableRulePack` scelto dal client.
