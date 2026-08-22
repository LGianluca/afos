# ADR-050: Dossier and Document Intake v1

- Status: Accepted
- Date: 2026-08-21
- Decision owners: AFOS architecture
- Related decisions: ADR-045, ADR-048, ADR-049

> Current-path note (ADR-051): intake application logic is now
> `app.services.intake`; its HTTP modules are
> `app.api.v1.routers.intake`, `app.api.v1.schemas.intake` and
> `app.api.v1.errors.intake`. `app.main` owns composition; database adapter
> responsibilities remain unchanged.

## Context

AFOS already provides authentication, organization/workspace tenancy, governed Project operations, and PostgreSQL-backed Project persistence. The next dependency-ordered capability is a minimal intake boundary for organizing a Project into Dossiers and registering the metadata of Documents associated with those Dossiers.

This boundary must preserve the existing security and architectural invariants. In particular, every operation must remain scoped by organization, workspace, Project, and Dossier; authorization must reuse the governed Project permission model; HTTP behavior must remain versioned and deterministic; and persistence must not imply support for document bytes or downstream document processing.

## Decision

Introduce a governed Dossier and Document metadata intake capability in `apps/api`.

### Application boundary

Add a transport- and adapter-neutral `IntakeService` with immutable records, explicit lifecycle states, typed failures, cursor pagination, and a transaction protocol.

The supported operations are:

- create, list, read, rename, and archive a Dossier within a Project;
- register, list, read, and archive Document metadata within a Dossier.

Dossiers use the states `ACTIVE` and `ARCHIVED`. Documents use the states `REGISTERED` and `ARCHIVED`. Archival is logical and there is no public restore or hard-delete operation.

Document registration stores only:

- display and normalized names;
- media type;
- declared byte size;
- lowercase SHA-256 digest;
- tenant and ownership identifiers;
- lifecycle state and audit timestamps.

The document body is not accepted or persisted.

### Authorization and isolation

Every operation resolves the authenticated principal and verifies:

1. the principal and session are active;
2. organization and workspace access exists;
3. the organization and workspace are active;
4. the required governed Project permission is granted;
5. the Project exists in the same organization/workspace scope and is active;
6. the Dossier and Document, when applicable, belong to the same full scope.

Inaccessible tenant-scoped resources are represented as not found. Insufficient permission inside a visible scope is represented as authorization denied. Archived or otherwise incompatible parents produce a conflict.

Mutation locking follows the established hierarchy and ends in this order:

```text
principal/session -> workspace access -> Project -> Dossier -> Document
```

### Persistence

Add `dossiers` and `documents` PostgreSQL tables through Alembic revision `20260821_0006`, based on revision `20260821_0005`.

Composite foreign keys carry organization, workspace, and Project identifiers through the hierarchy. Database constraints enforce normalized names, valid metadata shapes, non-negative byte sizes, tenant-safe relationships, and lifecycle values.

Within a Dossier:

- normalized document names are unique;
- SHA-256 digests are unique;
- repeated registration of the same digest is idempotent and returns the existing record.

Within a Project, normalized Dossier names are unique.

The SQLAlchemy adapter implements the application transaction protocol and maps expected integrity collisions to governed application outcomes. No SQLAlchemy model or session escapes the persistence boundary.

### HTTP v1 boundary

Expose the capability below:

```text
/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers
```

The API provides deterministic operation identifiers, strict JSON schemas, canonical UUID parsing, bounded cursor pagination, static error envelopes, security headers, and explicit response contracts. It is registered through application composition and participates in readiness only when authentication and intake services are available.

The full and v1 OpenAPI contract snapshots are updated as governed artifacts.

### Verification

The capability is covered at three boundaries:

- application tests for transactions, authorization, lifecycle, validation, pagination, and digest idempotency;
- HTTP/runtime tests for routing, contracts, authentication, readiness, and security headers;
- PostgreSQL tests for migration round-trips, constraints, tenant-scoped queries, persistence, archival, and cascade behavior.

## Explicit exclusions

This decision does not introduce:

- object storage or binary upload;
- antivirus scanning;
- OCR, parsing, or extraction;
- AI classification;
- Rule Engine evaluation;
- agent orchestration;
- frontend or BFF integration;
- folders or collection semantics;
- billing or AFOS Credits.

These remain separate future capabilities and must not be inferred from the presence of Document metadata.

## Consequences

### Positive

- AFOS gains a tenant-safe persistence and API boundary for organizing Project dossiers.
- Document identity and provenance can be registered before storage and processing capabilities exist.
- Downstream upload, extraction, evaluation, and orchestration work can depend on stable identifiers and governed metadata.
- Existing authentication, tenancy, Project RBAC, unit-of-work, readiness, and OpenAPI patterns remain consistent.

### Trade-offs

- A registered Document does not prove that bytes were uploaded, retained, scanned, parsed, or evaluated.
- SHA-256 idempotency depends on a digest supplied by an upstream capability that is outside this decision.
- Lifecycle operations are intentionally limited to registration and logical archival.

## Rejected alternatives

### Store document bytes in PostgreSQL

Rejected because binary storage, upload transport, capacity controls, malware scanning, and retention require a separate governed boundary.

### Introduce object storage in the same change

Rejected because it would couple metadata identity to infrastructure and security concerns that are not required for the intake foundation.

### Trigger OCR, AI classification, Rule Engine evaluation, or agents on registration

Rejected because registration must remain deterministic and side-effect-bounded. Processing pipelines will consume the metadata boundary through later, explicit decisions.

### Reuse folder semantics for Dossiers

Rejected because a Dossier is a governed Project-domain aggregate, while folders are a separate product organization concern.
