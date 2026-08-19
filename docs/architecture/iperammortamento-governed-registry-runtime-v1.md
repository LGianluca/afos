# Iperammortamento governed registry runtime v1

## Flusso

```text
PR48 registry .001 / entry INACTIVE
  -> activation core v2
  -> registry .002 / stessa entry identity / nuova entry ACTIVE
  -> activation record esterno
  -> typed preflight
  -> temporal resolver v2
  -> authorized ExecutableRulePackV1 oppure NOT_FOUND
```

Il runtime è composto da primitive generiche pure e da un boundary specifico
Iperammortamento. Nessun modulo production legge filesystem operativo,
environment, rete, database, clock, UUID o random; soltanto le CLI usano gli
stream standard.

## Contratti pubblici

- `activate_governed_registry_entry_v2(...)` applica la transizione a una
  `RulePackReleaseRegistryV2` e restituisce
  `RulePackReleaseActivationOutcomeV1`.
- `preflight_governed_registry_v2(registry: object) -> None` verifica guard
  bounded, exact type, modelli annidati, hash, binding, ordine, unicità,
  overlap, strict round-trip e uguaglianza completa.
- `load_governed_registry_v2_json(payload: bytes) -> RulePackReleaseRegistryV2`
  protegge il trasporto e realizza parsing e round-trip strict.
- `resolve_executable_rule_pack_v2(...)` seleziona temporalmente il pack
  incorporato e restituisce `RulePackReleaseResolutionOutcomeV2`.
- `activate_iperammortamento_governed_registry(...)` autorizza genesis,
  metadata, anchor, causalità e delta.
- `resolve_iperammortamento_governed_registry(...)` autorizza activation
  record, snapshot attivata, anchor e pack restituito.

Tutti i modelli nuovi sono strict e frozen. Gli outcome del core sono trattati
come dati ostili dal boundary: exact type, validazione strict, round-trip,
fingerprint e binding vengono verificati prima dell'uso.

## Snapshot e record

L'attivazione non modifica `.REGISTRY.001`. Crea `.REGISTRY.002`, conserva
`.REGISTRY-ENTRY.001`, aggiorna solo stato e metadata di attivazione della entry
target e conserva byte-semanticamente gli artifact incorporati. Eventuali altre
entry restano invariate. Un intervallo sovrapposto a un'altra entry `ACTIVE`
della stessa misura/versione è rifiutato.

Il record `.REGISTRY-ACTIVATION.001` è separato e contiene actor
`YEPA_RESEARCH_GIANLUCA_LAMMINO`, profilo
`SINGLE_ACCOUNTABLE_PUBLISHER`, assurance `HUMAN_CONFIRMED`, decision record,
source/result SHA, before/after SHA e gli anchor degli artifact. Gli hash usano
projection esplicite, JSON canonico e separazione di dominio.

## Tempo e risoluzione

L'attivazione deliberata avviene a `2026-08-19T09:00:00Z` ed è efficace da
`2026-08-20T00:00:00Z`, senza termine. Prima dell'istante efficace il risultato
è `NOT_FOUND`; all'istante efficace è `RESOLVED`. Per intervalli finiti,
`active_to` è escluso. Le entry `INACTIVE` o con versione diversa sono ignorate.

Il resolver restituisce un `ExecutableRulePackV1` semanticamente e
crittograficamente identico a quello incorporato nella entry selezionata. La
rivalidazione può produrre una nuova istanza Pydantic, ma non ricompila regole,
non ricostruisce il pack da artifact upstream e non accede al Rule Pack
operativo.

## Integrity e authorization

Il loader stabilisce se un registry v2 è integro, anche se appartiene a un'altra
misura. Il boundary stabilisce se è autorizzato per questa release deliberata:

- source registry: `9191912392bb231b0d25c92bfe62714231fa119db2c12572eb0a90ad67e1e5e6`;
- release: `15b7b63359937c073721cb9e93a05d06a0c76da6d14fd95b936731218b1cf369`;
- catalogo: `547e9c2f1371332c10c3462b26034f661d996c54432ebf70711f334b63671158`;
- pack: `049516478d4328fc93ce6740e986a9df0af86f9464bd02b6561655cc83f58dcf`.

Ogni digest autorevole è confrontato con `hmac.compare_digest`. Il guard order
mantiene distinguibili fingerprint presentati errati, input non autorizzato,
eccezioni ordinarie del core e output ostili.

## Loader e limiti stratificati

Il byte-loader vieta BOM, UTF-8 invalido, chiavi duplicate, numeri non interi,
costanti non finite, trailing JSON e schema v1. Applica 4 MiB, profondità 32,
100.000 nodi, 100 cifre per intero e 1.000 entry. Dopo il raw
preflight esegue validazione strict, typed preflight e round-trip completo.

Il typed preflight conta le regole per occorrenza incorporata:

```text
total_rules += len(entry.executable_rule_pack.entries)
```

Non somma `release.transitions`. Con 1.000 entry e 100 regole per pack, un
registry valido raggiunge al massimo 100.000 regole. Il limite 100.001 è un
guard defense-in-depth raggiungibile soltanto da un grafo avversariale con un
pack impossibile oltre 100 regole; 1.001 entry è invece respinta prima dal
limite entry. I test 32/33 provano la depth guard AFOS. Nel runtime Python 3.13
verificato, un nesting 2.000 ben formato raggiunge la visita iterativa e produce
il limite superato; una variante patologica malformata è respinta dal parser
come JSON invalido. Le due evidenze sono separate. Gli altri test coprono i
valori reali e `+1` per bytes, nodi, interi, entry, regole, argv, stdin e stdout.

## CLI e failure semantics

La activation CLI riceve il registry PR48, usa il byte-loader una volta e il
boundary una volta. Il parser riconosce per `--active-to` un timestamp canonico
oppure `NONE`; il boundary chiuso PR49 autorizza esclusivamente `NONE`. Un
timestamp canonico è parseable ma non coincide con i metadata deliberati e
produce exit `1`. La resolution CLI riceve l'intero activation outcome,
applica parsing ristretto e typed validation, poi chiama il boundary una volta;
non ricarica il registry annidato.

Entrambe disabilitano le abbreviazioni, richiedono flag unici, limitano stdin a
4 MiB e stdout a 1 MiB, preparano completamente il JSON canonico prima di una
singola write e una singola flush, controllano short-write e non ritentano.
Exit `0` indica activation o resolution valida (incluso `NOT_FOUND`); `1`
indica argv, transport, parsing, timestamp, metadata o anchor presentato
invalido; `2` indica contenuto integro ma non autorizzato, core ordinario,
`BLOCKED` o output ostile. `REGISTRY_NOT_AUTHORIZED` è riservato alla seconda
categoria.

## Reason code e verifica

Activation classifica input incoerente, source mismatch, target assente, entry
già attiva, metadata invalidi, overlap e artifact mismatch. Loader classifica
JSON invalido/oltre limite, schema non supportato, limiti entry/regole e grafo
incoerente. Resolver distingue assenza applicabile, registry incoerente e
richiesta incoerente. Il boundary distingue wrapper, fingerprint, mancata
autorizzazione, eccezioni core e outcome incoerenti. Le evidenze distinguono
input nominali, grafi avversariali, fault injection del core, hostile-output
injection e mapping CLI. La taxonomy subprocess prova `0/1/2`; i singoli
mapping reason-code/exit sono verificati in-process e non sono presentati come
prove subprocess data-driven.

I golden sono calcolati da un oracle indipendente test-only. Lo smoke reale usa
subprocess e stdout JSON per PR46 approval -> PR47 release -> PR48 genesis ->
PR49 activation -> resolution prima e all'istante efficace, con cwd e
`PYTHONPATH` temporanei e Rule Pack operativo assente.

## Fuori scope

La PR50 è dedicata esplicitamente all'Evaluation Snapshot, all'integrazione con
il flusso applicativo successivo e ai gate completi API/frontend
pre-pubblicazione.
