# AFOS deployment configuration

The repository contains three configuration classes:

- `infra/.env.example` is for local development. It may expose loopback ports and API documentation.
- `infra/config/alpha.env.example` is the alpha template. Copy it into an external configuration store and set real domain and ACME values.
- `infra/config/production.env.example` is the production template. Values are supplied by the deployment secret/configuration manager, not Git.

Never put passwords, database URLs, access keys, session secrets, bootstrap credentials, or signed URLs in Git or command output. The Compose file accepts only paths to mounted secret files for credentials. Rotate database passwords, session signing material, object-storage keys, and bootstrap credentials through the external secret store; restart the affected services after rotation and remove the old credential only after all consumers are healthy.

## Alpha start/stop/rebuild

Create the secret files and an environment file outside Git, then run:

```sh
AFOS_ENV_FILE=/run/afos/alpha.env AFOS_COMPOSE_OVERLAY=production ./infra/alpha.sh up
AFOS_ENV_FILE=/run/afos/alpha.env AFOS_COMPOSE_OVERLAY=production ./infra/alpha.sh down
AFOS_ENV_FILE=/run/afos/alpha.env AFOS_COMPOSE_OVERLAY=production ./infra/alpha.sh rebuild
```

Start with `infra/config/alpha.env.example` or
`infra/config/production.env.example`. Before deployment, replace every
`/path/to/...` artifact directory with an absolute host path containing the
approved, release, and registry artifacts; those directories are mounted
read-only into the registry bootstrap job. Secret-file variables must point to
readable files supplied by the external secret manager.

The production overlay is also used for alpha because both environments terminate TLS at Caddy and expose only ports 80/443. Caddy renews certificates automatically through its persistent data volume. DNS must point the configured domain to the reverse proxy before the first `up`.

The startup dependency chain is PostgreSQL → migrations → registry bootstrap → tenant bootstrap → API → web → reverse proxy. Migration and bootstrap jobs are fail-closed and idempotent. The migration job verifies `AFOS_EXPECTED_ALEMBIC_REVISION`; a concurrent migration is rejected by the database advisory lock.

## Security boundary

Only Caddy publishes host ports in alpha/production. PostgreSQL, object storage, the registry volume, and the API are internal services. The API is reachable by the BFF over the backend network; `AFOS_API_BASE_URL` is server-only and is never exposed as a browser variable.

The API validates the exact allowed origins and trusted hosts at startup, disables documentation outside local, rejects unsafe requests from unknown origins, and fails closed on invalid authentication settings. Caddy enforces HTTPS, TLS 1.2/1.3, upload size, and proxy timeouts. Containers run non-root with a read-only filesystem, dropped capabilities, `no-new-privileges`, and CPU/memory/process limits.

Health endpoints are intentionally low-detail: `/health` is liveness and `/ready` is readiness. They do not disclose database, storage, filesystem, registry, or secret information. Keep application logs free of cookies, tokens, credentials, user secrets, and complete signed URLs.

The PR69 technical gate is documented in `docs/runbooks/technical-alpha-gate.md`; use `infra/alpha-gate.sh` for non-interactive Compose, health, and log-sensitivity preflight checks.
