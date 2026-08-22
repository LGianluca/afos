# Backend package architecture v1

## Ownership

`app.main` is the only composition root. It constructs each FastAPI application,
owns its lifespan and runtime containers, wires services to adapters, registers
routers in contract-preserving order, and exposes `app.main:app`.

`app.db.runtime` owns database lifecycle details: lazy SQLAlchemy engine creation,
session-factory creation, the readiness probe, cleanup and exception preservation.
It creates no engine at import time and remains separate from HTTP composition.

The remaining boundaries are:

| Package | Responsibility |
| --- | --- |
| `app.services` | Transport- and ORM-neutral application services and ports |
| `app.services.workflows` | Deterministic workflow orchestration |
| `app.api.lib` | Shared HTTP configuration, errors, request parsing, OpenAPI and runtime-state types |
| `app.api.routers` / `app.api.schemas` | Version-neutral system routes and schemas |
| `app.api.v1` / `app.api.v2` | Version policy and dependency providers |
| `app.api.<version>.routers` | HTTP parsing, dispatch and responses |
| `app.api.<version>.schema` | Version-owned request and response models |
| `app.api.<version>.errors` | Version-owned deterministic HTTP error mapping |
| `app.cli` | Operational command-line entrypoints |
| `app.models` | Deterministic domain and public-artifact models |
| `app.adapters`, `app.db`, `app.persistence` | External and persistence implementations |

Only `__init__.py`, `dependencies.py` and `policy.py` are direct files at each
version package root. Router, schema and error modules exist only in their named
subpackages. The singular directory name is `schema`.

## Import rules

Consumers import the owning module directly. Old `app.application`,
`app.workflows`, `app.api.shared`, `app.api.composition`, `app.schemas.system`,
`app.models.test`, flat v1/v2 router modules and plural versioned `schemas`
packages do not exist. There are no compatibility facades.

Services must not import FastAPI, Starlette, SQLAlchemy, ORM models or database
adapters. Routers must not import SQLAlchemy or ORM models. Adapters must not
import HTTP modules. V1 and V2 must not import one another.

## Command placement

The governed v2 operational smoke is invoked from `apps/api` with:

```text
python -m app.cli.governed_v2_operational_smoke
```

Rule-Pack-specific `_cli.py` modules remain under `app/rule_packs`.

## Contract invariants

This normalization is structural only. Public HTTP behavior, authentication and
tenancy semantics, persistence/UoW behavior, readiness and cleanup, OpenAPI and
snapshot bytes, deterministic ordering and hashes, and the Public Artifact
Contract are unchanged.
