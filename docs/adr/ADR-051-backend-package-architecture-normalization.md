# ADR-051: Backend package architecture normalization

- Status: Accepted
- Date: 2026-08-22
- Scope: PR63 structural refactor

## Context

The backend had accumulated flat version packages, separate `application` and
`workflows` roots, and a second composition module. Those locations obscured
ownership without representing distinct runtime boundaries. Some paths on the
PR63 source branch were also partially moved and internally inconsistent.

## Decision

Normalize the backend package layout without changing behavior or public
contracts. `app.main` is the sole composition root: it owns `create_app`,
`create_configured_app`, the application lifespan, per-application runtime
construction, adapter/service wiring, router registration, and `app`.

`app.db.runtime` remains the sole database-runtime lifecycle owner. It retains
SQLAlchemy engine creation, session-factory creation, readiness probing and
engine disposal. SQLAlchemy implementation details do not move into `main.py`.

Transport-neutral application logic lives in `app.services`; workflows are
grouped in `app.services.workflows`. HTTP modules are split by responsibility:
routers in `api/<version>/routers`, request/response models in
`api/<version>/schema`, and error mapping in `api/<version>/errors`. Shared HTTP
utilities live in `app.api.lib`; system routes and schemas live in
`app.api.routers.system` and `app.api.schemas.system`.

Operational entrypoints live in `app.cli`. The governed v2 smoke command is now:

```text
python -m app.cli.governed_v2_operational_smoke
```

The legacy `application`, `workflows`, `api/shared`, `api/composition.py`,
`api/v1/schemas`, `schemas`, and `models/test.py` paths are deleted. The obsolete
top-level `supabase` directory is also removed. No compatibility shim or re-export
is provided: every consumer imports the owning module directly.

## Consequences

Package ownership is explicit and mechanically enforceable. Import migration is
mandatory and old imports must fail. The production entrypoint remains
`app.main:app`. Routes, methods, operation IDs, status codes, request and response
schemas, headers, cookies, authorization, transactions, readiness behavior,
OpenAPI bytes and the Public Artifact Contract are unchanged.
