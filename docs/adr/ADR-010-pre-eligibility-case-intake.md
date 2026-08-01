# ADR-010 — Pre-Eligibility Case Intake v0

- Stato: Accepted
- Data: 2026-08-01

## Contesto

Il Draft Rule Pack Boundary produce regole editoriali strutturalmente valide ma
`DRAFT / UNVALIDATED / NOT_EXECUTABLE`. Il runtime esistente riceve invece un
`FactSet` e un `EvaluationContext` già preparati, senza definire come un caso
aziendale, le sue evidenze e il pack draft debbano essere legati prima di una futura
valutazione.

Serve un trust boundary separato che prepari una fotografia riproducibile del caso.
La preparazione non deve approvare interpretazioni, rendere eseguibile il pack o
anticipare un esito di ammissibilità.

## Decisione

Introduciamo la funzione pura
`prepare_pre_eligibility_case(draft_validation, intake)`. Entrambi gli input Pydantic
sono non fidati e attraversano un round-trip JSON reale. Il boundary ricomputa il
semantic hash del pack, rivalida il catalogo delle compiled rule e ammette soltanto i
fact path e i tipi derivati da quel catalogo. La rivalidazione ricostruisce anche la
catena esatta fonte → interpretazione → riferimento normativo della regola, inclusi
versioni e locator, e confronta integralmente i warning draft statici attesi.

L'intake usa DTO chiusi e tipizzati per identità, tempo, document catalog, facts,
observation ed evidence. Il catalogo documentale contiene solo metadati minimi e hash,
mai byte, OCR, prompt, path o URL temporanei. Gli evidence ID sono unici nell'intero
caso; le evidenze documentali devono risolvere esattamente ID e versione.

Un fact assente è lecito e resta assente dal `FactSet`. Un path estraneo, un tipo
errato, un riferimento documentale incoerente o una violazione temporale blocca
l'intero intake. Più observation coerenti o discordanti vengono conservate senza
risoluzione: l'eventuale `CONFLICT` appartiene a una futura valutazione.

La snapshot contiene `FactSet`, `EvaluationContext`, catalogo atteso, path presenti e
mancanti e tre digest domain-separated: document catalog, FactSet e snapshot. La
proiezione del FactSet riusa il contratto hash runtime esistente. Tutte le collezioni
set-like sono ordinate prima della costruzione e il modello pubblico rivalida
autonomamente ordine, limiti, binding e hash.

Gli unici stati sono:

```text
READY   = snapshot presente + zero blocking finding
BLOCKED = snapshot assente  + almeno un blocking finding
```

I finding hanno reason code chiusi e messaggi statici. Non incorporano valori, path,
identificatori ricevuti, eccezioni o stack trace.

## Conseguenze

La preparazione è deterministica e non legge filesystem, rete, database, environment,
clock o random. Non chiama Rule Engine, candidate preparation, test runner, publication
policy, approval, release o runtime evaluation. Gli hash attestano coerenza e
integrità, non autenticità, autorizzazione tenant o approvazione normativa.

La snapshot conserva il periodo efficace del pack e lo rivalida autonomamente rispetto
ad `as_of`; anche `received_at` dei documenti non può superare `prepared_at`. I path di
predicate applicability partecipano al catalogo con un ruolo esplicito e vengono
bloccati quando il tipo non è derivabile in modo univoco. I DTO applicano inoltre
`maxItems` assoluti poco superiori ai limiti operativi per rendere bounded anche il
parsing pre-boundary.

Il v0 non seleziona observation attive, non gestisce sospensioni o chiusure anticipate,
non acquisisce documenti e non valuta regole. Persistenza, API HTTP, tenancy,
autorizzazione, ingestion, revisione umana del dossier e collegamento a un pack
rilasciato restano incrementi separati.
