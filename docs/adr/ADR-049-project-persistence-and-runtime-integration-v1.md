# ADR-049: Project persistence and runtime integration v1

- Status: Accepted
- Date: 2026-08-21

> Current-path note (ADR-051): the Project service is now
> `app.services.projects`, its HTTP modules use the v1 `routers`, `schema` and
> `errors` subpackages, and `app.main` owns runtime composition. Database adapter
> responsibilities remain unchanged.

## Context

ADR-048 defines the governed Project application and HTTP boundary. That boundary
requires a PostgreSQL implementation without coupling application policy to
SQLAlchemy or changing the published v1 API contract.

## Decision

Persist projects in the `projects` table with UUID identity, organization and
workspace ownership, normalized workspace-local naming, lifecycle status,
creator attribution and timestamps.

Implement the PR56 `ProjectTransaction` port with one SQLAlchemy session per unit
of work. Mutations lock the authenticated principal, workspace authorization
context and target project through the application service. Reads remain tenant
scoped. Database collisions are translated to stable application conflicts and
all other database failures are reported through static persistence errors.

Compose the concrete Project service from the application database runtime and
include it in readiness. The existing PR56 router remains the only HTTP entry
point; this decision does not introduce a second API surface.

## Consequences

- Project names are unique by `(workspace_id, normalized_name)`.
- Deleting a workspace cascades to its projects; deleting a creator is restricted.
- Archive is a soft lifecycle transition and archived names remain reserved.
- Project rows cannot cross organization/workspace boundaries through the adapter.
- The API is unavailable when its concrete Project runtime cannot be composed.

## Exclusions

Dossiers, documents, uploads, object storage, folders, project membership,
settings, explore, billing, agent orchestration and frontend integration remain
outside this decision.
