# Governed evaluation command boundary v1

## Ownership and flow

```text
HTTP v1 strict DTO
  -> GovernedEvaluationService
    -> one SQLAlchemy UoW (principal + tenant + ordered Document locks)
    -> immutable governed registry provider
    -> existing v1 registry resolver
    -> canonical executable fact catalog
    -> canonical PreEligibilityCaseSnapshot builder and hashes
    -> existing governed deterministic pre-eligibility workflow
  -> sanitized v1 response
```

`app.services.governed_evaluation` owns authorization, lifecycle checks, registry
selection, command validation and orchestration. It imports neither FastAPI nor
SQLAlchemy. `app.db.governed_evaluation` owns only SQLAlchemy session acquisition and
the tenant-scoped ordered Document lock query. The v1 router parses transport input,
resolves authentication, maps public DTOs and applies static errors; it imports no ORM.

## GET form

The form is a projection, not a registry dump. It includes selected measure/Rule Pack
identity plus each canonical fact path, its closed governed value type, and separate
REQUIREMENT/APPLICABILITY bindings containing operator, governed expected value and
the corresponding qualified-evidence pairs. Requiredness and input domains are not
invented from rule predicates. It excludes registry/release identities, digests,
filesystem paths and secrets; incompatible fact types fail closed.

## POST command

Allowed JSON shape:

```json
{
  "facts": [
    {
      "fact_id": "applicant.example",
      "value": {"type": "boolean", "value": true},
      "evidence": {"document_id": "canonical-uuid", "page": 1}
    }
  ]
}
```

`evidence` is optional; a Document reference requires a bounded page. Unknown or
duplicate fact IDs, type mismatches, arbitrary Document IDs, extra fields and bodies
over the shared bound fail before governed execution. Arbitrary URLs and paths have no
schema representation. Document IDs must retain the canonical lowercase UUID spelling;
locator, URI, path and metadata fields are rejected.

Server-controlled values are derived as follows:

| Snapshot field | Authority |
| --- | --- |
| case/evaluation identity | scoped Dossier ID |
| applicant/project identity | scoped Organization/Project IDs |
| prepared by | revalidated User |
| prepared/as-of time | injected server clock |
| measure/pack/release binding | resolved ACTIVE registry entry |
| Document identity/version/hash | locked Dossier Document metadata |
| evidence identity/provenance | deterministic server projection |
| catalog/FactSet/snapshot hashes | existing canonical hash builders |

All registered Dossier Documents form the snapshot catalog, ordered by Document UUID.
Only REGISTERED rows are admitted. Document version `1` represents the current intake
model, which has immutable registered identity and no version entity; adding document
revisions requires a separate decision.

## Consistency, RBAC and failures

GET and POST call the same server-side selection policy: static registry validation,
exactly one ACTIVE entry, registry activation interval, resolver/pack coherence,
unique Rule Pack effective period, and injected clock. Registry absence or
incoherence maps to 503. A valid registry whose selected pack is not yet effective or
has expired maps to the same 409 on both operations.

Both routes use lock-enabled scope validation. The adapter inherits the established
principal, tenancy, Project and Dossier locks and adds one full-scope `SELECT ... ORDER
BY document_id FOR UPDATE OF documents` for evaluation. `unit_of_work_scope` remains
the sole commit/rollback/close owner; there is no retry or second transaction.

The command permission reuses `UPDATE_PROJECT`: OWNER, ADMIN, MANAGER and CONTRIBUTOR
are allowed; VIEWER is forbidden. Tenant hiding is evaluated first. Lifecycle
disable/archive produces 409 only after visibility is established.

HTTP mapping is 400/401/403/404/409/500/503 with shared body-size/content-type errors
retained as 413/415. Every response is non-cacheable, disables MIME sniffing and does
not set a cookie.

The public evaluation response is an explicit allowlist containing only snapshot
identity/hash, selected measure/Rule Pack, aggregate outcome, public reason codes and
missing fact paths. It contains no internal evaluation/runtime artifact or intermediate
hash. It exposes only facts that are actually missing. Other governed states remain
represented by the outcome and reason codes until an unambiguous canonical fact-level
projection exists.

The canonical internal evidence model retains its historical `locator` field to keep
the Public Artifact Contract and hashes stable. It is not part of the HTTP request or
response. The boundary fixes it to `None` for every submitted fact and verifies that
invariant before constructing and hashing the snapshot.

## Persistence and handoff

Evaluation performs no ORM mutation and adds no migration. Governed results are
returned synchronously and are not an externally released Dossier until a human
review/release capability explicitly persists and publishes one. The next frontend
change should consume this form projection and command only; it must not reconstruct
snapshot or governed metadata client-side.

Real PostgreSQL lock/race tests are collected and run when `AFOS_TEST_DATABASE_URL` is
available. Local absence may skip those integration cases; Linux CI supplies the
authoritative database assurance.
