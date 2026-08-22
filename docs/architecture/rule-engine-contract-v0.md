# Rule Engine contract v0

## Scopo e confini

Il Rule Engine v0 produce decisioni deterministiche per fatti strutturati e regole
normative già approvate. Non estrae fatti, non interpreta fonti, non risolve conflitti,
non assegna probabilità e non accede a database, rete, LLM o strumenti esterni.

L'engine riceve dal chiamante:

- una `Rule` immutabile;
- un `FactSet` contenente le osservazioni attive;
- un `EvaluationContext` con `evaluation_id` e data `as_of`.

Non genera identificatori o timestamp. A parità di input produce lo stesso payload.

## Modelli

### EvaluationContext

- `evaluation_id`: identificatore stabile fornito dal chiamante;
- `as_of`: data usata per determinare la vigenza della regola.

### EvidenceRef

Identifica la provenienza di una singola osservazione:

- `evidence_id` e `source_id`;
- `source_type`: `DOCUMENT`, `HUMAN_DECLARATION` o `OFFICIAL_REGISTRY`;
- `document_id`, `document_version`, `page` e `locator`;
- `extraction_method`: `HUMAN_DECLARED`, `DOCUMENT_EXTRACTED`, `HUMAN_VERIFIED`
  o `REGISTRY_IMPORTED`.

Per una fonte `DOCUMENT`, `document_id` e `document_version` sono obbligatori e deve
essere presente almeno uno tra `page` e `locator`.

La combinazione tra tipo di fonte e metodo di estrazione è chiusa:

| `source_type` | `extraction_method` ammessi |
|---|---|
| `DOCUMENT` | `DOCUMENT_EXTRACTED`, `HUMAN_VERIFIED` |
| `HUMAN_DECLARATION` | `HUMAN_DECLARED`, `HUMAN_VERIFIED` |
| `OFFICIAL_REGISTRY` | `REGISTRY_IMPORTED`, `HUMAN_VERIFIED` |

Per fonti diverse da `DOCUMENT`, `document_id`, `document_version` e `page` devono
essere assenti. `locator` può identificare una dichiarazione o un record non
documentale.

### Observation e Fact

Una `Observation` contiene un valore tipizzato o null, una `EvidenceRef`, un
`observed_at` con timezone esplicita, un'eventuale `effective_date` e una
`observation_version`.

Un `Fact` identifica un claim tramite un `path` stabile e contiene zero o più
osservazioni. Un `FactSet` non ammette path duplicati. Il chiamante fornisce soltanto
le osservazioni attive: l'engine non applica precedenze, confidence score o regole di
superseding.

### Rule

Una regola separa:

- `rule_version`: versione semantica immutabile;
- `lifecycle_status`: `DRAFT`, `IN_REVIEW`, `APPROVED` o `RETIRED`;
- `binding_level`: `UNVALIDATED` o `VALIDATED`;
- `effective_from` ed eventuale `effective_to`, con estremi inclusivi;
- identificatore, titolo, severity, predicato, applicabilità, messaggi e riferimenti
  normativi.

`rule_version` usa il formato SemVer semplice `MAJOR.MINOR.PATCH`, con sole cifre in
ciascun segmento.

Nel v0 l'unica severity ammessa è `HARD`. Una regola è eseguibile soltanto quando è
`APPROVED`, `VALIDATED`, ha almeno un riferimento normativo e nessun campo del
riferimento (`source_id`, `source_version`, `locator`) è `PENDING`.

Una regola non eseguibile viene rifiutata con `RuleNotExecutableError`: non produce
un risultato decisionale. Una configurazione operatore/expected incompatibile viene
rifiutata durante la validazione Pydantic.

### Qualified evidence policy

Una `Rule` può dichiarare due allowlist opzionali e indipendenti di coppie esatte
`(source_type, extraction_method)`: `applicability_evidence_policy` per il predicato
di applicabilità e `requirement_evidence_policy` per il requisito principale. La
prima è vietata con applicability `always`.

Le coppie sono uniche e ordinate canonicamente. Il matching non produce un prodotto
cartesiano. Se una qualsiasi osservazione attiva non è ammessa, il fatto intero
produce `UNKNOWN / EVIDENCE_NOT_QUALIFIED`, nello stage interessato, conservando negli
ID usati tutte le evidenze esaminate. Un fatto mancante mantiene `MISSING_FACT`; per un
fatto presente la qualifica precede null, conflitto e type mismatch.

I campi assenti preservano il comportamento e le preimage legacy. Il contratto
completo, inclusi separazione delle posizioni e propagazione negli hash, è in
[`qualified-rule-evidence-policy-v0.md`](qualified-rule-evidence-policy-v0.md).

### Applicability

Sono ammesse soltanto due forme:

- `always`;
- `predicate`, con un singolo `fact_path`, operatore e valore atteso tipizzato.

Non sono ammessi alberi ricorsivi o combinazioni `AND`, `OR` e `NOT`.

### RuleResult

Il risultato comprende `evaluation_id`, `as_of`, rule ID/versione, stato, reason code,
severity, messaggio, observed ed expected utilizzabili, evidence ID usati o
conflittuali e riferimenti normativi.

`evaluation_stage` identifica il punto raggiunto dalla valutazione:

- `TEMPORAL`: controllo del periodo di efficacia;
- `APPLICABILITY`: valutazione del predicato di applicabilità;
- `REQUIREMENT`: valutazione del requisito principale.

`applicability_evidence_ids` conserva separatamente le evidenze che hanno determinato
l'applicabilità. `used_evidence_ids` è l'unione ordinata e senza duplicati delle
evidenze di applicabilità e del requisito principale, incluse eventuali evidenze
conflittuali. `conflicting_evidence_ids` identifica il sottoinsieme discordante.

Gli ID delle evidenze devono essere unici e ordinati. Applicability e conflicting ID
devono essere sottoinsiemi degli ID usati. `PASS` e `FAIL` richiedono observed non null,
almeno un `used_evidence_id`, non possono contenere evidenze conflittuali e possono
esistere soltanto nello stage `REQUIREMENT`. Anche `NULL_VALUE` e `TYPE_MISMATCH`
richiedono evidenza. `APPLICABILITY_NOT_MET` richiede evidenza di applicabilità;
`APPLICABILITY_UNDETERMINED` può esserne privo soltanto quando il fatto è completamente
mancante. Un `CONFLICT` richiede almeno due evidence ID, inclusi negli ID usati.

Ogni `RuleResult` richiede almeno un riferimento normativo e tutti i riferimenti devono
essere completi secondo `NormativeReference.is_complete`. Non può quindi esistere un
risultato decisionale con fonte assente o `PENDING`. Rule ID, SemVer, reason code e
stage vengono validati anche quando il risultato è costruito direttamente.

### AggregateResult

Il risultato aggregato comprende contatori dei cinque stati, regole bloccanti,
unknown, conflittuali e applicabili, oltre a `total_rules` ed `evaluated_rule_ids`.
Tutte le liste di ID sono uniche e ordinate per rule ID.

`applicable_rule_ids` contiene esclusivamente risultati arrivati allo stage
`REQUIREMENT`. Una regola fermata da applicabilità false, unknown o conflict non è
dichiarata applicabile. Una regola con applicabilità true e fatto principale missing,
null, incompatibile o conflittuale è invece applicabile perché ha raggiunto lo stage
del requisito.

Il modello verifica che i contatori sommino a `total_rules`, che gli ID valutati siano
completi e che tutte le liste di riepilogo siano sottoinsiemi degli ID valutati. Valida
inoltre la coerenza tra aggregate state, aggregate reason code e liste bloccanti.
Poiché v0 ammette soltanto severity `HARD`, `counts.failed > 0` implica sempre
`NOT_ELIGIBLE / HARD_FAIL_PRESENT` e un blocking ID per ogni fail. `ELIGIBLE` e
`NOT_DETERMINABLE` richiedono invece zero fail e nessun blocking rule ID. Questa
precedenza è un'invariante del modello pubblico, non soltanto dell'aggregatore.

## Valori tipizzati

Sono ammessi soltanto `string`, `boolean`, `integer`, `decimal` e `date`.

- Le stringhe non vengono normalizzate.
- Un boolean non è un integer.
- Un decimal esterno è una stringa base 10 canonica, senza esponente, convertita
  esplicitamente in `Decimal`; float, NaN e infinito sono vietati.
- Una date esterna usa esattamente `YYYY-MM-DD` ed è convertita esplicitamente in
  `date`.
- Non avvengono conversioni tra tipi.
- Un valore osservato è sempre scalare.
- Solo `in` accetta una sequenza expected, che deve essere non vuota e omogenea.

I testi obbligatori vengono controllati con `strip` senza modificare il valore. Messaggi
della regola, titolo, versione dell'osservazione e campi del riferimento normativo
rifiutano quindi stringhe vuote o composte soltanto da spazi, tab o newline, ma
conservano eventuale whitespace significativo di un testo non blank.

Per supportare il round-trip Python, `DecimalValue` accetta anche un oggetto `Decimal`
finito e `DateValue` un oggetto `date` che non sia `datetime`. La serializzazione JSON
di Decimal usa sempre notazione base 10 senza esponente; quella delle date usa
`YYYY-MM-DD`. Sono supportati e testati entrambi i round-trip
`model_validate(instance.model_dump())` e
`model_validate_json(instance.model_dump_json())`.

## Matrice degli stati

| Stato | Semantica | Stage e reason code ammessi |
|---|---|---|
| `PASS` | Regola applicabile, fatto univoco e tipizzato, predicato vero | `REQUIREMENT / PREDICATE_SATISFIED` |
| `FAIL` | Regola applicabile, fatto univoco e tipizzato, predicato falso | `REQUIREMENT / PREDICATE_NOT_SATISFIED` |
| `UNKNOWN` | Dato assente, null, incompatibile o applicabilità non determinabile | `REQUIREMENT / MISSING_FACT`, `NULL_VALUE`, `TYPE_MISMATCH`; oppure `APPLICABILITY / APPLICABILITY_UNDETERMINED` |
| `NOT_APPLICABLE` | Applicabilità definitivamente falsa o regola non vigente ad `as_of` | `APPLICABILITY / APPLICABILITY_NOT_MET`; oppure `TEMPORAL / RULE_OUTSIDE_EFFECTIVE_PERIOD` |
| `CONFLICT` | Osservazioni attive valide ma discordanti | `APPLICABILITY` o `REQUIREMENT / EVIDENCE_CONFLICT` |

Gli stati sono mutuamente esclusivi. La mancanza del fatto principale non genera mai
`NOT_APPLICABLE`. Osservazioni dello stesso tipo e valore non sono in conflitto;
osservazioni discordanti producono `CONFLICT` e tutti i relativi `evidence_id`.

## Matrice tipi/operatori

| Operatore | Observed | Expected | Semantica |
|---|---|---|---|
| `equals` | scalare | scalare dello stesso tipo | uguaglianza esatta |
| `not_equals` | scalare | scalare dello stesso tipo | disuguaglianza esatta |
| `exists` | scalare non null | assente | `PASS`; missing/null è `UNKNOWN` |
| `in` | scalare | sequenza non vuota e omogenea dello stesso tipo | membership esatta |
| `gte` | integer, Decimal o date | scalare dello stesso tipo | confronto inclusivo |
| `lte` | integer, Decimal o date | scalare dello stesso tipo | confronto inclusivo |

Un tipo osservato incompatibile produce `UNKNOWN / TYPE_MISMATCH`. Una configurazione
di regola incompatibile non è valutabile e viene rifiutata in validazione. Nessuna
eccezione Python di confronto costituisce un normale esito decisionale.

## Ordine di valutazione

1. Eseguibilità: lifecycle, binding e riferimenti normativi.
2. Validità temporale alla data `as_of`.
3. Applicabilità.
4. Disponibilità del fatto principale.
5. Conflitto tra osservazioni.
6. Compatibilità dei tipi.
7. Predicato principale.

Gli estremi `effective_from` ed `effective_to` sono inclusivi. Una regola eseguibile
ma fuori periodo produce `NOT_APPLICABLE / RULE_OUTSIDE_EFFECTIVE_PERIOD`.

## Aggregazione

Gli unici esiti aggregati sono `ELIGIBLE`, `NOT_ELIGIBLE` e `NOT_DETERMINABLE`.
La precedenza è:

1. almeno un `HARD FAIL`: `NOT_ELIGIBLE / HARD_FAIL_PRESENT`;
2. altrimenti almeno un `UNKNOWN` o `CONFLICT`:
   `NOT_DETERMINABLE / UNRESOLVED_RULE_RESULTS`;
3. altrimenti almeno un `PASS` e tutti gli altri `NOT_APPLICABLE`:
   `ELIGIBLE / ALL_APPLICABLE_RULES_PASSED`;
4. tutte le regole `NOT_APPLICABLE`:
   `NOT_DETERMINABLE / NO_APPLICABLE_REQUIREMENTS`;
5. insieme vuoto: `NOT_DETERMINABLE / NO_RULE_RESULTS`.

Un hard fail resta conclusivo anche in presenza di unknown o conflict, che restano
elencati nel riepilogo. L'aggregazione ordina gli input per rule ID, rifiuta rule ID
duplicati e rifiuta risultati appartenenti a un altro evaluation context.
`evaluated_rule_ids` elenca tutti gli input ordinati; `applicable_rule_ids` elenca solo
quelli con `evaluation_stage = REQUIREMENT`.

## Invarianti fail-closed

- Missing, null, conflitto e type mismatch non producono `PASS`.
- Una singola osservazione attiva non qualificata rende l'intero fatto `UNKNOWN`.
- Nessun `PASS` o `FAIL` può esistere senza evidenza usata.
- Nessun `RuleResult` può esistere senza almeno un riferimento normativo completo.
- La presenza di un hard fail rende obbligatorio l'esito aggregato `NOT_ELIGIBLE`.
- Tutte le stringhe obbligatorie devono essere non blank.
- Nessuna coercizione o normalizzazione implicita.
- I payload decisionali vietano campi extra e sono immutabili.
- Float e date invalide vengono rifiutati.
- L'engine non risolve evidenze discordanti.
- L'engine non interpreta norme e non accetta output LLM come decisione.
- Una regola non approvata, non validata o priva di fonti complete non viene valutata.

## Confine dei Rule Pack

Il caricamento editoriale DRAFT è definito in
[`draft-rule-pack-boundary-v0.md`](draft-rule-pack-boundary-v0.md). Il boundary converte
esplicitamente i DTO YAML nel modello `Rule`, ma restituisce soltanto regole
`DRAFT / UNVALIDATED` e non abilita l'esecuzione. Publication gate e test vector restano
separati dal Rule Engine.

## Funzionalità rinviate

- publication gate ed esecuzione dei test vector dei Rule Pack;
- migrazione e rilascio di `GEO-001.yaml`;
- severity diverse da `HARD` e outcome `CONDITIONAL`;
- operatori logici, regex, range, arithmetic e valori osservati lista;
- priorità, affidabilità, risoluzione e superseding delle fonti;
- selezione temporale automatica delle osservazioni;
- database, API HTTP, OCR, LLM, dossier e interfaccia utente.
