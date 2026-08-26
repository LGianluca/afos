# Alpha PostgreSQL and bootstrap environment

PR67 defines the reproducible local alpha environment. `infra/alpha.sh up` is
the single startup command; `down` stops services without deleting persistent
volumes; `rebuild` recreates containers while preserving PostgreSQL, registry,
and object-storage data.

Startup is ordered and fail-closed:

```text
PostgreSQL -> locked migration -> authoritative registry bootstrap
           -> tenant bootstrap -> API readiness -> web
```

PostgreSQL is pinned to `16.14-alpine3.22`. The database initialization script
creates separate `afos_migrator` and `afos_runtime` roles. Passwords and
database URLs are mounted as Compose secrets from paths outside the repository;
they are never committed or passed on command lines.

The migration container runs `app.cli.migrate`, which holds a PostgreSQL
advisory lock, upgrades to `head`, then verifies the exact
`AFOS_EXPECTED_ALEMBIC_REVISION`. It emits only a static failure message.

The tenant bootstrap reads its administrator password from a mounted secret.
It atomically creates the user, password credential, Organization, OWNER
membership, Workspace, and MANAGER membership. The JSON result contains only
stable identifiers and status. A matching rerun is accepted; changed identity,
tenant, workspace, or password configuration is rejected.

The rule-pack registry is bootstrapped from read-only authoritative inputs into
a persistent read-only API volume. MinIO is pinned and gets its own persistent
volume and internal service network. Only PostgreSQL, object storage, API, and
web ports are bound to loopback for local alpha use.

Create the secret files referenced by `infra/.env.example` before running the
startup command. Do not place secret values in `.env.example`, command output,
or source control.
