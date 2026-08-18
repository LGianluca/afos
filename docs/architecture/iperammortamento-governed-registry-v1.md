# Iperammortamento governed registry genesis v1

## Contratto e dataflow

Il boundary pubblico e' `build_iperammortamento_governed_registry`. Riceve un wrapper
strict e frozen:

```text
IperammortamentoGovernedRegistryInputV1
|-- approval_outcome: IperammortamentoPublicationApprovalOutcomeV1
`-- publication_release_outcome: PublicationReleaseOutcomeV1
       |
       | validator pubblico PR47, una volta
       v
ApprovalRecordV1 + RulePackReleaseV1 + ExecutableRulePackV1
       |
       | build_governed_registry_genesis_v2, una volta
       v
RulePackReleaseRegistryV2 con una entry INACTIVE
```

PR46 fornisce l'approval record completo; PR47 fornisce release e pack. Non vengono
letti Rule Pack o artifact dal filesystem e non vengono rieseguite PR42-PR47.

## Validator PR47

`validate_iperammortamento_publication_release_outcome` accetta outcome PR46, outcome
PR47 e i tre anchor autorizzati. Esegue exact-type e strict round-trip, richiede
`COMPLETED/APPROVED -> RELEASED`, rivalida release e pack, e controlla:

- release, catalogo e pack SHA contro gli anchor con `hmac.compare_digest`;
- approval record, candidate, draft semantic, report, policy ed evaluation;
- identita' misura, pack, versione e release;
- governance `SINGLE_ACCOUNTABLE_PUBLISHER/HUMAN_CONFIRMED/APPROVED`;
- 17 transition ed executable entry ordinate e complete;
- lifecycle `DRAFT/UNVALIDATED -> APPROVED/VALIDATED`;
- source e draft-rule semantic binding per entry.

Il validator restituisce soltanto approval record, release e executable pack. Non
invoca il release core, non ricostruisce artifact e non effettua retry o side effect.

## Registry generico v2

`RulePackReleaseRegistryEntryV2` preserva tutti i binding governed v1 e aggiunge:

```text
registered_at: UTC timestamp obbligatorio
activation_status: ACTIVE | INACTIVE
activated_at: UTC timestamp | null
active_from: UTC timestamp | null
active_to: UTC timestamp | null
```

Le invarianti temporali sono:

- `registered_at >= released_at`;
- `INACTIVE` richiede tre null espliciti;
- `ACTIVE` richiede `activated_at` e `active_from`; `active_to` e' opzionale;
- `active_to = null` significa attivo fino alla transition governata successiva;
- `released_at <= registered_at <= activated_at <= active_from`;
- quando presente, `active_from < active_to`.

Gli intervalli sono half-open `[active_from, active_to)` e `active_to = null` equivale a
infinito positivo. Release ID duplicate e overlap ACTIVE per la stessa misura/versione
sono invalidi; due intervalli contigui non sono sovrapposti. Le entry INACTIVE e le
versioni diverse non confliggono. Il limite cumulativo di 100.000 executable rule resta
nel preflight/loader bounded di PR49.

Il genesis core accetta esclusivamente `INACTIVE`, produce una entry e restituisce
direttamente lo snapshot. I modelli sono frozen, strict, `extra="forbid"` e richiedono
i tipi artifact esatti.

## Metadata e anchor

```text
measure_id                  IT.NAT.IPERAMM2026
measure_version             LEGAL_BASELINE_2026-07-20
pack_id                     IT.NAT.IPERAMM2026
pack_version                0.3.0
release_id                  IT.NAT.IPERAMM2026.0.3.0.RELEASE.001
registry_entry_id           IT.NAT.IPERAMM2026.0.3.0.REGISTRY-ENTRY.001
registry_id                 IT.NAT.IPERAMM2026.0.3.0.REGISTRY.001
registered_at               2026-08-18T16:40:00Z
activation_status           INACTIVE
activated_at/active window  null/null/null
release_sha256              15b7b63359937c073721cb9e93a05d06a0c76da6d14fd95b936731218b1cf369
catalog_sha256              547e9c2f1371332c10c3462b26034f661d996c54432ebf70711f334b63671158
pack_sha256                 049516478d4328fc93ce6740e986a9df0af86f9464bd02b6561655cc83f58dcf
```

## Trust boundary

L'ordine fail-closed e': argv bounded, restricted JSON, wrapper exact/strict, formato
metadata, anchor deliberati, validator PR47, causalita' temporale, singola chiamata al
core registry, exact/strict round-trip dell'output, cardinalita', stato, metadata,
artifact binding, hash e serializzazione canonica.

Ogni failure pre-core produce zero chiamate registry. Il validator PR47 e' un validator
d'integrita' parametrico: gli expected digest devono provenire da un boundary trusted e
non gli conferiscono autorita' autonoma. Outcome semanticamente incoerenti producono
`RELEASE_BOUNDARY_INCOHERENT`; eccezioni ordinarie inattese producono
`RELEASE_BOUNDARY_EXECUTION_FAILED`. Non vi sono retry e `KeyboardInterrupt`,
`SystemExit` e `MemoryError` propagano da ogni fase.

## Hash e golden v2

Gli envelope usano `afos.sha256/v0` e domain kind distinti:

```text
rule-pack-release-registry-entry-v2 / afos.rule-pack-release-registry-entry/v2
rule-pack-release-registry-v2       / afos.rule-pack-release-registry/v2
```

Tutti i campi, inclusi i null di attivazione, sono nella projection. Un oracle test-only
indipendente usa `json.dumps` canonico e `hashlib.sha256` direttamente:

```text
entry:    303b2bce00a59cbedf0cfc71c45a2564c44e3a84d13badcb44809e9812a4b309
registry: 9191912392bb231b0d25c92bfe62714231fa119db2c12572eb0a90ad67e1e5e6
```

## Reason code

Il boundary espone reason code raggiungibili per wrapper incoerente, boundary PR47
incoerente, catena non registrabile, metadata invalidi, ciascuno dei tre fingerprint,
errore core, output core incoerente, attivazione non autorizzata e artifact binding
straniero. La CLI converte parsing/anchor/metadata in exit `1`; catena non registrabile,
core failure o output incompatibile in exit `2`.

Per ogni failure precedente alla write stdout resta vuoto e stderr e' statico. Write o
flush failure producono exit non-zero senza retry; dopo l'inizio della write stdout puo'
contenere byte parziali o completi e il consumer deve scartarli. Nessun secondo JSON o
messaggio viene scritto su stdout.

## CLI e limiti

La CLI richiede esattamente sei flag unici, senza default:

```text
--expected-release-sha256
--expected-executable-catalog-sha256
--expected-executable-rule-pack-sha256
--registry-entry-id
--registry-id
--registered-at
```

Limiti inclusivi: 12 token argv, 1.024 caratteri per token, stdin 4 MiB, profondita'
32, 100.000 nodi, integer 100 cifre e stdout 1 MiB. UTF-8 BOM, duplicate key, float,
esponenti, valori non finiti e trailing JSON sono rifiutati. L'output usa una write e
una flush, senza retry.

I timestamp deliberati dal boundary richiedono esattamente `YYYY-MM-DDTHH:MM:SSZ`:
secondi interi e `Z` maiuscola, senza frazioni, forma naive o offset alternativi.
Il boundary effettua il parsing esplicito prima di invocare il core. Nel dominio v2 i
quattro campi temporali sono `datetime` timezone-aware UTC a secondi interi: non sono
ammesse coercizioni da stringa, date naive, offset non UTC o microsecondi.

La projection dedicata agli hash v2 riconverte esplicitamente questi valori nella
forma canonica `Z`, inclusi i `null` operativi, senza affidarsi al formato JSON di
Pydantic. Il contratto esterno e i golden restano quindi stabili; PR49 puo' operare sui
`datetime` interni senza richiedere uno schema v3.

Le misure nominali sono 1.201.782 byte, profondita' 16 e 40.058 nodi per l'input;
51.959 byte per stdout.

## Test e confine PR49

I test coprono determinismo, oracle indipendente, exact-type, `model_construct`, anchor,
chain swapping, output core ostili, stato temporale, exactly-once, parser bounded,
single-write e assenza di retry. I golden registry v1 restano invariati.

PR48 non aggiunge loader, resolver, adapter, API, persistenza o runtime. Soltanto PR49
puo' introdurre la transition immutabile `INACTIVE -> ACTIVE`, i metadata operativi,
un nuovo snapshot e la selezione runtime v2.
