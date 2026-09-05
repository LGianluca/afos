# PR70 — Internal alpha remediation

## Scope

PR70 prepares AFOS for a controlled internal Yepa alpha. It adds an exact
authorized-email access boundary, preserves fail-closed authentication
readiness behavior, records reproducible freeze evidence, and supplies the
handoff procedure for real-user validation.

## Validation

- Full API test suite: run on the host with `AFOS_TEST_DATABASE_URL` and
  `AFOS_TEST_AUTHORITATIVE_REGISTRY_ROOT` configured where required.
- Compose, readiness, log-sensitivity, and governed smoke checks: run against
  the internal Yepa environment.
- Browser UX, accessibility, performance, backup/restore, and alert checks:
  attach host evidence before freezing.

## Known limits

The repository cannot prove Yepa DNS, ACME certificate issuance, internal
network policy, browser accessibility, alert delivery, or backup restoration.
Those are explicit environment gates in
`docs/runbooks/internal-alpha-handoff.md`.

## Release verdict

`INTERNAL_ALPHA_BASELINE_FROZEN` is permitted only when the complete handoff
package is attached and no P0 blocker or unresolved alpha regression remains.
