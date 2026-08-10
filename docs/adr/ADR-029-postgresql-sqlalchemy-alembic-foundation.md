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
The initial revision deliberately creates no product tables: persistent AFOS
entities require an approved MVP contract before being introduced. This
foundation does not modify or decommission Supabase services.

## Consequences

- Database evolution is reviewable and repeatable through Alembic revisions.
- API code may not use `Base.metadata.create_all()` as a schema deployment path.
- Supabase migration, authentication, storage and hosted-service changes are
  explicitly out of scope for this foundation.
- The first domain persistence capability must include both SQLAlchemy model(s)
  and an accompanying Alembic revision.
