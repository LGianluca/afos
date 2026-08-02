# Rule Pack Release Registry & Active Resolution v0

## Responsabilità

Il modulo `release_registry` seleziona deterministicamente un
`ExecutableRulePack` già pubblicato. Riceve esclusivamente dati in memoria e non
possiede adapter o side effect. La chiave di selezione è:

```text
(measure_id, measure_version, EvaluationContext.as_of)
```

`EvaluationContext.evaluation_id` è inoltre conservato nel resolution record per
legare la scelta alla futura valutazione.

## Contratti immutabili

Tutti i modelli sono Pydantic strict, frozen, extra-forbid e con
`revalidate_instances="always"`. I container pubblici sono tuple built-in bounded;
entry e finding sono unici e in ordine canonico.

Una `RulePackReleaseRegistryEntryV0` contiene:

- identità di entry, misura, pack e release;
- provenance anchor e digest di release e pack;
- stato chiuso `ACTIVE|INACTIVE` e intervallo `[active_from, active_to]` inclusivo;
- `RulePackRelease` e `ExecutableRulePack` completi;
- digest dell'entry.

La data `active_from` è sempre maggiore o uguale alla data UTC estratta dal
`released_at` della release rivalidata. Non viene confrontata l'ora: una release può
diventare attiva nello stesso giorno UTC, coerentemente con la granularità giornaliera
di `EvaluationContext.as_of`.

Lo snapshot aggiunge identità del registry, tuple ordinata delle entry e digest del
registry. La richiesta contiene misura, versione ed `EvaluationContext`. Il record di
risoluzione lega digest di registry ed entry, identità della richiesta, `as_of`,
release, pack e provenance anchor. Se non esiste una release applicabile, un
`RulePackReleaseNotFoundRecordV0` lega `registry_id`, registry hash, misura, versione,
`evaluation_id`, `as_of`, reason code statico e il proprio digest.

## Rivalidazione e integrità

Prima di accedere a campi annidati il resolver controlla i tipi esatti di registry,
entry, release, transizioni, pack, executable entry, richiesta e contesto. Subclass,
proxy e oggetti costruiti senza validazione non attraversano il boundary. Ogni input
è poi rivalidato con round-trip JSON autonomo.

La verifica fail-closed ricalcola:

1. ogni executable rule hash;
2. catalog hash e vincolo single-version-per-rule;
3. release hash, transizioni e binding di provenance/catalogo;
4. executable pack hash;
5. entry hash e corrispondenza esatta fra metadata, release e pack;
6. registry snapshot hash e vincoli di identità incrociati.

Prima del round-trip JSON e di qualsiasi hashing il boundary esegue un preflight
bounded. Verifica il tipo esatto del registry, la tuple built-in delle entry e il
limite `MAX_REGISTRY_ENTRIES` prima di iterarla. Per ogni entry controlla poi tipi
esatti di entry, release e pack, container tuple e relative lunghezze prima di
ispezionare transition o executable entry. Release e pack devono avere lo stesso
numero di regole.

Il massimo cumulativo è `MAX_REGISTRY_EXECUTABLE_RULE_ENTRIES = 100`, applicato con
uscita immediata sia ai singoli container sia alla somma fra entry. Il superamento del
numero di registry entry produce `REGISTRY_ENTRY_LIMIT_EXCEEDED`; conteggi release e
pack diversi producono `INPUT_REGISTRY_INCOHERENT`; container con conteggi uguali o
somma cumulativa sovradimensionati producono `REGISTRY_RULE_LIMIT_EXCEEDED`. Nessuno
di questi percorsi serializza, calcola hash o costruisce record.

Nessun `model_construct` o `model_copy(update=...)` è usato nel codice produttivo.
Eccezioni e dettagli Pydantic sono assorbiti; gli output contengono soltanto reason
code e messaggi statici.

## Hash AFOS

I tre domini sono separati:

| Artifact | Domain | Schema |
| --- | --- | --- |
| Registry entry | `rule-pack-release-registry-entry` | `afos.rule-pack-release-registry-entry/v0` |
| Registry snapshot | `rule-pack-release-registry` | `afos.rule-pack-release-registry/v0` |
| Resolution record | `rule-pack-release-resolution` | `afos.rule-pack-release-resolution-record/v0` |
| Not-found record | `rule-pack-release-not-found` | `afos.rule-pack-release-not-found-record/v0` |

Ogni envelope usa `afos.sha256/v0`, JSON canonico UTF-8 AFOS e una proiezione
esplicita. Gli hash figli sono inclusi nei livelli superiori. Il confronto usa
`hmac.compare_digest`.

## Algoritmo di risoluzione

Una entry è applicabile solo se è `ACTIVE`, misura e versione coincidono esattamente
e `active_from <= as_of <= active_to`.

- zero entry: `NOT_FOUND`, con solo not-found record auditabile e senza pack;
- una entry: `RESOLVED`, con copia rivalidata del pack e resolution record;
- più entry: `BLOCKED / AMBIGUOUS_ACTIVE_RELEASE`, senza scelta implicita.

Prima di risolvere una singola entry, ogni overlap `ACTIVE` rimasto nel registry viene
bloccato con `ACTIVE_RELEASE_INTERVAL_OVERLAP`. L'ordine dei controlli conserva
`AMBIGUOUS_ACTIVE_RELEASE` quando più entry sono realmente applicabili alla richiesta.

Entry inattive e intervalli fuori data non sono fallback. Una registry vuota è valida
e produce `NOT_FOUND` per ogni richiesta strutturalmente valida.

## Trust boundary e limiti

Il registry v0 è un artifact di integrità, non una root of trust. Una sostituzione
completa e coerentemente ri-hashata dell'intero snapshot o di un not-found record non
è distinguibile senza confronto con il contesto atteso e autenticazione esterna. Il
digest garantisce integrità, non autenticità. Un futuro adapter server-controlled deve quindi controllare
origine, autorizzazione tenant-scoped, persistenza e distribuzione dello snapshot.

La slice non integra ancora il resolver nella Pre-Eligibility API, non accede a
workflow esistenti, non gestisce firme, revoca, rollback, deployment o clock di
sistema e non modifica il Rule Pack Piemonte reale.

## Handoff dalla Case Snapshot

La Case Snapshot conserva ora `measure_id` e `measure_version` derivati dal manifest,
ma il resolver standalone continua a ricevere soltanto
`RulePackReleaseResolutionRequestV0`. Non accede allo snapshot e non viene modificato:
la costruzione della request e il cross-binding snapshot–registry appartengono alla
successiva slice registry-backed.

## Integrazione registry-backed

La Pre-Eligibility API integra ora il resolver tramite un coordinator applicativo
separato, senza modificare il registry core. Il registry è fornito esclusivamente da
un provider server-controlled; non esiste fallback verso un pack del client.

Il coordinator costruisce la request dai binding della Case Snapshot, rivalida il
risultato e confronta record e pack con snapshot, request, registry ed entry. Un
`NOT_FOUND` resta un esito auditabile. Una release della misura con identità pack o
provenance diversa è `BLOCKED`. Integrità e autenticità restano proprietà distinte.
