# ADR-053: Governed evaluation preparation and command boundary

- Status: Accepted
- Date: 2026-08-24
- Related: ADR-042, ADR-043, ADR-046–052

## Context

The governed Rule Pack runtime already owns registry resolution, case snapshot
canonicalization, hashes, deterministic evaluation, reason codes and outcomes. The
browser nevertheless needs a tenant-scoped command surface that does not let it
present governed identity, versions, hashes, dates or provenance as authority.

## Decision

Add two v1 routes below a fully scoped Dossier:

```text
GET  /v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/governed-evaluation/form
POST /v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/governed-evaluations
```

The GET projection derives fact identifiers, a closed governed value type, and
separate REQUIREMENT/APPLICABILITY bindings (operator, governed expected value and
the corresponding evidence policy) from the selected executable Rule Pack. It does
not invent requiredness or present a rule threshold as a user-input domain.

The POST body accepts only a bounded tuple of fact identifier, discriminated typed
value, and optional Dossier Document reference with a bounded page number.
Strict DTOs reject extra metadata. Organization, Workspace, Project and Dossier IDs
come only from canonical path parameters. The browser cannot supply registry,
release, Rule Pack, snapshot, hash, clock, actor, session or provenance metadata.
Document UUIDs retain their original JSON representation until the shared canonical
lowercase UUID policy accepts them. Locator, URL, URI, path and arbitrary metadata
fields have no request representation.

The service revalidates User and UserSession and resolves Organization, Workspace,
Project and Dossier in one UoW. It locks in this order:

```text
User -> UserSession -> Organization -> Workspace -> Project -> Dossier
     -> Document rows ordered by document_id
```

Documents are selected only through the full tenant/Dossier scope. Archived parents
or Documents conflict; inaccessible tenant resources and missing resources share one
static 404. OWNER, ADMIN, MANAGER and CONTRIBUTOR may prepare/evaluate; VIEWER may
read Projects but receives 403 for this command capability.

The immutable registry provider is composed once per application. Each operation
revalidates its in-memory value but performs no environment or filesystem read and
does not build an engine per request. The existing v1 resolver selects the executable
pack. The case-intake module now exposes an executable-pack entry into the same
canonical snapshot construction path used by draft preparation; document catalog,
FactSet and snapshot hashes continue to use their existing builders. The existing
governed pre-eligibility workflow performs deterministic evaluation.

Both operations use one selection policy in this order: validate the static registry,
require one ACTIVE entry, check its activation interval, re-resolve and compare the
executable pack, validate its unique effective period, then apply the injected clock.
Registry absence or incoherence is 503. A valid selected registry whose Rule Pack is
not yet effective or has expired is 409 for both GET and POST.

Responses use a dedicated allowlist-only projection: snapshot identity/hash, selected
measure and Rule Pack, aggregate outcome, public reason codes and missing fact paths.
They never serialize internal evaluation/runtime models or publish registry, release,
entry, rule, catalog, Document-catalog or FactSet identities/hashes.
The public projection exposes only facts that are actually missing. Indeterminate
states remain represented by the governed outcome and reason codes until a canonical
fact-level projection is approved.

The historical canonical `EvidenceRef` field named `locator` remains part of the
internal Public Artifact Contract because removing it would change canonical hashes.
This boundary never accepts or returns that field: it constructs every internal
evidence reference with the value fixed to `None` and checks that invariant before
snapshot construction and hashing.

## Error mapping

- 400 invalid form, fact, type, duplicate or evidence reference;
- 401 invalid principal or session;
- 403 visible scope without command permission;
- 404 hidden tenant or missing scoped resource;
- 409 incompatible lifecycle/concurrent state or pack outside its effective period;
- 500 operational or governed execution failure;
- 503 persistence or authoritative registry unavailable.

All messages are static. Responses retain `no-store` and `nosniff`, emit no cookie,
and do not include caller facts, Document metadata, SQL, paths, configuration or
private registry details.

Real PostgreSQL lock/race assurance is collected when `AFOS_TEST_DATABASE_URL` is
available. Local absence may skip only those collected integration cases; Linux CI
must supply the database.

## Consequences

PR65A is read-only with respect to persistence. It adds no ORM entity or migration and
does not store snapshot, evaluation, dossier or outcome. Binary upload, OCR, parsing,
AI extraction, object storage and frontend work remain excluded. A subsequent
frontend handoff may render the GET projection and submit only the POST command DTO.
