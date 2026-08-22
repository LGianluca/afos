# ADR-047: Organization, Workspace and RBAC v1

- Stato: Proposed
- Data: 2026-08-21
- Ambito: PR55 logica
- Baseline: `3d1eaf44db5266bbb0eb6db0f8841ccd27e86e00`

> Current-path note (ADR-051): tenancy application logic is now
> `app.services.tenancy`; HTTP ownership is split across the v1 `routers`,
> `schema` and `errors` packages. Historical paths below are unchanged.

## Contesto

PR51–PR54 hanno introdotto Unit of Work, ownership API versionata, runtime database
per istanza e autenticazione server-side. Manca ancora il boundary autorevole che
impedisca a un utente autenticato di leggere o modificare risorse di un altro
tenant e che PR56 potrà usare per autorizzare Project.

Le branch sorgenti analizzate non contengono una foundation tenancy recuperabile.
`origin/feat/backend-refactor` (`9d8f79c502ca73618f8a4b3dee27978c3d56f745`)
offre soltanto principi già presenti nella baseline. Le branch frontend
`origin/feat/frontend-application-shell-v0`
(`2aada45e0d78d28fb4d1be06cc0c7d5e020c60b1`) e
`origin/feat/pr59-nextjs-foundation`
(`6ea77882cce19a90728c2dd5f5d7e325ea7ff7f6`) non definiscono Organization,
membership o policy RBAC backend. UI, BFF, Project e auth alternative sono esclusi.

## Decisione

Il tenant boundary è:

```text
Authenticated User -> OrganizationMembership -> Organization
                                           |-> WorkspaceMembership -> Workspace
```

`app.application.tenancy` possiede DTO immutable, validazione dei nomi, port della
transazione, matrice RBAC, decisioni fail-closed ed errori sanitizzati. Non importa
HTTP, SQLAlchemy, `app.db` o `app.api`. `app.db.tenancy` implementa il port usando
una nuova Session e `unit_of_work_scope` per operazione. Il router esegue il check
auth PR54 preliminare e passa all'application soltanto `user_id` e l'identificatore
interno non-secret della UserSession; token e digest non oltrepassano quel boundary.
La tenancy UoW rilegge User e quella specifica UserSession prima di ogni policy.

Organization e Workspace usano UUID coerenti con la baseline. Entrambi hanno
display name, stato `ACTIVE|DISABLED` e timestamp timezone-aware. Il nome display
è NFKC, trimmed, whitespace-collapsed, privo di control character e limitato a 200
caratteri/800 byte UTF-8. Il workspace aggiunge `normalized_name`, ottenuto con
`casefold`, unico soltanto entro Organization. Nessun nome diventa slug o ID.

Le sole role organization sono `OWNER`, `ADMIN`, `MEMBER`; le sole role workspace
sono `MANAGER`, `CONTRIBUTOR`, `VIEWER`. OWNER e ADMIN hanno accesso implicito da
MANAGER a ogni workspace dell'organization e non possono avere assignment
WorkspaceMembership espliciti. Il PUT verso OWNER/ADMIN fallisce con conflict.
Una promotion MEMBER->ADMIN/OWNER elimina atomicamente tutti gli assignment del
target; una successiva demotion non li ricrea. MEMBER vede soltanto workspace con
assignment esplicito corrente.

| Operazione | OWNER | ADMIN | MEMBER | MANAGER | CONTRIBUTOR/VIEWER |
| --- | --- | --- | --- | --- | --- |
| leggere organization | sì | sì | sì | tramite role org | tramite role org |
| gestire OWNER/ADMIN | sì | no | no | no | no |
| aggiungere/rimuovere MEMBER | sì | sì | no | no | no |
| creare workspace | sì | sì | no | no | no |
| leggere workspace | implicito | implicito | se assegnato | sì | sì |
| gestire membership workspace | implicito | implicito | no | sì | no |

ADMIN può aggiungere esclusivamente MEMBER e gestire esclusivamente target MEMBER;
non può creare/promuovere/modificare/rimuovere OWNER o ADMIN. OWNER può promuovere
altri OWNER, ma l'ultimo OWNER non può essere rimosso o declassato.

## Integrità e concorrenza

La migration append-only `20260821_0004`, successiva a `20260821_0003`, crea
`organizations`, `organization_memberships`, `workspaces` e
`workspace_memberships`. PK e unique constraint garantiscono una membership per
coppia organization/user, un assignment per workspace/user e un nome workspace
normalizzato per organization.

Due FK composite rendono impossibili assignment cross-tenant:

- `(organization_id, workspace_id)` deve appartenere allo stesso Workspace;
- `(organization_id, user_id)` deve appartenere alla stessa OrganizationMembership.

La seconda usa `ON DELETE CASCADE`, quindi la rimozione della membership
organizzativa elimina gli assignment workspace senza orfani. Tutti gli ID tenant
sono non-null e tutti i constraint sono nominati.

Le scritture autorizzate acquisiscono lock PostgreSQL in ordine globale stabile:

1. User;
2. UserSession specifica;
3. Organization;
4. OrganizationMembership ordinate per `user_id`;
5. Workspace ordinate per `workspace_id` quando una promotion elimina assignment;
6. WorkspaceMembership ordinate per `workspace_id`/`user_id`.

Cambio e rimozione OWNER bloccano Organization e tutte le membership ordinate,
contano gli OWNER e applicano la mutazione nella stessa transazione. I test reali
usano due connessioni, PID backend e `pg_blocking_pids()` come oracle sia per il
lock Organization sia per la scansione membership. Il creatore dell'organization
e la sua membership OWNER sono inseriti e committati insieme.

Se tenancy acquisisce User/UserSession per prima, può linearizzare prima di una
disable/revoca concorrente; la revoca attende il lock. Se disable/revoca è già
committata, la rivalidazione produce il 401 statico PR54 e nessuna mutation.

## Isolamento ed errori

Organization `DISABLED` è un parent fail-closed: detail, membership e ogni operazione
workspace falliscono con conflict solo dopo che la membership actor è provata.
Workspace `DISABLED` blocca detail e membership management; le liste di un parent
attivo possono comunque esporre record disabilitati e il loro status. Per un
non-member, parent e child disabilitati restano hidden 404.

Ogni query riceve esplicitamente `organization_id`; workspace e membership sono
risolti con scope organization, senza lookup globale di fallback. Per un non-member
organization esistente e organization inesistente producono lo stesso
`404 / RESOURCE_NOT_FOUND`. Un membro già autorizzato sulla risorsa ma privo della
capability riceve `403 / AUTHORIZATION_DENIED`.

I probe locked missing/hidden eseguono sempre la stessa sequenza strutturale:
Organization e actor membership; per Workspace anche Workspace scoped e actor
assignment. Questo elimina early-return e differenze evidenti di query shape, ma
non costituisce né promette una garanzia crittografica di constant-time assoluto.

Validation è 400, conflitto è 409, acquisition/configuration è 503 e operation o
errore inatteso è 500. I messaggi sono statici e non includono nomi tenant, email,
ID, SQL o cause driver. Nessun ruolo proviene da cookie, header o body: il cookie
contiene solo il token opaco PR54 e il ruolo è sempre letto nella transazione.

## API e paginazione

La v1 possiede esclusivamente i tredici metodi Organization/Workspace approvati.
Le liste sono ordinate per UUID, hanno default 50, massimo 100 e cursore UUID
esclusivo. Accettano esclusivamente `limit` e `cursor`; query duplicate, coercion,
offset, parametri inattesi e cursori non canonici sono rifiutati. Le nove route
non-list rifiutano qualsiasi query key prima di invocare il servizio. Successi ed
errori usano `no-store` e `nosniff`; nessun endpoint tenancy modifica cookie.

Gli snapshot full e v1 cambiano intenzionalmente; v2 resta byte-identico. I test di
mutation sensitivity coprono metodo, endpoint, operation ID, role/error enum,
status, `$ref`, cursore, path inatteso e componenti tenancy raggiungibili.

Le prove includono matrici applicative status/IDOR, normalizzazione Unicode e
paginazione multi-page, recorder SQL per missing/hidden, constraint/cascade e race
PostgreSQL. I test PostgreSQL sono raccolti ma vengono skipped esplicitamente nei
runtime locali privi di `AFOS_TEST_DATABASE_URL`; in quel caso non si dichiara
eseguita una prova PostgreSQL. Le prove concorrenti ed E2E saranno eseguite
dinamicamente dalla CI cumulativa della Sezione B dopo il completamento di PR56,
quando verrà aperta la PR cumulativa `max → main`; un loro failure bloccherà il
merge della Sezione B. Non è prevista una PR o CI autonoma per PR55.

## Public Artifact Contract

Il Public Artifact Contract PR46–PR50 resta invariato: canonicalizzazione,
serializzazione, hash, ID, golden, reason code, ordering, cardinalità, CLI/stdout e
lineage non incorporano Organization, Workspace, ruoli o metadati ORM. La
persistenza tenancy è un boundary operativo separato dagli artifact deterministici.

## Rinviato

PR56 introdurrà Project consumando questo boundary. PR57–PR60 restano responsabili
di repository operativi successivi, dossier/documenti, BFF e frontend. Restano
fuori scope inviti email, billing, crediti, API key, audit log completo,
impersonation, service account e cancellazioni HTTP Organization/Workspace.
