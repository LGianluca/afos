# Technical alpha global gate

This runbook is the evidence gate for PR69. It does not manufacture a
`READY_FOR_INTERNAL_ALPHA` verdict when a host-only check has not run.

## Clean environment

Use a fresh PostgreSQL volume, registry volume, and object-storage volume for
each baseline run. Keep the alpha environment file and all secret files
outside Git. Confirm the configured rule-pack approval, release, and registry
artifact directories exist and are mounted read-only.

```sh
AFOS_ENV_FILE=/run/afos/alpha.env AFOS_COMPOSE_OVERLAY=production \
  ./infra/alpha.sh config
AFOS_ENV_FILE=/run/afos/alpha.env AFOS_COMPOSE_OVERLAY=production \
  ./infra/alpha.sh up
```

The first command must render without warnings or missing required variables.
The second must complete migrations, registry bootstrap, tenant bootstrap, API
readiness, and web startup without manual intervention.

## Infrastructure gate

Run from the repository root:

```sh
AFOS_ENV_FILE=/run/afos/alpha.env AFOS_COMPOSE_OVERLAY=production \
  AFOS_ALPHA_BASE_URL=https://alpha.example.com \
  ./infra/alpha-gate.sh preflight
```

Record evidence for DNS resolution, certificate chain, TLS 1.2/1.3
negotiation, HTTP-to-HTTPS redirect, automatic renewal, the expected Alembic
revision, idempotent tenant bootstrap, registry hash, and health/restart
behavior for PostgreSQL, object storage, registry, API, and web.

## Application flow gate

Use a real test administrator and a second tenant/user created through the
application. Do not put their password or session token in the run record.

1. Register/authenticate, verify the Secure/HttpOnly/SameSite=Lax host-only cookie, then verify logout, expiry, and revocation.
2. Create Organization, Workspace, Project, and Dossier; verify a second tenant cannot read, mutate, archive, or infer them.
3. Upload a binary document through the BFF. Complete it only after the object size, MIME type, and SHA-256 match; verify the document is `AVAILABLE`.
4. Download through the authorized endpoint, archive it, then verify download and evidence are rejected.
5. Submit the governed form, attach the available document as evidence, and verify deterministic outcome, reason code, and missing-fact paths.
6. Repeat authorization checks for every role and resource type, including tenant hiding on missing and cross-tenant identifiers.
7. Exercise concurrent auth, tenancy, upload, and evaluation requests; inject database, storage, and registry failures and record sanitized errors.

## Backup and restore gate

Back up PostgreSQL, object storage, and the authoritative registry to separate
encrypted destinations. Restore all three into a clean environment, then
verify the migration revision, registry hash, object SHA-256, tenant
identities, and authorized download. The restore is not accepted until the
same application flow succeeds against the restored environment.

The repository backup helper creates a PostgreSQL dump, registry copy,
object-storage copy, and SHA-256 manifest without printing credentials:

```sh
AFOS_ENV_FILE=/run/afos/alpha.env \
  ./infra/backup-alpha.sh /secure/alpha-backups/$(date -u +%Y%m%dT%H%M%SZ)
```

Restore only into an isolated empty environment. Verify every entry in
`manifest.sha256` before starting the application, then repeat the application
flow gate above. Never restore over a live alpha environment.

## Complete validation

Run the API, web, and PostgreSQL integration suites on the host. Run the
OpenAPI/Public Artifact Contract snapshot checks and review generated
artifacts. Centralize application/infrastructure logs, scan them for secrets,
tokens, signed URLs, cookies, and sensitive payloads, and attach minimum
availability/error/latency/storage metrics plus alerts for API, database,
storage, and disk failures.

The final verdict is `READY_FOR_INTERNAL_ALPHA` only when every item above has
an attached command result or artifact. Any unavailable DNS, TLS, PostgreSQL,
backup, restore, browser, or alert check is a blocker—not a pass by inference.
