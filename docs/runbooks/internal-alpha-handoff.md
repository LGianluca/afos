# Internal alpha handoff

This runbook covers the controlled internal Yepa alpha. It is complete only
when the evidence directory contains a clean baseline manifest, test output,
operational smoke results, and the signed finding log.

## Access boundary

Set `AFOS_INTERNAL_AUTHORIZED_EMAILS` in the external alpha environment file
to the exact canonical email addresses permitted to register and authenticate.
Do not use a domain wildcard. Registration and login for all other addresses
must fail with the static authentication failure response.

Keep the environment file, secret files, registry artifacts, and Rule Pack
artifacts outside Git. Restrict the Yepa reverse proxy to the internal DNS
zone and require HTTPS before inviting testers.

## Evidence sequence

1. Run `infra/alpha-gate.sh config` and `infra/alpha-gate.sh status`; record
   both results.
2. Deploy with `infra/alpha.sh up`; record service status and migration,
   registry-bootstrap, tenant-bootstrap, and object-storage-bootstrap results.
3. Run `infra/alpha-gate.sh preflight` and attach its output.
4. Run the governed operational smoke CLI with controlled test data.
5. Execute the real-user matrix: login/logout, tenant isolation, project and
   dossier lifecycle, upload/download/archive, governed evaluation, and all
   loading, empty, error, keyboard, and narrow-viewport states.
6. Record each finding with severity, reproducibility, expected result,
   actual result, evidence, owner, and disposition.
7. Resolve all blockers and regressions, then rerun affected smoke tests.
8. Freeze the clean repository with `infra/freeze-alpha.sh` and verify the
   manifest checksum.

## Finding classification

- `P0 blocker`: prevents authorized use, leaks data, or invalidates governed
  evaluation. No baseline freeze.
- `P1 high`: materially breaks a core workflow or creates a serious UX,
  accessibility, or performance regression. Fix or explicitly defer with
  approval.
- `P2 medium`: workaround exists and no data or governance boundary is
  affected. Track for the next iteration.
- `P3 low`: cosmetic or low-impact improvement.

## Known limits and deferred capability

DNS, ACME/TLS, host monitoring, alert delivery, backup/restore, browser-based
accessibility, and real multi-user acceptance are environment checks. They
cannot be marked passed from repository tests. The final verdict is
`INTERNAL_ALPHA_BASELINE_FROZEN` only after those checks have attached
evidence and all P0 findings are closed.

## Handoff package

Deliver the baseline manifest and checksum, test/smoke outputs, sanitized
finding log, known-limits list, deployment configuration fingerprint, and
rollback instructions. Never include passwords, session cookies, access
tokens, signed URLs, or sensitive customer data.
