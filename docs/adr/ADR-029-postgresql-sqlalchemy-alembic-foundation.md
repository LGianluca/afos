# ADR-029 — PostgreSQL, SQLAlchemy and Alembic foundation

## Status

Accepted — 2026-08-10.

## Context

AFOS requires a database schema that is versioned, reproducible and owned by
the API. The repository previously reserved a Supabase directory but did not
contain an executable application persistence layer or schema.

## Decision

The API uses PostgreSQL through synchronous SQLAlchemy 2.x and the psycopg
driver. Alembic is the sole mechanism for application schema changes.

`AFOS_DATABASE_URL` is required at migration/runtime composition boundaries.
Bare `postgresql://` URLs are normalized to the `psycopg` SQLAlchemy dialect.
Only bare PostgreSQL and `postgresql+psycopg` URLs are accepted; every engine
factory revalidates this boundary and connection creation remains lazy.
The initial revision deliberately creates no product tables: persistent AFOS
entities require an approved MVP contract before being introduced. This
foundation does not modify or decommission Supabase services.

AFOS check constraints must carry an explicit semantic name. SQLAlchemy's
shared convention produces `ck_<table_name>_<explicit_name>` and intentionally
rejects an anonymous `CheckConstraint`; this avoids unstable or colliding names
without introducing application tables in the baseline.

Alembic owns migration transactions. Repository unit-of-work scopes commit on
success and, on any application or commit error, attempt rollback and close
while preserving the original error. Cleanup failures are recorded only as
static notes so exception details and connection values are not leaked.

## Consequences

- Database evolution is reviewable and repeatable through Alembic revisions.
- API code may not use `Base.metadata.create_all()` as a schema deployment path.
- Supabase migration, authentication, storage and hosted-service changes are
  explicitly out of scope for this foundation.
- `AFOS_TEST_DATABASE_URL` exists only at test-runtime boundaries; runtime and
  migration code do not read it or fall back to other connection variables.
- No HTTP composition-root integration is introduced by this decision.
- The first domain persistence capability must include both SQLAlchemy model(s)
  and an accompanying Alembic revision.
