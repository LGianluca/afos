# Organization, Workspace and RBAC v1

## Ownership dei boundary

| Area | Responsabilità | Non conosce |
| --- | --- | --- |
| `app.services.tenancy` | nomi, DTO, RBAC, port, orchestrazione, errori neutrali | FastAPI, SQLAlchemy, `app.db`, `app.api` |
| `app.db.models.tenancy` | record e constraint ORM | wire contract, cookie, router |
| `app.db.tenancy` | query scoped, lock, mapping ORM, lifecycle Session | FastAPI, schema v1 |
| `app.api.v1.routers.tenancy`, `schema.tenancy`, `errors.tenancy` | parsing, auth PR54, DTO, errori, OpenAPI | ORM, Session, environment |
| `app.main` | service per app nel lifespan | policy RBAC interna |

Una chiamata applicativa acquisisce una factory una volta, usa una Session nuova e
lascia commit/rollback/close esclusivamente a `unit_of_work_scope`. Nessun record
ORM supera l'adapter. Acquisition failure resta `PersistenceUnavailableError`;
query, flush e lifecycle diventano `PersistenceOperationError`. Non esistono retry.

## Modello tenant

```text
organizations (organization_id PK)
  ├─ organization_memberships (organization_id, user_id PK)
  └─ workspaces (workspace_id PK, organization_id FK)
       └─ workspace_memberships (workspace_id, user_id PK)
```

`workspace_memberships` conserva anche `organization_id` non-null. La FK composite
verso Workspace impedisce di presentare un workspace di un'altra organization; la
FK composite verso OrganizationMembership impedisce di assegnare un non-member.
Rimuovere una OrganizationMembership cancella tutti i relativi assignment.

Organization display name non è unico. Workspace normalized name è unico per
organization. La normalizzazione è indipendente dalla locale host:

```text
built-in str -> Unicode NFKC -> reject Cc -> trim/collapse whitespace -> casefold
```

Il display conserva la forma NFKC/collapsed; solo `normalized_name` riceve casefold.

## Autorizzazione

L'actor nasce dal check preliminare
`AuthenticationService.resolve_current_principal`: contiene soltanto `user_id` e
`session_id` interno, mai token o digest. La policy non accetta organization, role
o status da header/body/cookie. Nella stessa tenancy UoW ogni query rilegge User e
la sessione specifica; ogni mutation li blocca e verifica User ACTIVE, ownership,
revoca e scadenza. Un binding stale o incoerente usa il 401 statico PR54.

OWNER e ADMIN leggono ogni workspace implicitamente. MEMBER richiede una
WorkspaceMembership. MANAGER può gestire assignment; CONTRIBUTOR e VIEWER possono
solo leggere nella PR55. CONTRIBUTOR è riservato a capability Project future e non
crea risorse in questa tranche.

OWNER e ADMIN non hanno WorkspaceMembership esplicite. Il PUT verso un target
elevato fallisce con conflict; la promotion di un MEMBER elimina gli assignment
nella stessa UoW. La demotion non ricostruisce permission dormienti.

L'ordine globale delle scritture è User, UserSession, Organization,
OrganizationMembership ordinate, Workspace ordinate e WorkspaceMembership
ordinate. Questo serializza disable/revoca, cambi ruolo, creazione workspace e
assignment senza inversioni. Tenancy acquisita per prima linearizza prima della
revoca; una revoca già committata produce 401 e zero mutation.

## Last-owner invariant

Creazione Organization inserisce Organization e OWNER nella stessa UoW. Per
declassamento/rimozione, l'adapter:

1. detiene il lock Organization acquisito durante authorization;
2. seleziona tutte le OrganizationMembership ordinate `FOR UPDATE`;
3. conta gli OWNER nello snapshot bloccato;
4. rifiuta con conflict se il target è l'unico OWNER;
5. applica update/delete e flush prima del commit.

Due transazioni concorrenti non possono entrambe osservare e rimuovere l'ultimo
owner. Più OWNER sono consentiti. Le prove PostgreSQL osservano il lock wait con
due connessioni, PID backend, eventi e `pg_blocking_pids()`, senza sleep o hook di
produzione, e verificano rollback su commit failure.

## Tenant isolation e privacy

Le query Organization partono dalla membership actor. Le query Workspace includono
sempre organization e workspace ID; MEMBER richiede assignment. Non esiste fallback
globale per ID e nessuna lista restituisce count globale. Un actor esterno riceve lo
stesso status, schema, code, message e header sia per ID inesistente sia per tenant
esistente ma nascosto.

Organization DISABLED blocca fail-closed detail, membership e tutte le operazioni
Workspace; Workspace DISABLED blocca URL diretto e membership management. Le liste
possono mostrare record disabilitati soltanto a membri autorizzati. I probe locked
missing/hidden mantengono numero e forma degli statement (due per Organization,
quattro per Workspace), eliminando shortcut strutturali. Non si promette un tempo
costante assoluto.

Le rappresentazioni membership espongono UUID, role e timestamp, non email o nomi
utente. Gli errori sono statici. Nessun prompt, secret, token o dato cliente entra
nei log di questa feature.

## Endpoint v1

```text
POST   /v1/organizations
GET    /v1/organizations
GET    /v1/organizations/{organization_id}
GET    /v1/organizations/{organization_id}/members
POST   /v1/organizations/{organization_id}/members
PATCH  /v1/organizations/{organization_id}/members/{user_id}
DELETE /v1/organizations/{organization_id}/members/{user_id}
POST   /v1/organizations/{organization_id}/workspaces
GET    /v1/organizations/{organization_id}/workspaces
GET    /v1/organizations/{organization_id}/workspaces/{workspace_id}
GET    /v1/organizations/{organization_id}/workspaces/{workspace_id}/members
PUT    /v1/organizations/{organization_id}/workspaces/{workspace_id}/members/{user_id}
DELETE /v1/organizations/{organization_id}/workspaces/{workspace_id}/members/{user_id}
```

POST membership organization usa soltanto `user_id`; non esistono inviti. PUT
membership workspace è idempotente sul ruolo: crea o aggiorna preservando
`created_at`. DELETE di assignment assente è 404.

## Error mapping

| Failure | HTTP | Code |
| --- | ---: | --- |
| JSON/request/cursor/path | 400 | `INVALID_*` |
| sessione assente/invalida | 401 | auth PR54 `AUTHENTICATION_REQUIRED` |
| capability insufficiente | 403 | `AUTHORIZATION_DENIED` |
| assente o tenant nascosto | 404 | `RESOURCE_NOT_FOUND` |
| duplicato/last OWNER/stato | 409 | `RESOURCE_CONFLICT` |
| acquisition/config/init | 503 | `SERVICE_UNAVAILABLE` |
| operation/inatteso | 500 | `INTERNAL_ERROR` |

## Runtime, migration e OpenAPI

Il lifespan crea `TenancyService` dalla stessa session factory lazy del runtime DB
e accanto ad AuthenticationService. Non crea engine, connessioni o migration.
Health e cookie policy restano invariati; readiness fallisce chiuso se auth o
tenancy non sono componibili.

`20260821_0004` è l'unica migration. Il downgrade elimina le quattro tabelle in
ordine dipendenze e poi i quattro enum; users, password credentials e user sessions
restano intatti al downgrade verso `0003`.

Le liste usano ordine UUID ascendente, `limit=50`, massimo 100 e cursore UUID
esclusivo. Accettano soltanto `limit`/`cursor`, senza duplicate o coercion; tutte le
nove route non-list rifiutano qualsiasi query parameter prima del service. I test
coprono multi-page, cursor boundary, OWNER/ADMIN impliciti e MEMBER assegnati.
Full/v1 includono i nuovi path e schema; v2 è isolata e byte-identica. Gli analyzer
vietano ORM nei router, HTTP nell'application/adapter, import v1↔v2 e modelli
tenancy nei moduli deterministici.

Le matrici applicative coprono parent/child status, IDOR e normalizzazione Unicode;
recorder SQL e integrazioni coprono query shape, constraint, cascade e race. Dove
`AFOS_TEST_DATABASE_URL` non è disponibile le prove PostgreSQL sono raccolte e
skipped esplicitamente: questo è un limite locale e non equivale a esecuzione
dinamica né a una prova sostitutiva mock. Le prove concorrenti ed E2E saranno
eseguite dalla CI cumulativa della Sezione B dopo PR56, con la PR cumulativa
`max → main`; qualsiasi failure PostgreSQL bloccherà il merge della Sezione B.
Non è prevista una PR o CI autonoma PR55.

## Contratti invariati e rinvii

Public Artifact Contract, Rule Pack, registry, publication, lineage e CLI/stdout
deterministici non cambiano. PR55 non introduce Project, dossier/document
persistence, frontend/BFF, billing, crediti, audit log completo, email, OAuth, MFA,
soft delete generalizzato o azioni esterne. Queste capability restano rinviate alle
decisioni PR56–PR60 appropriate.
