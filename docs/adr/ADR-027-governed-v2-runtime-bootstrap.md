# ADR-027: Governed v2 Runtime Bootstrap

## Stato

Accepted.

## Contesto

La composition root configurata richiedeva sempre
`AFOS_RULE_PACK_RELEASE_REGISTRY_PATH` prima di considerare
`AFOS_GOVERNED_RULE_PACK_RELEASE_REGISTRY_PATH`. Un deployment con il solo
`RulePackReleaseRegistryV1` governed non poteva quindi avviarsi, nonostante adapter,
provider, resolver e workflow v2 fossero già separati dalla catena legacy.

## Decisione

La composition root produttiva resta `apps/api/app/main.py`, nel namespace Python
deliberato `app` del monorepo.

`create_app()` resta una factory pura per test e dependency injection. Non consulta
le variabili AFOS dei registry, può essere costruita senza registry e registra sempre
health, OpenAPI, router v1 e router v2. Le eventuali configurazioni interne lette da
FastAPI o Pydantic restano responsabilità delle rispettive dipendenze.

`create_configured_app()` legge separatamente e una sola volta i due path
server-controlled. Almeno uno deve essere presente. Ogni path presente viene validato
e consegnato esclusivamente al proprio loader; un path assente non attiva il loader
corrispondente. Un path configurato ma invalido interrompe il bootstrap anche quando
l'altro registry è valido. Eccezioni estranee al contratto statico del loader vengono
chiuse come `REGISTRY_INCOHERENT` senza esporre dettagli.

La matrice operativa è:

| Registry v0 | Registry v1 | Bootstrap | Capability v1 | Capability v2 |
|---|---|---|---|---|
| presente | assente | riuscito | operativa | 503 |
| assente | presente | riuscito | 503 | operativa |
| presente | presente | riuscito | operativa | operativa |
| assente | assente | `CONFIGURATION_MISSING` | n/a | n/a |

I router restano sempre esposti per mantenere stabile il contratto OpenAPI. Una
capability senza il proprio provider risponde prima della lettura o validazione del
body con HTTP 503, codice `SERVICE_UNAVAILABLE`, messaggio statico e header `no-store`
e `nosniff`. Una failure di un provider configurato o del boundary applicativo resta
HTTP 500 `INTERNAL_ERROR` e non viene reinterpretata come indisponibilità di
configurazione.

I loader discriminano ancora `schema_version` prima di Pydantic. Registry v0 e v1
restano contratti distinti: non esistono fallback, conversioni, retry sul modello
alternativo o degradazione da v1 invalido a v0.

## Compatibilità

`/v1/pre-eligibility/dossiers` resta legacy e deprecated. Il suo workflow v0 e gli
artifact legacy non cambiano. `/v2/pre-eligibility/dossiers` resta governed, richiede
almeno `HUMAN_CONFIRMED` e conserva assurance superiori. Request, outcome, governance
e hash non cambiano; OpenAPI aggiunge soltanto la risposta 503 e il relativo error
code statico.

## Conseguenze operative

Un deployment può consegnare soltanto il registry necessario alla propria
capability. La sostituzione di uno snapshot richiede sempre un nuovo bootstrap. Una
configurazione parzialmente invalida fallisce chiusa allo startup; non vengono
avviati workflow parziali e nessun input client influenza path o scelta del registry.
