# Contratto di generazione: diagnosi v2 e correzione v3

Base `b0aef63d8bf646abdf675bf09246987f35860cca`, PR #74.
Cattura reale `semantic-comparison-v2-01`, confronto v2 / prompt v0.4.
Nessuna inferenza, grant, ricerca, acquisizione o intervento sui processi runtime
per questa correzione. I validatori v2 e del report pubblico restano invariati.

## Schema richiesto, supporto dichiarato, comportamento osservato

La richiesta effettiva conservata usa `response_format.type=json_schema`,
`json_schema.name=SemanticComparison`, `strict=true`; routing
`only=[streamlake/fp8]`, `allow_fallbacks=false`, `require_parameters=true`.
Lo schema e identico a `SemanticComparison.model_json_schema()` alla base.

| Requisito | Schema effettivamente inviato v2 | Altri controlli v2 |
| --- | --- | --- |
| Massimo 14 fatti totali | Assente. `claims.maxItems=10`, limiti separati per altre liste; nessun `maxItems=14` aggregato | Prompt e `SemanticOpportunity.public_fact_limit`, validatore Pydantic `after`, non esportato in JSON Schema |
| ID appartenenti al catalogo | Assente. `evidence_ids.items={type:string}`, massimo 4 riferimenti (minimo 1 per date), senza enum | Prompt e risoluzione locale contro il catalogo ricostruito |
| Date documentate, pertinenza, eccezioni | Tipo data e struttura, non supporto del contenuto | Token-data e integrita deterministici; interpretazione e completezza al modello/revisione |

Il [catalogo provider conservato](../../evaluation/openrouter/v0/paid-catalog-observation.json)
va letto come osservazione storica: StreamLake elenca `response_format` e
`structured_outputs`. Non contiene una certificazione per ogni keyword JSON
Schema. Non e stato interrogato nuovamente. `strict` e `require_parameters`
esprimono la richiesta del client; HTTP 200 ne documenta l'accettazione, non
dimostra da solo constrained decoding o rispetto di tutti i vincoli.

La risposta reale HTTP 200 / `finish_reason=stop` contiene 15 fatti, 17 riferimenti,
di cui 3 occorrenze di 2 ID inesistenti. Il confronto fallisce localmente per
`public fact limit`, prima della risoluzione. Il report e un PARTIAL valido con
sole fonti e zero opportunita, non un confronto riuscito.

La regressione ricrea solo i tipi/campi esportati, senza il validatore aggregato:
il JSON Schema risultante e esattamente quello catturato e accetta il JSON reale.
Il modello v2 originale continua invece a rifiutarlo. Non e un validatore JSON
Schema generale, ma una verifica riproducibile dei vincoli di questo schema.
Questi errori quindi non dimostrano disobbedienza del provider a limiti che non
erano nello schema. Rimane osservata la mancata adesione alle istruzioni testuali.

## Correzione limitata al contratto di generazione

`afos.opportunity-comparison/v3`, prompt `opportunity-comparison-v0.5`:

- Una lista `facts` per opportunita, `minItems=1`, `maxItems=14`. Ogni elemento
  ha `kind`; date e fatti testuali hanno forme distinte. Il limite ora comprende
  esplicitamente date, beneficiari e qualificazioni temporali.
- `generation_schema(catalog)` genera il tipo Pydantic per quella esecuzione.
  Tutti gli `evidence_ids.items` riferiscono un unico `$defs.EvidenceId` con enum
  esattamente uguale agli ID del catalogo, anche negli elementi data. Lo stesso
  tipo viene inviato dai due adapter e usato per validare la risposta localmente.
- Catalogo vuoto: solo liste di riferimenti vuote, nessun fatto-data. Resta
  rappresentabile un fatto UNVERIFIED; non si inventa un identificativo segnaposto.
- Proiezione uno-a-uno nei gruppi v2, poi i validatori esistenti: nessun taglio,
  deduplicazione o correzione di ID. Due date dello stesso ruolo causano rifiuto,
  mai sovrascrittura. Anche i limiti dei sottogruppi v2 rimangono fail-closed.
  Questi limiti per gruppo e l'unicita del ruolo data restano locali e nel prompt:
  non si afferma che siano vincoli dello schema v3.
- Catalogo v1, risoluzione letterale fonte/versione/offset, date/as_of,
  ufficialita, UNKNOWN e CONFLICT e report pubblico non cambiano. Nessuna
  migrazione di report persistiti, nessun fallback da v3 a output v2.

La lista unica evita di assegnare quote arbitrarie di capienza ai singoli gruppi
o aumentare il limite pubblico. Il prompt vieta di aggregare fatti per aggirarlo
e richiede di segnalare lacune senza eliminare condizioni essenziali. Queste
istruzioni non certificano che il modello abbia estratto tutti i fatti necessari.

Il payload simulato sulle stesse fonti e con lo stesso as_of e 44.602 byte
(v2 reale: 44.470), sotto il limite serializzato invariato di 100.000 byte.
L'enum condiviso evita di duplicare gli ID in ogni tipo. La modalita configurabile
`json_object` continua a imporre solo JSON al provider: in quella modalita schema
e enum sono nel prompt e nella validazione locale, non in `response_format`.
Nessuna configurazione e stata cambiata. Il rispetto remoto del nuovo schema non
e stato provato e non si deduce dai test con trasporto simulato.

## Verifica semantica separata sulla cattura

| Affermazione v2 | Integrita dei riferimenti | Valutazione semantica offline |
| --- | --- | --- |
| Apertura 13/10/2026 e chiusura 29/10/2028 | ID valido, entrambe le date nel proprio estratto | Riferite alla Linea A, supportate; apertura futura rispetto all'as_of, non OPEN |
| Beneficiari, processo produttivo attivo, sede Piemonte, mid-cap solo green | ID valido | Requisiti principali recuperati rispetto a v1; processo attivo e sede ancora aggregati |
| Promozione Regione e gestione Finpiemonte | ID valido | Estratto dei beneficiari insufficiente a stabilire i ruoli |
| Copertura 100%, ripartizione 70/30, contributo | ID valido | Estratto investimenti privo di questi contenuti: non pertinente |
| Una domanda per linea con eccezione territoriale | ID validi | Omesse eccezioni per rigetto prima della concessione e rinuncia, presenti negli estratti |
| Chiude anticipatamente **solo** se fondi esauriti | ID valido | Non supportata: facolta di sospensione temporanea trasformata in chiusura; esclusivita inventata; omessa fase di esaurimento |
| Investment, amounts, DNSH/incentivazione | 3 riferimenti inesistenti | Nessuna sostituzione con ID simili o con evidenze di altre claim |

Il catalogo omette 1.939 caratteri del testo conservato di s1; tali omissioni non
spiegano questi errori, perche gli estratti discussi erano disponibili. UNKNOWN
non fu derivato nel percorso reale: il validatore strutturale si arresto prima.
Un test negativo esplicitamente sintetico mostra che un'affermazione esclusiva
non sostenuta puo ancora superare i controlli deterministici con un ID valido.
Non viene presentato come successo semantico. Pertinenza, ruolo della data,
completezza delle eccezioni ed esclusivita restano criteri di revisione umana/modello.

## Riproduzione offline e verifiche

Originali completi fuori Git in
`%LOCALAPPDATA%/AFOS/openrouter-dev/semantic-comparison-v2-01`.
Hash SHA256 risposta:
`b666fb41bfd74521b78a053e9fc215ef7b279d060b10be6cdb8c6a6176ba9fda`.
La fixture di regressione conserva JSON modello, schema e catalogo pubblico,
senza credenziali, headers o conversazione. Gli output v3 costruiti sono
esplicitamente sintetici e separati dalla risposta storica non modificata.

```powershell
python scripts/generation_contract_offline.py `
  --capture "$env:LOCALAPPDATA/AFOS/openrouter-dev/semantic-comparison-v2-01" `
  --output artifacts/generation-contract-offline-NEW
```

Solo MockTransport, nessuna configurazione/chiave/ledger letto o scritto. Il replay
v2 usa il metodo congelato v2/v0.4 e richiede uguaglianza byte per byte della
richiesta/risposta. Conserva l'errore originale e lo stesso report salvo i due
timestamp dell'esecuzione del replay. Le prove sintetiche v3 verificano schema
effettivo, enum, citazioni esatte, PARTIAL/UNKNOWN, rifiuto di 15 fatti e ID inventati.

Verifiche eseguite: 145 test API mirati (144 iniziali piu il caso di errore
di proiezione); dopo l'aggiunta delle asserzioni sul wire,
8 casi dei due adapter; 181 boundary; 11 test probe. Nessuna full suite locale.
Il controllo CI completo del nuovo diff resta da eseguire in CI; nessuna inferenza
e autorizzata implicitamente da questi risultati. Budget e ledger invariati.

## Correzione del gate script CI 34249458813

Il run era sullo SHA `437b6a62029bd775a57c7cafa5625421327bc50c`.
Installazione, Ruff e pr-ready harness passavano; il primo step fallito era
`python -m unittest discover -s ../../scripts -p "test_*.py"`, da `apps/api`.
Pytest API era saltato. I messaggi di errore simulati dai test dell'harness
(`SystemExit(7)`, executable unavailable) non erano la causa del fallimento.

Due test FullCapture fornivano ancora la fixture sintetica v2 al confronto v3:
la risposta veniva correttamente rifiutata prima della risoluzione, producendo
un report con sole fonti, anziche raggiungere il percorso positivo o il controllo
negativo CONFLICT. Anche il helper full-smoke salvava e verificava ancora lo
schema statico v2. Il precedente controllo mirato ai soli test probe non copriva
questa integrazione.

Correzione confinata agli script: fixture sintetica v3; CONFLICT negativo ancora
con una sola evidenza distinta; cattura del tipo esatto passato a `_structured`
per salvare lo schema e diagnosticare la risposta. Nessuna modifica ai validatori,
alle catture storiche o al contratto applicativo. Le regressioni confrontano lo
schema salvato con quello del catalogo e, in json_schema, con il wire effettivo;
verificano replay esatto anche in json_object, senza falsa diagnosi di schema v2.

Riproduzione locale dello stesso comando: 27 test, stessi due fallimenti prima
della correzione; 28 test passati dopo, incluso il nuovo caso json_object.
Nessuna full suite API locale, chiamata live, grant o accesso al ledger; nessun
intervento sui processi runtime.
