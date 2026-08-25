# Dossier and Document Intake v1

## Purpose

This boundary adds governed Dossier intake and private document object storage beneath an AFOS Project. PostgreSQL owns tenant-scoped metadata and lifecycle; S3-compatible storage owns document bytes.

## Scope

The implementation introduces:

- a transport-neutral application service and transaction port;
- Dossier and Document lifecycle records;
- server-issued short-lived signed upload/download URLs;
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
            └── Document metadata + private object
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

### Document

A Document record contains:

- `document_id`;
- the complete organization/workspace/Project/Dossier scope;
- `display_name` and `normalized_name`;
- normalized media type;
- declared byte size;
- lowercase SHA-256 digest;
- status: `UPLOADING`, `AVAILABLE`, `QUARANTINED`, `FAILED`, or `ARCHIVED`;
- revision, private storage bucket and server-generated storage key;
- `created_by_user_id`;
- `created_at` and `updated_at`.

Supported operations:

- initialize upload;
- complete upload after object verification;
- issue an authorized download URL for `AVAILABLE` documents;
- list with bounded cursor pagination;
- read;
- archive.

Initialization is rejected for an active duplicate digest. Completion verifies byte size, MIME type and SHA-256 metadata. Non-`AVAILABLE` documents cannot be downloaded or used as governed evidence. Expired `UPLOADING` records are cleaned by deleting their object and transitioning them to `FAILED`; mismatched objects are retained in `QUARANTINED` for investigation.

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
| Initialize/complete/archive Document | `UPDATE_PROJECT` |
| List/read Document metadata | `READ_PROJECT` |

Before any domain operation, the service validates the principal/session, workspace access, organization/workspace lifecycle, permission, and active Project state. Mutations then lock parents before children:

```text
principal/session -> workspace access -> Project -> Dossier -> Document
```

The transaction is rolled back on every failure. Cross-tenant and inaccessible resources are not disclosed.

## Persistence model

### Migration chain

```text
20260821_0005 -> 20260821_0006 -> 20260825_0007
```

Revision `20260821_0006`:

- adds the composite unique Project key required by tenant-scoped child foreign keys;
- creates the `dossiers` table and `dossier_status` enum;
- creates the `documents` table and `document_status` enum;
- adds composite scope indexes;
- adds name, media type, byte-size, and digest constraints;
- defines cascading parent relationships and restrictive creator relationships;
- provides a reversible downgrade.

Revision `20260825_0007` replaces the legacy `REGISTERED` enum with the storage lifecycle and adds revision, bucket and object-key columns. It archives legacy metadata-only rows so they cannot become downloadable evidence, and makes name/content uniqueness revision-aware.

### Relational invariants

| Invariant | Enforcement |
| --- | --- |
| Dossier belongs to one scoped Project | Composite foreign key on organization/workspace/Project |
| Document belongs to one scoped Dossier | Composite foreign key on organization/workspace/Project/Dossier |
| Dossier name unique within Project | Unique `(project_id, normalized_name)` |
| Document name unique within Dossier revision | Unique `(dossier_id, normalized_name, revision)` |
| Document content identity unique within Dossier revision | Unique `(dossier_id, sha256_digest, revision)` |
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
| `POST` | `/dossiers/{dossier_id}/documents/uploads` | `initializeDocumentUploadV1` | Issue signed upload URL |
| `POST` | `/dossiers/{dossier_id}/documents/uploads/{document_id}/complete` | `completeDocumentUploadV1` | Verify object and transition lifecycle |
| `GET` | `/dossiers/{dossier_id}/documents` | `listDocumentsV1` | List metadata |
| `GET` | `/dossiers/{dossier_id}/documents/{document_id}` | `readDocumentV1` | Read metadata |
| `GET` | `/dossiers/{dossier_id}/documents/{document_id}/download` | `downloadDocumentV1` | Issue authorized signed download URL |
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

- antivirus scanning;
- OCR, parsing, or extraction;
- AI classification;
- Rule Engine evaluation;
- agent orchestration;
- folders or collection semantics;
- billing or AFOS Credits.

No API response or persisted status claims that a document body exists, is safe, has been parsed, has been classified, has been evaluated, or has consumed credits. Those capabilities require separate contracts, persistence models, runtime composition, tests, and architectural decisions.
