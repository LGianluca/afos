# ADR-048: Project application and HTTP boundary

- Stato: Proposed
- Data: 2026-08-21
- Ambito: PR56
- Baseline: `79da0cb1205eff9d75f303530a4885096fb4a6fe`

> Current-path note (ADR-051): Project application logic is now
> `app.services.projects`; HTTP ownership is split between
> `app.api.v1.routers.projects`, `app.api.v1.schemas.projects` and
> `app.api.v1.errors.projects`. Historical paths below are unchanged.

## Contesto

PR55 ha stabilito Organization, Workspace, membership e RBAC tenant-scoped. PR56
deve rendere Project una capability applicativa e HTTP v1 senza anticipare ORM,
migration, query o lifecycle database, che appartengono a PR57. Il boundary deve
essere implementabile da PR57 senza modificare la policy o il wire contract.

## Decisione

La direzione delle dipendenze è:

```text
HTTP v1 -> app.application.projects -> app.persistence
                         ^                    ^
                         |                    |
                app.application.tenancy   PR57 adapter
```

`app.application.projects` possiede record immutable, lifecycle, normalizzazione,
policy RBAC, errori sanitizzati, transaction port e service. Non importa FastAPI,
Starlette, SQLAlchemy, ORM, `app.db`, router o environment. Riusa soltanto `Actor`,
ruoli/status e `WorkspaceAccess` autorevoli di PR55 e il lifecycle UoW PR51.

Project contiene esclusivamente UUID Project/Organization/Workspace, display e
normalized name, stato `ACTIVE|ARCHIVED`, creator e timestamp. Non contiene
descrizione, dossier, documenti o ownership distinta. Archive è la sola
transizione: `ACTIVE -> ARCHIVED`; non esiste restore. Gli archiviati restano
leggibili e nelle liste, ma update/archive successivi producono conflict.

Il nome accetta un exact built-in `str`, applica NFKC, rifiuta `Cc`, esegue trim e
collapse dello whitespace Unicode e limita sia display sia risultato casefold a
200 caratteri e 800 byte UTF-8. La policy è intenzionalmente la stessa di
Workspace. Clock timezone-aware e UUID factory sono iniettati e validati per tipo
esatto.

## RBAC e tenant hiding

OWNER e ADMIN hanno tutte le capability. MANAGER crea, legge, aggiorna e archivia;
CONTRIBUTOR crea, legge e aggiorna; VIEWER legge. Un MEMBER privo di assignment e
un non-member non possono conoscere il Workspace e ricevono il medesimo 404 di un
parent o Project assente. Un actor che conosce il Workspace ma non possiede la
capability riceve 403. Organization o Workspace `DISABLED` bloccano fail-closed;
per un actor già autorizzato il conflitto è 409, senza creare un oracle per actor
esterni. Non esiste lookup globale di Project: ogni accesso usa sempre la tripletta
Organization, Workspace, Project.

## Transazione e contratto PR57

Ogni operazione acquisisce una sola UoW nuova e non riutilizzabile. La principal
User/UserSession viene rivalidata nella stessa UoW. Le mutation richiedono lock
nell'ordine globale `User -> UserSession -> Organization -> Workspace -> Project`;
create non possiede ancora una riga Project da bloccare. Organization e Workspace
sono risolti atomicamente tramite `workspace_access(..., lock=...)`. Update e
archive caricano Project con la tripletta scoped e lock.

`unit_of_work_scope` governa l'unico commit e rollback/close exactly-once. Router e
adapter non committano, non ritentano e non eseguono sleep/backoff. Nessun risultato
nominale è osservabile prima del commit. Collisione `normalized_name` nello stesso
Workspace deve diventare `ProjectConflictError`; la stessa forma in Workspace
diversi è ammessa. Acquisition/configuration/init sono 503; operation/commit e
failure inattese sono 500, sempre con payload statici.

## HTTP v1 e composition

La v1 espone esclusivamente POST/GET collection e GET/PATCH/DELETE item sotto
`/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects` con gli
operation ID approvati. DTO body sono strict; UUID sono canonici; le non-list
rifiutano qualsiasi query e la list accetta soltanto cursor/limit senza duplicati
o coercion. Le response sono version-owned, `no-store`, `nosniff`, non emettono
cookie e non espongono token, session ID, digest o normalized name. DELETE 204 non
ha body.

La composition root conserva un `ApplicationProjectRuntime` per app, composto da
authentication service e Project service opzionale. PR56 registra il router ma
non crea adapter: assenza del servizio produce 503 deterministico. Il factory seam
accetta la session factory solo quando un consumer esplicito lo fornisce. Readiness
mantiene la semantica PR53–PR55 e non viene resa verde da un fake Project.

## OpenAPI e compatibilità

Full e v1 cambiano additivamente con due path e sette schema raggiungibili; v2
resta byte-identico. Snapshot e test mutation-sensitive governano metodi, endpoint,
operation ID, status, request/response ref, enum, cursor e reachability.

## Confini

PR56 non introduce `app.db.projects`, ORM, migration 0005, metadata, SQL, constraint
o repository concreto. PR57 implementerà il Protocol e il wiring SQLAlchemy.
PR58 possiede dossier/document persistence; PR59–PR60 BFF e frontend. Rule Pack,
registry, publication, lineage, canonicalizzazione, hash, ID, reason code,
ordering/cardinalità, golden e CLI/stdout del Public Artifact Contract restano
invariati. Le prove PostgreSQL cumulative della Sezione B saranno eseguite dopo
l'integrazione PR57; PR56 non presenta fake come prove PostgreSQL.

## Alternative escluse

- Repository in-memory di produzione o adapter anticipato.
- Policy duplicata nel router.
- Lookup Project globale con successivo controllo tenant.
- Commit nel router/adapter, retry o lifecycle database aggiuntivo.
- Project membership, nuovi ruoli, restore o campi futuri.
