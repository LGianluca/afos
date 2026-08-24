# Authoritative Rule Pack registry bootstrap v1

## Boundary and trust model

The bootstrap is a domain/filesystem operation with no FastAPI, database, network,
retry, or sleep dependency. All input documents are untrusted until their exact
inventory, checksums, restricted JSON encoding, strict schemas, governed bindings,
and replay results have been verified.

Inputs are explicit absolute paths to:

1. the immutable Piemonte approval artifact directory (`00`-`10` plus
   `SHA256SUMS.txt`);
2. the immutable governed release directory (`00`-`03` plus `SHA256SUMS.txt`);
3. the immutable governed registry directory (`00`-`05` plus `SHA256SUMS.txt`);
4. the packaged Piemonte Rule Pack root;
5. the final registry snapshot destination.

The existing Piemonte replay verifies Rule Pack identity/version, the 12 approved
interpretations and rules, the 49 tests, human-confirmed approval, release status,
release hash, executable catalog and Rule Pack hashes, and the Rule Pack tree hash.
The registry entry and snapshot are parsed through the existing governed v1 models,
hashes, canonical compact sorted-key UTF-8-plus-LF representation, and server-controlled
preflight. All duplicated approval/release files must be byte-identical across artifact
directories. Every pinned ID, hash, activation state, and date must match. Publication
uses the authoritative snapshot bytes; no registry decision is rebuilt from parameters.

## Filesystem publication

The destination and all parents must be controlled, absolute, non-link paths without
explicit `..`. The parent must already exist. Output is bounded to 1 MiB. Its stable
`st_dev`/`st_ino` identity is retained and checked against an open directory descriptor.
If descriptor-relative open/stat/link/unlink with no-follow behavior is unavailable,
publication is unsupported and fails closed. If the deterministic temporary sibling
exists, it is removed only when descriptor and path metadata identify the same
single-link regular file; any unsafe object fails closed.

Publication order is:

```text
authoritative bytes in memory -> strict governed validation -> parent descriptor
-> exclusive descriptor-relative sibling write -> flush/fsync -> descriptor/path
identity, type, reparse, link-count and size checks -> descriptor-relative atomic
no-overwrite link publish -> parent synchronization -> sibling removal
```

The brief second link is to the already complete synchronized inode; partial registry
bytes are never published. A concurrent destination creation is compared through the
server-controlled loader. Identical bytes succeed without rewrite; different bytes
fail with a conflict. Cleanup runs on every handled failure path.

## Runtime topology

```text
packaged Rule Pack + approval(ro) + release(ro) + registry(ro)
                    |
             registry-bootstrap
                    |
        afos-rule-pack-registry volume (rw)
                    |
       configured API application (ro mount)
                    |
       immutable governed v2 API provider
```

The image runs as UID/GID 10001 and initializes the registry volume directory with
that ownership. Both bootstrap and API drop all capabilities, set
`no-new-privileges`, use a read-only root filesystem, and have a bounded `/tmp`.
The API receives only
`AFOS_GOVERNED_RULE_PACK_RELEASE_REGISTRY_PATH=/var/lib/afos-rule-pack-registry/registry.json`
and is constructed through `create_configured_app`. Missing or invalid configuration
prevents startup. `/health` and private fail-closed `/ready` retain their contracts.

No public endpoint, OpenAPI schema, evaluation semantics, canonicalization rule,
identifier, hash, ordering policy, ORM model, migration, or database table changes.
