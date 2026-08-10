# AFOS database migrations

Alembic is the authoritative application-schema migration tool. It reads only
`AFOS_DATABASE_URL`; database access is never performed while importing API
modules. Runtime adapters create sessions through `session_scope`, which
commits on success and rolls back/closes on failure.

From the repository root, start the local empty PostgreSQL instance:

```sh
docker compose -f compose.postgres.yaml up -d postgres
```

Then, from `apps/api`, run:

```sh
alembic upgrade head
alembic downgrade base
```

Then change to `apps/api` to run the Alembic commands below. The `20260810_0001` revision is intentionally table-free. Subsequent approved
data contracts must add SQLAlchemy models and a corresponding Alembic revision.
