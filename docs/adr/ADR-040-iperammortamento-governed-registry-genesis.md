# ADR-040: Iperammortamento governed registry genesis

- Stato: Accepted
- Data: 2026-08-18

## Contesto

PR47 pubblica la release governata `IT.NAT.IPERAMM2026@0.3.0`, ma non la registra,
attiva o distribuisce. Il registry governed v1 non rappresenta correttamente questo
passaggio: richiede `active_from` e `active_to` anche per una entry `INACTIVE` e non
possiede un timestamp di registrazione. Usare date normative o una active window
fittizia confonderebbe validita' legale e attivazione operativa.

L'output PR47 contiene `RulePackReleaseV1` ed `ExecutableRulePackV1`; l'outcome PR46
resta necessario per l'`ApprovalRecordV1` completo incorporato nell'entry governed.

## Decisione

Introduciamo `RulePackReleaseRegistryEntryV2` e `RulePackReleaseRegistryV2`. Il suffisso
v2 riguarda esclusivamente il modello generico registry; il boundary Iperammortamento
resta v1. Semantica, projection, hash, golden, loader e resolver v1 rimangono invariati.

L'entry v2 distingue quattro tempi:

- effective dates delle regole: validita' normativa;
- `released_at`: pubblicazione editoriale;
- `registered_at`: registrazione nel registry;
- `activated_at`, `active_from`, `active_to`: decisione e finestra operative.

I campi di attivazione sono sempre presenti nella rappresentazione canonica. Per
`INACTIVE` valgono tutti JSON `null`. Per `ACTIVE`, `activated_at` e `active_from` sono
obbligatori, mentre `active_to` e' opzionale: `null` significa attivo fino a una
successiva transition governata. La causalita' e'
`released_at <= registered_at <= activated_at <= active_from`; quando `active_to` e'
presente vale `active_from < active_to`.

Gli intervalli operativi sono half-open `[active_from, active_to)`, con `null` trattato
come infinito positivo. In uno snapshot v2 non sono ammesse release ID duplicate ne'
entry `ACTIVE` sovrapposte per la stessa misura e versione; intervalli contigui non si
sovrappongono. Il limite cumulativo di 100.000 executable rule sara' applicato dal
preflight/loader bounded di PR49, senza aggiungere loader in PR48.

Il core puro `build_governed_registry_genesis_v2` riceve artifact e metadata espliciti,
crea una sola entry e accetta esclusivamente lo stato `INACTIVE`. Non legge clock,
environment, filesystem, rete o database e non persiste o muta gli input.

Il boundary `build_iperammortamento_governed_registry` riceve serialized-first gli
outcome PR46 e PR47. Un validator pubblico PR47 rivalida l'integrita' della catena e i
tre expected digest senza invocare `build_publication_release_v1` o ricostruire la
release. Non e' un'autorita' di pubblicazione autonoma: gli expected digest devono
provenire da un boundary autorizzante. PR48 valida formato e metadata, confronta gli
anchor presentati con i golden deliberati usando `hmac.compare_digest`, quindi chiama
una volta il validator e una volta il core registry e tratta lo snapshot come output
non fidato.

Il genesis fissa:

```text
registry_entry_id = IT.NAT.IPERAMM2026.0.3.0.REGISTRY-ENTRY.001
registry_id       = IT.NAT.IPERAMM2026.0.3.0.REGISTRY.001
registered_at     = 2026-08-18T16:40:00Z
activation_status = INACTIVE
activated_at      = null
active_from       = null
active_to         = null
```

Gli snapshot sono immutabili. PR49 e' l'unica sede autorizzata per la transition
`INACTIVE -> ACTIVE`, per i metadata di attivazione, il nuovo snapshot risultante e
l'integrazione runtime.

## Compatibilita' e sicurezza

V1 e v2 hanno schema, projection e domain kind distinti. Tutti i campi autorevoli v2,
compresi i null di attivazione, sono coperti dagli hash domain-separated. Non esistono
conversione o fallback impliciti: resolver e loader v1 non accettano snapshot v2.

SHA-256 garantisce integrita' e binding deterministico, non autenticita' esterna. Gli
anchor deliberati vengono confrontati con `hmac.compare_digest`. Exact-type, strict
JSON round-trip e verifica post-core impediscono a subclass, `model_construct` non
coerenti e output ostili di aggirare il boundary.

Un outcome PR47 semanticamente invalido produce `RELEASE_BOUNDARY_INCOHERENT`; una
eccezione ordinaria inattesa del validator produce `RELEASE_BOUNDARY_EXECUTION_FAILED`.
`KeyboardInterrupt`, `SystemExit` e `MemoryError` attraversano ogni fase senza retry.

## Conseguenze

PR48 produce soltanto uno snapshot stdout-only, inattivo e non risolvibile dal runtime
v1. Non introduce adapter, loader, API, persistenza, deployment, selezione runtime o
smoke operativo. Non modifica Rule Pack, release o registry v1 esistenti.

I timestamp deliberati dal boundary usano esclusivamente `YYYY-MM-DDTHH:MM:SSZ`:
secondi interi, `Z` maiuscola, nessuna frazione, timestamp naive o offset alternativo.
Il boundary valida questa forma prima del core e la converte esplicitamente in
`datetime` timezone-aware UTC. Il modello e il core v2 non accettano stringhe,
`datetime` naive, offset non UTC o microsecondi.

La projection v2 autorevole serializza esplicitamente ogni `datetime` nel formato
canonico `Z`; hash e golden non dipendono dalla serializzazione implicita di Pydantic.
Questa rappresentazione interna puo' quindi essere riusata dalla transition PR49
senza introdurre uno schema v3 e senza modificare i golden PR48.

Ogni failure precedente alla write mantiene stdout vuoto. Write o flush failure
producono exit non-zero e non vengono ritentate; dopo l'inizio della write non e'
possibile garantire stdout vuoto. Il consumer deve scartare qualsiasi byte ricevuto se
l'exit code e' non-zero. Nessun secondo JSON o messaggio viene scritto su stdout.
