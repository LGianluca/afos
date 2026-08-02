# Server-Controlled Registry Adapter v0

## Scopo

L'adapter configura la Pre-Eligibility API con un singolo
`RulePackReleaseRegistryV0` locale e immutabile. Non costituisce un registry
persistente o editoriale: è un boundary di bootstrap per uno snapshot già prodotto e
approvato fuori da questa slice.

```text
AFOS_RULE_PACK_RELEASE_REGISTRY_PATH
  -> Path assoluto server-controlled
  -> lettura binaria bounded una volta
  -> restricted JSON
  -> Pydantic strict + preflight + round-trip
  -> StaticRegistryProvider
  -> router e OpenAPI isolati per app
```

## Boundary filesystem e JSON

Il limite è `MAX_REGISTRY_FILE_BYTES = 8 * 1024 * 1024`. Il loader legge al massimo
un byte oltre il limite e rifiuta il payload prima del parsing. Il path deve essere
assoluto, non blank e privo di NUL. File mancanti, directory, file non regolari,
symlink, junction e reparse point sono rifiutati senza includere il path nell'errore.

Il path viene controllato insieme ai suoi ancestor, quindi aperto una sola volta con
`os.open` read-only, binary e close-on-exec quando disponibili, usando `O_NOFOLLOW`
dove supportato. Il descriptor è verificato con `fstat`: deve essere regular, privo di
attributi reparse e avere la stessa identità stabile (`st_dev`, `st_ino`) dei metadata
`lstat` acquisiti prima e dopo l'apertura. Discordanze o sostituzioni osservabili sono
`FILE_UNSAFE`. La lettura bounded usa esclusivamente quel descriptor, sempre chiuso;
il path non viene riaperto.

Il documento deve essere UTF-8 strict senza BOM e contenere un solo JSON object.
Duplicate key a ogni livello, costanti non finite, JSON vuoto, malformed o con
trailing content sono rifiutati. Seguono validazione strict di
`RulePackReleaseRegistryV0`, preflight bounded esistente e round-trip JSON autonomo.
I validator esistenti verificano `registry_sha256` e tutti i binding annidati.
Una visita iterativa bounded del JSON già decodificato rifiuta inoltre float non
finiti prodotti da overflow numerico, come `1e999`, prima di Pydantic.

Gli error code sono chiusi: `CONFIGURATION_MISSING`, `PATH_INVALID`,
`FILE_UNAVAILABLE`, `FILE_UNSAFE`, `FILE_TOO_LARGE`, `UTF8_INVALID`,
`UTF8_BOM_FORBIDDEN`, `JSON_INVALID` e `REGISTRY_INCOHERENT`. Messaggi del sistema
operativo, path, contenuto e dettagli Pydantic non attraversano il boundary.

## Composition e lifecycle

`create_app(registry=None)` costruisce una nuova app, una nuova dependency e una cache
OpenAPI per invocazione. Senza registry conserva `/health` e fa fallire il dossier con
il 500 statico esistente. Con un registry costruisce un provider frozen che restituisce
sempre lo stesso snapshot rivalidato.

`create_configured_app(environ=None)` legge una sola volta
`AFOS_RULE_PACK_RELEASE_REGISTRY_PATH`, carica il file e delega a `create_app`. Mapping
espliciti rendono i test indipendenti da `os.environ`. Configurazione assente o
invalida interrompe il bootstrap; non esiste fallback al provider non configurato.

Il file non viene riaperto durante le request. Modifiche successive diventano
osservabili soltanto dopo un nuovo bootstrap. Non esistono watcher o hot reload.

## Trust boundary e limiti intenzionali

Il deployment deve predisporre un regular file locale con ownership e permessi
adeguati e sostituirlo atomicamente tra riavvii. Queste policy non sono rese portabili
nel codice v0. I digest garantiscono integrità e binding ma non autenticità: una
sostituzione coerentemente re-hashata richiederà una futura root of trust esterna.

Sono fuori scope registry persistente, database, rete, firma, revoca, tenant
authorization, endpoint amministrativi e creazione o approvazione di release.
