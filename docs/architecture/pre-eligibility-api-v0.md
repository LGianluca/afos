# Pre-Eligibility API v0

## Responsabilità e contratto

`POST /v1/pre-eligibility/dossiers` coordina esclusivamente i contratti kernel
esistenti. Il request envelope chiuso è:

```json
{
  "schema_version": "afos.pre-eligibility-api-request/v0",
  "snapshot": {},
  "executable_rule_pack": {}
}
```

Snapshot e pack completi restano l'input temporaneo di questa API v0; evaluation e
dossier sono sempre prodotti dal server. Il kernel separato Rule Pack Release
Registry v0 ora definisce la risoluzione attendibile per misura, versione e `as_of`,
ma la sua integrazione nel boundary HTTP è intenzionalmente rinviata a una slice
successiva. L'outcome versionato contiene `status`,
`evaluation`, `dossier`, `markdown` e `blocking_findings`.

## State machine applicativa

- `COMPLETED`: evaluation completata, dossier e Markdown presenti, zero finding.
- `BLOCKED`: nessun artifact e almeno un finding statico, bounded e sanitizzato.

Un blocco della valutazione ferma dossier e renderer. Un blocco del dossier ferma
il renderer e scarta la valutazione. Un errore di rendering scarta tutti gli
artifact. L'outcome rivalida autonomamente queste invarianti e i binding principali.
Per un outcome `COMPLETED` il validator rigenera inoltre il Markdown dal dossier e
richiede uguaglianza esatta; gli errori del renderer sono convertiti in validation
error statici.

Sul percorso valido `evaluate_pre_eligibility_case` è chiamato una volta dal
servizio. `build_pre_eligibility_dossier` riceve quell'outcome e compie il replay
obbligatorio: due esecuzioni deterministiche complessive, costo intenzionale del
v0. Non vi sono chiamate dirette a `evaluate_rule` o `aggregate_results`.

## Trust boundary HTTP

La route non usa il body tipizzato FastAPI, evitando errori 422 con dati cliente.
Accetta `application/json` e l'eventuale `charset=UTF-8`; controlla un
`Content-Length` solo numerico e non negativo e legge comunque lo stream fino al
limite esatto di 1.048.576 byte. Il limite è dimensionato per 100 regole e 1.000
evidenze, ma impedisce richieste non bounded.

Il body è UTF-8 strict, senza BOM, non vuoto, con root object. Il parser JSON
standard rifiuta chiavi duplicate a ogni profondità, `NaN`, `Infinity`,
`-Infinity`, JSON malformato e dati trailing; Pydantic rivalida poi l'envelope in
modalità strict, frozen ed extra-forbid. Eccezioni, body, percorsi e dettagli di
validazione non attraversano il boundary.

Gli errori sono `400 INVALID_JSON|INVALID_REQUEST`, `413 REQUEST_TOO_LARGE`,
`415 UNSUPPORTED_MEDIA_TYPE` e `500 INTERNAL_ERROR`, con envelope
`afos.api-error/v0` e messaggi statici. Il 500 copre eccezioni, tipi estranei,
subclass e artifact invalidi restituiti dal servizio applicativo, dopo un round-trip
JSON autonomo e senza artifact parziali.
Successi e errori includono `application/json`, `Cache-Control: no-store` e
`X-Content-Type-Options: nosniff`. `COMPLETED` e `BLOCKED` applicativi usano HTTP
200. OpenAPI deriva dai modelli, pubblica request e dipendenze in
`components/schemas` con riferimenti locali risolvibili e dichiara tutte le risposte
senza esempi reali o sensibili.

## Tracciabilità e limiti intenzionali

Non esiste un hash aggiuntivo del workflow: evaluation e dossier hanno binding
crittografici propri e il Markdown è deterministico. La slice non usa filesystem,
rete, database, environment, clock, random, persistenza o background task.
L'adapter server-controlled del registry, la sostituzione dell'input pack arbitrario,
database, tenancy, autenticazione e UI sono handoff futuri; la revisione umana prima
dell'uso esterno resta obbligatoria.

## Compatibilità dello snapshot

Lo schema annidato `PreEligibilityCaseSnapshot` richiede `measure_id` e
`measure_version`. Le richieste legacy prive di uno dei campi sono `400
INVALID_REQUEST`. Per un outcome `COMPLETED`, il modello applicativo richiede inoltre
uguaglianza della misura fra evaluation e dossier prima di accettare il Markdown.
