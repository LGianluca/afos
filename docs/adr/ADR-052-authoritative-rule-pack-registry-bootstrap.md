# ADR-052: Authoritative Rule Pack registry bootstrap

## Stato

Accepted for implementation; production bootstrap remains fail-closed until the
three authoritative artifact directories are supplied read-only.

## Decisione

AFOS installs the governed Rule Pack release registry as an immutable filesystem
snapshot. It is not a relational entity and is not seeded through PostgreSQL,
SQLAlchemy, or Alembic. The authoritative chain is:

```text
Rule Pack -> human approval -> governed release -> governed registry entry
          -> canonical registry snapshot -> server-controlled runtime loader
```

`app.rule_packs.registry_bootstrap` replays the existing Piemonte governance chain,
validates every file and copy boundary in `registry-001`, uses the existing v1
registry models, hashes, canonical JSON serialization, and server-controlled
validation path, and publishes the exact authoritative `05-registry-snapshot.json`
bytes to an explicit absolute path. It does not construct registry decisions from
operator metadata. `app.cli.bootstrap_rule_pack_registry` is only a non-interactive
adapter.

On runtimes that expose the required directory-descriptor primitives, installation
anchors operations to the verified parent descriptor, writes and synchronizes a
temporary sibling, and performs atomic no-overwrite publication. A missing
destination is installed, byte-identical content is accepted without rewrite, and
different or unsafe existing content fails closed. Explicit `..`, parent identity
changes, symlinks, detectable reparse points, non-regular files, and multiply linked
files are rejected. A runtime lacking the required primitives fails closed. Failures
expose only static error text.

The Compose API uses `app.main:create_configured_app --factory`, waits for the one-shot
`registry-bootstrap` service, and mounts the dedicated registry volume read-only.
Approval, release, and registry directories are operator-supplied read-only artifact mounts;
the approved Rule Pack is packaged into the backend image. This change is independent
of PR64 and does not use or depend on its frontend work.

## Authoritative anchors

- Rule Pack ID: `IT.PIE.VDPMI2026`
- Rule Pack version: `0.2.1`
- measure version: `V7_17.07.2026`
- governed release ID: `IT.PIE.VDPMI2026.0.2.1.RELEASE.001`
- approval record SHA-256: `8da52e5d470d74ea5555caf286eae588d2e18de6a14ce37e67beb68a994c046a`
- release SHA-256: `4ed2dd26ef2013c55bbdffb6b17f55fd41cf93c3d241b85286ddfd56381d93ba`
- executable Rule Pack SHA-256: `b36bdd93b1b456e717754134c7b07da5949074e596d9477c72ce16e0eaf92667`
- Rule Pack byte-tree SHA-256: `405be35574101e6dcb3fe821efc461c2305f57c953148d047841e564896c3b93`
- registry entry ID: `IT.PIE.VDPMI2026.0.2.1.REGISTRY-ENTRY.001`
- registry entry SHA-256: `7d0fb6f14971c708d7f3863b3012c3f0fbb8dc506f3f8fb9930ff933dd959bba`
- registry ID: `AFOS.GOVERNED-RULE-PACK-REGISTRY.001`
- registry SHA-256: `cb393c9a86826d7c100992c835a1fde0740494e22a9de8f2bcbcda4c81cdd97e`
- activation: `ACTIVE`, `2026-08-03` through `2026-12-31`

The repository does not contain authoritative `approval-001`, `release-001`, or
`registry-001`. Compose requires their host paths and fails before startup when any
mount input is absent. Registry IDs and activation metadata come only from the pinned,
validated `registry-001`; they are not environment or CLI parameters.

## Conseguenze

Registry loading happens once per configured application instance. Providers remain
immutable and request handling performs no environment or filesystem registry reads.
There is no hot reload, watcher, upload, mutation endpoint, database seed, remote
download, automatic approval, or automatic promotion. A future multi-release registry,
signature mechanism, and remote artifact distribution require separate decisions.
