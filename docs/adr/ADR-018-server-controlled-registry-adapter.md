# ADR-018 — Server-Controlled Registry Adapter v0

- Stato: Accepted
- Data: 2026-08-02

## Contesto

La Pre-Eligibility API risolve già le release esclusivamente da un provider
server-controlled, ma il provider predefinito è intenzionalmente non configurato.
Serve un modo minimo di consegnare uno snapshot locale senza accettare registry o
path dal client, senza letture per-request e senza modificare registry core, resolver
o workflow applicativi.

## Decisione

Introduciamo un adapter JSON file-backed indipendente da FastAPI ed environment. Il
path assoluto proviene dalla composition root tramite
`AFOS_RULE_PACK_RELEASE_REGISTRY_PATH`. Il file, limitato a 8 MiB, è letto in binario
una sola volta e rifiutato se non regolare o se attraversa symlink, junction o reparse
point. Il parsing richiede UTF-8 senza BOM, JSON object unico, chiavi uniche e numeri
finiti. Seguono validazione Pydantic strict, preflight bounded e round-trip autonomo;
hash e binding restano responsabilità dei validator esistenti.

L'apertura usa un solo file descriptor read-only con `O_NOFOLLOW`, binary e
close-on-exec quando disponibili. Il processo confronta tipo, attributi reparse e
identità stabile dei metadata `lstat` pre-open, `fstat` del descriptor e `lstat`
post-open. Ogni discordanza è `FILE_UNSAFE`; la lettura bounded avviene dal medesimo
descriptor, poi chiuso senza riaprire il path. Una visita iterativa bounded rifiuta
anche float non finiti prodotti dal decoder JSON per overflow numerico.

`create_app` costruisce provider, router e cache OpenAPI isolati per app.
`create_configured_app` legge l'environment una sola volta e fallisce il bootstrap per
configurazione assente o invalida. Il provider frozen restituisce sempre lo stesso
snapshot e non esegue I/O. L'`app` importabile resta non configurata per compatibilità:
`/health` è invariato e il dossier produce il 500 statico esistente.

Gli errori dell'adapter usano codici e messaggi chiusi e non espongono path, payload,
dettagli Pydantic o messaggi del sistema operativo. Non esiste fallback silenzioso.

## Conseguenze

Le request sono deterministiche rispetto allo snapshot caricato al bootstrap; una
modifica del file richiede un nuovo processo. Test e istanze multiple possono passare
registry o mapping environment senza override globali o mutazione di `os.environ`.

Il file non è un registry persistente e il digest non autentica la provenienza.
Ownership, permessi e sostituzione atomica sono responsabilità del deployment.
Restano fuori scope rete, database, watcher, firme, tenancy, endpoint amministrativi
e produzione o approvazione automatica di release.
