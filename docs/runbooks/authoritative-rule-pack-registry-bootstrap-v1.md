# Runbook: authoritative Rule Pack registry bootstrap v1

## Required operator inputs

Obtain the immutable, separately authorized `approval-001`, `release-001`, and
`registry-001` directories. Do not edit, normalize, or regenerate their files.

Confirm that the anchors in ADR-052 match the supplied release and the checked-in
Piemonte Rule Pack. The bootstrap does not download artifacts and does not access the
database.

## Controlled execution

Run from `apps/api` in a Linux runtime that exposes directory-relative
`open/stat/link/unlink`, `O_DIRECTORY`, `O_NOFOLLOW`, and directory `fsync`. The
bootstrap fails closed when these primitives are unavailable; standard Windows
CPython is therefore suitable for replay validation tests but not publication.
Use absolute canonical paths without `..`:

```bash
python -m app.cli.bootstrap_rule_pack_registry \
  --approval-dir '<ABSOLUTE_APPROVAL_001>' \
  --release-dir '<ABSOLUTE_RELEASE_001>' \
  --registry-dir '<ABSOLUTE_REGISTRY_001>' \
  --pack-root '<ABSOLUTE_RULE_PACK_ROOT>' \
  --output '<ABSOLUTE_REGISTRY_DIRECTORY>/registry.json'
```

Exit `0` and JSON status `INSTALLED` mean a new snapshot was published. Exit `0` and
`ALREADY_IDENTICAL` mean the exact authoritative bytes were already present and were
not rewritten. Any non-zero exit is fail-closed; stderr is intentionally static.

## Compose startup

Copy `infra/.env.example` to an ignored environment file, replace every registry
placeholder with authorized values, and set the approval/release/registry host paths. Then an
operator may run the normal backend Compose startup. `registry-bootstrap` completes
before the API starts; the API can only read the resulting named volume.

Inspect service exit status and sanitized logs. Do not copy a failed temporary file to
the final name and do not bypass the configured application factory. Docker execution
was not performed as part of PR65 development.

## Recovery and rollback

For a failed first install, correct only the input or permission problem and rerun.
The deterministic incomplete sibling may be safely removed by the next bootstrap when
it is a regular single-link file. Unsafe siblings require manual investigation.

For a conflict, preserve both the installed registry and candidate inputs for review;
there is no `--force`. Rollback means stopping the API, selecting a previously approved
immutable registry volume/snapshot through the deployment process, and starting a new
configured application instance. Never edit a published snapshot in place.

## Current blocker

The repository intentionally does not package `approval-001`, `release-001`, or
`registry-001`. Production Compose startup cannot complete until operators provide
all three immutable directories. This runbook neither creates approval evidence nor
authorizes activation.
