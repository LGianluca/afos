# Dossier and Document Intake v1

## Purpose

This boundary adds the first governed intake capability beneath an AFOS Project. It manages Dossiers and Document metadata while deliberately excluding document bytes and every downstream processing capability.

## Scope

The implementation introduces:

- a transport-neutral application service and transaction port;
- Dossier and Document lifecycle records;
- PostgreSQL ORM models and Alembic revision `20260821_0006`;
- a SQLAlchemy unit-of-work adapter;
- versioned HTTP v1 routes and strict schemas;
- application composition and readiness integration;
- deterministic full and v1 OpenAPI snapshots;
- application, HTTP/runtime, and PostgreSQL tests.

## Domain hierarchy

```text
Organization
└── Workspace
    └── Project
        └── Dossier
            └── Document metadata
```

All lookups and mutations carry the complete tenant scope. A child cannot be addressed independently of its organization, workspace, Project, and parent Dossier.

## Application model

### Dossier

A Dossier contains:

- `dossier_id`;
- `organization_id`;
- `workspace_id`;
- `project_id`;
- `display_name` and `normalized_name`;
- status: `ACTIVE` or `ARCHIVED`;
- `created_by_user_id`;
- `created_at` and `updated_at`.

Supported operations:

- create;
- list with bounded cursor pagination;
- read;
- rename;
- archive.

### Document metadata

A Document record contains:

- `document_id`;
- the complete organization/workspace/Project/Dossier scope;
- `display_name` and `normalized_name`;
- normalized media type;
- declared byte size;
- lowercase SHA-256 digest;
- status: `REGISTERED` or `ARCHIVED`;
- `created_by_user_id`;
- `created_at` and `updated_at`.

Supported operations:

- register metadata;
- list with bounded cursor pagination;
- read;
- archive.

Registration is idempotent for the same Dossier and SHA-256 digest. It does not upload, retrieve, or delete document bytes.

## Validation invariants

- Names are trimmed, non-empty, free of control characters, normalized consistently with Project names, and bounded to 200 characters and 800 UTF-8 bytes.
- Media types are lowercase, trimmed, syntactically constrained, and limited to 255 characters.
- Byte size is an integer between `0` and `9223372036854775807`.
- SHA-256 is exactly 64 lowercase hexadecimal characters.
- UUID inputs are canonical.
- Page size defaults to 50 and is constrained to 1–100.
- Unknown, duplicated, or malformed query parameters fail closed.

## Authorization model

The intake service reuses the governed Project RBAC model:

| Intake operation | Required Project permission |
| --- | --- |
| Create Dossier | `CREATE_PROJECT` |
| List/read Dossier | `READ_PROJECT` |
| Rename Dossier | `UPDATE_PROJECT` |
| Archive Dossier | `ARCHIVE_PROJECT` |
| Register/archive Document metadata | `UPDATE_PROJECT` |
| List/read Document metadata | `READ_PROJECT` |

Before any domain operation, the service validates the principal/session, workspace access, organization/workspace lifecycle, permission, and active Project state. Mutations then lock parents before children:

```text
principal/session -> workspace access -> Project -> Dossier -> Document
```

The transaction is rolled back on every failure. Cross-tenant and inaccessible resources are not disclosed.

## Persistence model

### Migration chain

```text
20260821_0005 -> 20260821_0006
```

Revision `20260821_0006`:

- adds the composite unique Project key required by tenant-scoped child foreign keys;
- creates the `dossiers` table and `dossier_status` enum;
- creates the `documents` table and `document_status` enum;
- adds composite scope indexes;
- adds name, media type, byte-size, and digest constraints;
- defines cascading parent relationships and restrictive creator relationships;
- provides a reversible downgrade.

### Relational invariants

| Invariant | Enforcement |
| --- | --- |
| Dossier belongs to one scoped Project | Composite foreign key on organization/workspace/Project |
| Document belongs to one scoped Dossier | Composite foreign key on organization/workspace/Project/Dossier |
| Dossier name unique within Project | Unique `(project_id, normalized_name)` |
| Document name unique within Dossier | Unique `(dossier_id, normalized_name)` |
| Document content identity unique within Dossier | Unique `(dossier_id, sha256_digest)` |
| Creator remains attributable | Foreign key to `users`, `ON DELETE RESTRICT` |
| Parent removal cleans child metadata | Scoped foreign keys with `ON DELETE CASCADE` |

The adapter maps ORM rows to immutable application records and translates expected persistence collisions without exposing database implementation details.

## HTTP v1 contract

Base path:

```text
/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers
```

| Method | Path | Operation ID | Result |
| --- | --- | --- | --- |
| `POST` | `/dossiers` | `createDossierV1` | Create Dossier |
| `GET` | `/dossiers` | `listDossiersV1` | List Dossiers |
| `GET` | `/dossiers/{dossier_id}` | `readDossierV1` | Read Dossier |
| `PATCH` | `/dossiers/{dossier_id}` | `updateDossierV1` | Rename Dossier |
| `DELETE` | `/dossiers/{dossier_id}` | `archiveDossierV1` | Archive Dossier |
| `POST` | `/dossiers/{dossier_id}/documents` | `registerDocumentV1` | Register metadata |
| `GET` | `/dossiers/{dossier_id}/documents` | `listDocumentsV1` | List metadata |
| `GET` | `/dossiers/{dossier_id}/documents/{document_id}` | `readDocumentV1` | Read metadata |
| `DELETE` | `/dossiers/{dossier_id}/documents/{document_id}` | `archiveDocumentV1` | Archive metadata |

Successful mutation responses use `201`, `200`, or `204` as appropriate. Errors use static versioned envelopes and deterministic mappings for `400`, `401`, `403`, `404`, `409`, `413`, `415`, `500`, and `503`. Responses include the established no-store and MIME-sniffing protection headers.

## Runtime composition

The composition root builds the intake service from the configured SQLAlchemy transaction factory and shares the authentication service required to resolve the session actor. The runtime is installed during application lifespan and removed during teardown.

`/ready` succeeds only when database, authentication, tenancy, Project, and intake runtimes are present with their required services. A custom factory remains injectable for isolated tests.

## Verification coverage

### Application

- validation and normalization;
- authorization and non-disclosure;
- parent lifecycle enforcement;
- commit and rollback behavior;
- archive transitions;
- cursor pagination;
- digest idempotency.

### HTTP and runtime

- authenticated create and read flows;
- route and operation-ID stability;
- strict request parsing;
- static error mapping;
- response security headers;
- runtime construction and readiness;
- governed OpenAPI snapshots.

### PostgreSQL

- upgrade/downgrade/upgrade migration cycle;
- ORM/schema alignment;
- relational and metadata constraints;
- tenant-scoped query shape;
- persistence round-trip;
- logical archival;
- cascade behavior.

## Explicit exclusions

This capability does not include:

- object storage or binary upload;
- antivirus scanning;
- OCR, parsing, or extraction;
- AI classification;
- Rule Engine evaluation;
- agent orchestration;
- frontend or BFF integration;
- folders or collection semantics;
- billing or AFOS Credits.

No API response or persisted status claims that a document body exists, is safe, has been parsed, has been classified, has been evaluated, or has consumed credits. Those capabilities require separate contracts, persistence models, runtime composition, tests, and architectural decisions.
