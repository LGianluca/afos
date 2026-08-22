# Project persistence and runtime integration v1

## Scope

This tranche supplies the concrete persistence runtime behind the Project
application and HTTP boundary established by ADR-048.

## Dependency direction

`api/v1/projects.py` depends on `application/projects.py`. The application layer
defines `ProjectTransaction` and `ProjectService`; `db/projects.py` implements the
transaction port with SQLAlchemy. API composition is the only place that selects
the concrete implementation.

## Persistence model

`projects` stores:

- UUID project identity;
- organization and workspace identity;
- display and normalized names;
- `ACTIVE` or `ARCHIVED` status;
- creating user identity;
- creation and update timestamps.

The composite workspace foreign key proves that the workspace belongs to the
declared organization. Workspace deletion cascades; creator deletion is
restricted. A workspace-local normalized-name constraint provides deterministic
collision handling. The `(organization_id, workspace_id, project_id)` index
supports tenant-scoped access paths.

## Transaction behavior

Every service call acquires a fresh session-backed unit of work. Successful
mutations commit once; failures roll back and every transaction closes. Create and
rename flush before commit so named uniqueness violations can become stable
`PROJECT_CONFLICT` outcomes. Unknown integrity and SQLAlchemy failures become
non-sensitive persistence errors.

Mutation authorization is revalidated under locks in this order:

1. user and bound session;
2. organization membership and workspace context;
3. target project when applicable.

Project lookups always include organization, workspace and project identifiers.
Archive changes status rather than deleting the row.

## Runtime composition

The database runtime owns the engine and session factory. Application composition
builds the authentication, tenancy and Project services from that shared factory,
stores the per-application Project runtime during lifespan, and exposes readiness
only when all required runtimes are available.

## Verification boundary

Focused adapter tests cover metadata, safe error translation and tenant-scoped
locking. An opt-in PostgreSQL test applies the migration and verifies round-trip
persistence, normalized-name conflict handling, archive state and workspace
cascade. PR56 remains responsible for the application-policy and HTTP-contract
matrix.
