# AFOS database migrations

Alembic is the only application-schema deployment mechanism. Revision
`20260810_0001` is an intentionally empty baseline: it records the start of the
migration history and creates no AFOS application table. `Base.metadata.create_all()`
must not be used to deploy schemas.

## Connection variables

- `AFOS_DATABASE_URL` is the sole migration and future persistence-runtime
  connection setting. It must be a PostgreSQL URL using either `postgresql://`
  (normalized to psycopg 3) or `postgresql+psycopg://`, with a host and database.
- `AFOS_TEST_DATABASE_URL` is test-only. The database-foundation integration test
  copies it into `AFOS_DATABASE_URL` for that test process. Application and Alembic
  code never read it.
- There is no fallback to `DATABASE_URL`, SQLite, Supabase variables, or another
  environment variable.

Compose has no database, user, or password defaults. Copy `infra/.env.example`
to the ignored `infra/.env` and replace its demonstrative password before use.
`AFOS_DATABASE_URL` is independently required: its user, password and database
must match the PostgreSQL values. Percent-encode reserved URL characters in the
URL only; the PostgreSQL password remains the original literal value.

## Local PostgreSQL with PowerShell

From the repository root:

```powershell
Copy-Item infra/.env.example infra/.env
docker compose --env-file infra/.env -f infra/compose.yaml up -d --wait postgres
$env:AFOS_DATABASE_URL = "postgresql+psycopg://afos_demo:replace-with-a-local-demo-p%40ssword@127.0.0.1:5432/afos_demo"
$env:AFOS_TEST_DATABASE_URL = $env:AFOS_DATABASE_URL
```

The service publishes only on loopback and keeps data in a Compose-project-scoped
named volume. Stop the container while preserving that volume with:

```powershell
docker compose --env-file infra/.env -f infra/compose.yaml stop postgres
```

Remove the container and network, still preserving data, with:

```powershell
docker compose --env-file infra/.env -f infra/compose.yaml down
```

Use `docker compose --env-file infra/.env -f infra/compose.yaml down --volumes`
only as a separate, deliberate action when discarding the local development
database.

## Alembic commands

Run commands from `apps/api`; `alembic.ini` resolves the script directory relative
to its own location:

```powershell
Set-Location apps/api
alembic upgrade head
alembic current
alembic history --verbose
alembic downgrade base
```

Online migrations use synchronous psycopg 3. Alembic wraps each migration run in
its transaction boundary; a failed PostgreSQL migration is rolled back. Offline
mode emits PostgreSQL SQL without opening a connection, for example
`alembic upgrade head --sql`.

Operational rollback means selecting the reviewed target revision, taking any
required backup, stopping writers, running `alembic downgrade <revision>`, and
verifying `alembic current` before writers resume. A downgrade cannot by itself
recover data removed by a later migration.

Every AFOS `CheckConstraint` must have an explicit semantic name. The shared
naming convention prefixes it deterministically as
`ck_<table_name>_<explicit_name>` and rejects anonymous checks.

This foundation does not connect sessions to the HTTP composition root, remove
Supabase, inspect or migrate hosted Supabase data, or add application tables.
Those changes require later approved contracts and migrations.
