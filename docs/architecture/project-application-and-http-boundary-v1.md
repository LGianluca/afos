# Project application and HTTP boundary v1

## Ownership

| Boundary | Ownership | Esclusioni |
| --- | --- | --- |
| `app.application.projects` | record, lifecycle, RBAC, normalizzazione, port, service | HTTP, ORM, DB, environment |
| `app.api.v1.project_schemas` | DTO request/response v1 | record ORM, cookie/session |
| `app.api.v1.project_errors` | tassonomia pubblica e mapping statico | SQL/cause interne |
| `app.api.v1.projects` | parsing, principal binding, dispatch, header, OpenAPI | SQLAlchemy, commit, policy RBAC |
| `app.api.composition` | runtime opzionale per app e router registration | adapter Project concreto |
| PR57 | ORM, migration, constraint, query, transaction factory SQLAlchemy | wire contract e policy |

## Modello e lifecycle

```text
Organization ACTIVE
  -> Workspace ACTIVE
       -> Project ACTIVE --archive--> ARCHIVED
```

`ProjectRecord` è frozen e contiene `project_id`, `organization_id`,
`workspace_id`, `display_name`, `normalized_name`, `status`,
`created_by_user_id`, `created_at`, `updated_at`. Archived è terminale in v1 ma
resta leggibile/listabile per audit. Update modifica soltanto `display_name` e la
forma normalizzata derivata.

La normalizzazione riusa la semantica Workspace:

```text
exact str -> NFKC -> reject Cc -> Unicode whitespace trim/collapse
          -> display bounds -> casefold -> normalized bounds
```

Entrambe le forme rispettano 200 caratteri e 800 byte UTF-8, includendo
l'espansione del casefold.

## Policy autorevole

| Actor | Create | Read/list | Update | Archive |
| --- | ---: | ---: | ---: | ---: |
| Organization OWNER | sì | sì | sì | sì |
| Organization ADMIN | sì | sì | sì | sì |
| Workspace MANAGER | sì | sì | sì | sì |
| Workspace CONTRIBUTOR | sì | sì | sì | no |
| Workspace VIEWER | no | sì | no | no |
| MEMBER senza assignment | no | hidden | no | no |
| Non-member | no | hidden | no | no |

`is_project_allowed` è l'unica matrice. Il service prima prova la conoscibilità
del Workspace: accesso assente/non assegnato è 404; capability mancante dopo
conoscibilità è 403. Parent disabled è 409 soltanto dopo questa prova. Project è
sempre caricato con Organization + Workspace + Project; nessun fallback globale.

## Operazioni e transaction port

`ProjectService` espone `create_project`, `list_projects`, `get_project`,
`update_project`, `archive_project`. Ogni metodo usa una singola nuova UoW,
rivalida User/UserSession e delega commit/rollback/close allo scope PR51.

Il Protocol definitivo richiede:

- `principal_is_active(user_id, session_id, now, *, lock)`;
- `workspace_access(organization_id, workspace_id, actor_user_id, *, lock)`;
- `create_project(project)`;
- `list_projects(organization_id, workspace_id, after, limit)`;
- `project(organization_id, workspace_id, project_id, *, lock)`;
- `rename_project(organization_id, workspace_id, project_id, display_name,
  normalized_name, updated_at)`;
- `archive_project(organization_id, workspace_id, project_id, updated_at)`;
- lifecycle `commit`, `rollback`, `close` ereditato da `UnitOfWork`.

La list ordina UUID ascendente, usa cursore esclusivo, default 50, massimo 100 e
richiede `limit + 1` all'adapter. Non usa offset né count globale. Un cursore
canonico non corrispondente a una riga resta un normale boundary keyset.

Per mutation PR57 deve bloccare nel solo ordine:

```text
User -> UserSession -> Organization -> Workspace -> Project
```

La Session è nuova e non riutilizzabile. Collisione del nome normalizzato è unica
entro Workspace; cross-Workspace è ammessa. I constraint devono essere nominati e
le FK devono impedire riferimenti Project cross-tenant. Nessun risultato può
uscire prima del commit, nessun retry è previsto e le failure sono sanitizzate.

## HTTP v1

```text
POST   /v1/organizations/{organization_id}/workspaces/{workspace_id}/projects
GET    /v1/organizations/{organization_id}/workspaces/{workspace_id}/projects
GET    /v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}
PATCH  /v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}
DELETE /v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}
```

Gli operation ID sono `createProjectV1`, `listProjectsV1`, `readProjectV1`,
`updateProjectV1`, `archiveProjectV1`. POST è 201, DELETE è 204 senza body, gli
altri sono 200. Body e query sono strict, UUID canonici, header `no-store` e
`nosniff`; nessuna risposta emette `Set-Cookie`.

| Failure | HTTP | Code |
| --- | ---: | --- |
| JSON/request/path/cursor | 400 | `INVALID_*` |
| principal assente/stale | 401 | auth `AUTHENTICATION_REQUIRED` |
| capability insufficiente | 403 | `AUTHORIZATION_DENIED` |
| missing/hidden | 404 | `RESOURCE_NOT_FOUND` |
| duplicato/stato terminale/parent disabled | 409 | `RESOURCE_CONFLICT` |
| config/init/acquisition/servizio assente | 503 | `SERVICE_UNAVAILABLE` |
| operation/commit/inatteso | 500 | `INTERNAL_ERROR` |

Le policy condivise di parsing mantengono inoltre 413 per body eccessivo e 415
per media type non supportato. Messaggi, code e schema sono statici.

## Composition, OpenAPI e rinvii

`ApplicationProjectRuntime(authentication_service, service)` vive nello state per
istanza. Prima di PR57 `service` è `None`; il router resta testabile con un runtime
iniettato e risponde 503 senza adapter. Il seam `project_service_factory` riceverà
da PR57 la session factory, senza environment o engine a import time. `/health` e
la readiness PR53–PR55 non cambiano semantica.

Full/v1 snapshot includono Project; v2 resta byte-identico. Isolation AST vieta
HTTP/ORM/DB nell'application, ORM nel router, import v1↔v2, dipendenze Project nei
moduli deterministici, environment read e adapter anticipati.

Persistence concreta e prove PostgreSQL/concurrency/constraint sono PR57. Dossier
e documenti sono PR58; BFF/frontend PR59–PR60. Il Public Artifact Contract resta
invariato e le prove PostgreSQL cumulative della Sezione B seguiranno
l'integrazione PR57.
