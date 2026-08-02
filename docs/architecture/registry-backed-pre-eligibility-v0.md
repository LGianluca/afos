# Registry-Backed Pre-Eligibility v0

## Flusso

```text
PreEligibilityCaseSnapshot + server-controlled RulePackReleaseRegistryV0
  → RulePackReleaseResolutionRequestV0
  → resolve_executable_rule_pack (una volta)
  → cross-binding completo
  → execute_pre_eligibility_workflow (zero o una volta)
  → RegistryBackedPreEligibilityOutcome
```

La request di risoluzione contiene esclusivamente `snapshot.measure_id`,
`snapshot.measure_version` e `snapshot.evaluation_context`. Il coordinator non
accetta un pack separato e non usa fallback.

## Fail-closed e binding

Prima della serializzazione sono verificati tipi esatti, tuple built-in e limiti
upstream di snapshot e registry. Seguono round-trip JSON separati per snapshot,
registry, request, resolution outcome, pack, record, workflow outcome e outcome
finale. Subclass, proxy, `model_construct` incoerenti, property o serializzazioni
ostili diventano finding statici senza dettagli sensibili.

Il percorso `RESOLVED` confronta misura, versione, evaluation ID, `as_of`, pack ID e
versione, draft semantic hash, release ID e hash, executable pack hash, registry ID e
hash ed entry ID e hash. Il confronto include snapshot, request, resolution record,
registry entry ed executable pack. Un pack omonimo con provenance diversa è
`BLOCKED`, mai `NOT_FOUND` o fallback.

## Ricostruzione semantica indipendente

Dopo i round-trip di registry, request e resolution outcome, il coordinator non si
affida allo status dichiarato dal resolver. Un helper locale puro opera sul registry
già prevalidato, entro `MAX_REGISTRY_ENTRIES`, e ricostruisce le entry applicabili:

```text
ACTIVE
and entry.measure_id == request.measure_id
and entry.measure_version == request.measure_version
and active_from <= request.evaluation_context.as_of <= active_to
```

Un outcome `RESOLVED` richiede esattamente una entry applicabile; la stessa entry deve
coincidere con `registry_entry_id` e `registry_entry_sha256` del record oltre a tutti
gli altri binding. Un outcome `NOT_FOUND` richiede zero entry applicabili. Entry
inattive, fuori intervallo, zero o più entry rispetto a uno status incompatibile
producono `BLOCKED` senza invocare il workflow.

Lo stesso helper verifica tutte le coppie bounded di entry `ACTIVE`: intervalli
inclusivi sovrapposti per la stessa misura e versione costituiscono overlap globale,
anche se estranei alla request. In quel caso soltanto uno status `BLOCKED` del resolver
è semanticamente accettabile; `RESOLVED` e `NOT_FOUND` vengono convertiti in
`BLOCKED`. Il resolver resta invocato esattamente una volta e non vengono importati
helper privati dal registry core.

Il risultato `COMPLETED` lega inoltre evaluation, dossier e Markdown. `NOT_FOUND`
contiene soltanto il record auditabile rivalidato. `BLOCKED` contiene soltanto finding
statici, bounded, unici e ordinati; tutti gli artifact parziali sono scartati.

## Boundary e limiti

Le sole dipendenze applicative invocate sono `resolve_executable_rule_pack` ed
`execute_pre_eligibility_workflow`. Il provider HTTP è un hook di composition puro:
questa slice non legge environment, filesystem, rete o database.

Hash e canonical JSON garantiscono integrità e coerenza, non autenticità. Non sono
implementati persistenza, tenant authorization, firma, revoca, rollback o deployment.

## Adapter server-controlled

La successiva slice `Server-Controlled Registry Adapter v0` realizza il boundary di
bootstrap senza modificare coordinator, resolver o registry core. Uno snapshot JSON
locale viene letto e rivalidato una volta dalla composition root configurata, quindi
esposto alle request tramite un provider statico per-app. Non sono introdotti hot
reload, fallback, persistenza editoriale o autenticazione crittografica.
