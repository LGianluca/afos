# Supabase inventory — 2026-08-10

## Scope and evidence verified

This inventory is limited to tracked repository state at the branch revision
reviewed on 2026-08-10. Repository source, dependency declarations, environment
examples, the frontend, and the tracked `supabase/` directory were searched.

Verified repository facts:

- no Supabase SDK/client dependency is declared;
- no tracked application code calls Supabase database, authentication, storage,
  functions, triggers, or extensions;
- no frontend direct call or service-role credential is present;
- no Supabase URL/key environment variable is defined;
- `supabase/` contains only its README: there are no tracked migrations, RLS
  policies, seed data, or local Supabase service configuration;
- `AFOS_DATABASE_URL` is a generic PostgreSQL boundary, not evidence of a
  Supabase connection;
- Alembic now defines only the local `users` and `password_credentials`
  foundation, but the HTTP composition root does not use it and no HTTP
  authentication, session, or password-reset flow exists.

## Hosted-project state not verified

No Supabase control plane, hosted PostgreSQL database, organization, project,
logs, backups, authentication users, storage objects, functions, secrets,
extensions, policies, schemas, or row data were accessed. Their existence,
configuration, ownership, volume, sensitivity, and consistency are therefore
unknown. Absence from this repository must not be interpreted as absence from a
hosted Supabase project.

## Migration status and next boundary

Supabase has not been removed or decommissioned. No hosted data or service has
been exported, transformed, migrated, verified, or deleted by this foundation.

A later, separately reviewed PR must first establish authorized hosted-project
access and an evidence-backed inventory. It can then define the approved data
contracts, migration and reconciliation procedure, backup/restore plan,
authentication and storage disposition, RLS replacement, cutover, and rollback.
Only that later scope may move hosted data or claim migration completeness.
The local user/password foundation does not establish the existence or state
of any hosted Supabase identity and contains no migrated hosted records.
