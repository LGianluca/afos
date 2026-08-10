# Supabase inventory — 2026-08-10

## Scope examined

Repository source, dependency declarations, environment examples and the
frontend were searched for Supabase integration.

## Findings

- No Supabase SDK/client dependency is declared.
- No application code invokes Supabase database, authentication, storage,
  functions, triggers or extensions.
- No frontend direct call or service-role credential is present.
- No Supabase URL/key environment variable is defined; `AFOS_DATABASE_URL`
  already expresses a PostgreSQL connection boundary.
- `supabase/` contains documentation only; it has no migrations, RLS policies,
  seed data or local service configuration.

## Conclusion

There is no repository-managed Supabase data/service integration to migrate at
this stage. This inventory does not make claims about untracked hosted
Supabase state; no hosted data has been accessed or modified.
