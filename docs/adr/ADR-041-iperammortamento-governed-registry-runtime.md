# ADR-041: runtime governato del registry Iperammortamento

- Stato: Accepted
- Data: 2026-08-19
- Ambito: PR49

## Contesto

La PR48 produce il registry genesis v2 con una sola release Iperammortamento in
stato `INACTIVE`. Per rendere il pack selezionabile senza leggere il Rule Pack
operativo serve una transizione governata, verificabile e temporalmente
deterministica. Il loader deve proteggere il trasporto, mentre il boundary deve
distinguere l'integrità strutturale dall'autorizzazione degli artifact deliberati.

## Decisione

Adottiamo una nuova snapshot immutabile del registry. La snapshot sorgente non
viene modificata; l'attivazione crea il registry
`IT.NAT.IPERAMM2026.0.3.0.REGISTRY.002`, conserva l'identità logica
`registry_entry_id`, sostituisce soltanto l'istanza della entry con una nuova
entry `ACTIVE` e calcola nuovi fingerprint di entry e registry. Release,
approval record, catalogo ed `ExecutableRulePackV1` restano incorporati e
invariati.

Il record di attivazione è esterno al registry. Lega source/result registry,
before/after entry, release, catalogo e pack, oltre a decision record, actor,
profilo di governance, assurance e intervallo temporale. La separazione evita
riferimenti circolari negli hash e rende la decisione auditabile senza mutare la
snapshot.

I timestamp interni sono `datetime` strict, UTC-aware, offset zero e senza
microsecondi. I boundary accettano solo `YYYY-MM-DDTHH:MM:SSZ`; le projection
hash serializzano esplicitamente `Z`. La causalità è
`released_at <= registered_at <= activated_at <= active_from`, con
`active_to > active_from` quando presente. Il resolver usa intervalli half-open:
`active_from <= as_of < active_to`, oppure aperti a destra se `active_to` è
`None`. Zero match è un `NOT_FOUND` valido; un registry o una richiesta
incoerenti sono `BLOCKED`; non esiste una scelta arbitraria della release più
recente.

Separiamo due difese:

1. `load_governed_registry_v2_json` valida bytes, JSON ristretto, complessità,
   schema v2, modello strict, round-trip e uguaglianza completa;
2. `preflight_governed_registry_v2` applica prima guard bounded ed exact-type,
   poi rivalida integralmente il grafo v2, tutti i modelli annidati, hash,
   binding, ordine, unicità, overlap e strict round-trip con uguaglianza
   completa. Resta quindi applicabile anche quando il trasporto non è coinvolto.

Il conteggio cumulativo somma una sola volta
`len(entry.executable_rule_pack.entries)` per entry. Il loader generico accetta
registry stranieri integri; i boundary Iperammortamento autorizzano invece solo
gli anchor deliberati e i rispettivi cross-binding, usando confronti digest
constant-time.

Il registry ammette al massimo 1.000 entry e ogni pack al massimo 100 regole:
un grafo valido non può quindi superare 100.000 regole. Il guard cumulativo
100.001 è defense-in-depth per grafi avversariali costruiti bypassando i
modelli. Con 1.001 entry prevale sempre il limite entry; con non più di 1.000
entry e un pack impossibile oltre 100 regole può invece emergere prima il limite
cumulativo.

La CLI di attivazione carica una volta il JSON standalone PR48 e invoca una
volta il boundary. La CLI di risoluzione valida direttamente l'outcome di
attivazione e non ricrea un byte-stream del registry annidato. Entrambe hanno
argomenti chiusi, input/output bounded, JSON canonico, una sola write e flush,
nessun retry e stderr statico.

## Limiti e tassonomia

Il trasporto ammette al massimo 4 MiB, profondità 32, 100.000 nodi e interi di
100 cifre; stdout è limitato a 1 MiB e ogni token argv a 1.024 caratteri. I test
32/33 provano specificamente la depth guard AFOS. Nel runtime Python 3.13
verificato, un nesting 2.000 ben formato raggiunge la visita iterativa ed è
respinto come limite superato; una variante patologica malformata è respinta
fail-closed dal parser come JSON invalido. Le due evidenze restano separate. La CLI
activation richiede 24 token, la resolution 16. Gli errori ordinari del core
sono tradotti dal boundary, mentre `KeyboardInterrupt`, `SystemExit` e
`MemoryError` propagano.

La taxonomy separa la presentazione invalida (`exit 1`) dalla mancata
autorizzazione sostanziale, core exception, `BLOCKED` o output ostile (`exit
2`). Anchor, metadata chiusi, misura/versione e timestamp presentati errati
appartengono alla prima categoria; contenuti integri ma estranei o incompatibili
alla seconda.

I reason code di build o round-trip separati sono stati consolidati nelle
classificazioni di grafo/output incoerente: una distinzione non osservabile da
un percorso data-driven sarebbe un codice morto.

Le evidenze distinguono input nominali, grafi avversariali, fault injection del
core, hostile-output injection e mapping CLI. I test subprocess dimostrano la
taxonomy `0/1/2`; i singoli mapping di reason code verso exit sono verificati
in-process e non sono descritti come prove subprocess data-driven.

## Evidenze di riproducibilità

Oracle indipendenti test-only costruiscono projection esplicite e usano
direttamente JSON canonico e SHA-256. Sono fissati i golden per entry attivata,
registry attivato, activation record, record `NOT_FOUND`/`RESOLVED` e stdout
delle due CLI. Uno smoke con subprocess reali attraversa PR46, PR47, PR48 e
PR49, con handoff esclusivamente JSON e senza directory del Rule Pack operativo.

## Conseguenze e scope rinviato

PR49 abilita una risoluzione deterministica e autorizzata. Il pack restituito è
semanticamente e crittograficamente identico all'artefatto immutabile incorporato;
la rivalidazione Pydantic può produrre una nuova istanza Python, senza
ricompilare regole o rileggere fonti. PR49 non espone API HTTP e non modifica
database o frontend. La PR50 è dedicata esplicitamente all'Evaluation Snapshot
e ai successivi gate end-to-end e di pubblicazione.
