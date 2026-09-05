# Internal alpha evidence checklist

Record a command result or artifact for every checked item. `N/A` requires a
written rationale; an unchecked item is not a pass.

## Deployment and access

- [ ] Clean PR70 commit and branch recorded
- [ ] Compose configuration renders without warnings
- [ ] All bootstrap jobs complete successfully and are idempotent
- [ ] Internal DNS and HTTPS certificate verified
- [ ] Authorized-email allowlist verified with one permitted and one denied user
- [ ] Logout, expiry, revocation, and tenant isolation verified

## Real workflows

- [ ] Project and dossier creation, rename, archive, and navigation
- [ ] Upload initialization, signed upload, completion, checksum, MIME, and size
- [ ] Download and archive authorization for available and archived documents
- [ ] Governed form validation, evidence binding, deterministic outcome,
      reason codes, and missing-fact paths
- [ ] Empty, loading, error, retry, keyboard, narrow viewport, and screen-reader
      states exercised

## Operations

- [ ] API/web/database/object-storage/registry health and restart behavior
- [ ] Sanitized logs contain no credentials, tokens, cookies, signed URLs, or
      sensitive payloads
- [ ] Availability, error, latency, storage, and disk metrics attached
- [ ] Alerts tested for API, database, storage, registry, and disk failures
- [ ] Backup and clean restore verified

## Freeze and handoff

- [ ] Finding register has no open P0 and all P1 items are fixed or approved
      deferred
- [ ] Known limits and deferred capabilities documented
- [ ] `infra/freeze-alpha.sh` manifest and checksum attached
- [ ] Schema revision, registry, Rule Pack, config, and dependency fingerprints
      recorded
- [ ] Rollback procedure and release notes attached
- [ ] Final verdict approved: `INTERNAL_ALPHA_BASELINE_FROZEN`
