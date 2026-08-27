#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
TARGET=${1:?usage: infra/freeze-alpha.sh /absolute/evidence/directory}
OVERLAY=${AFOS_COMPOSE_OVERLAY:-production}

case "$TARGET" in
  /*) ;;
  *) echo "evidence target must be an absolute path" >&2; exit 2 ;;
esac

cd "$ROOT"
if [ -n "$(git status --porcelain)" ]; then
  echo "working tree must be clean before freezing alpha" >&2
  exit 1
fi

mkdir -p "$TARGET"
commit=$(git rev-parse HEAD)
branch=$(git branch --show-current)
case "$OVERLAY" in
  production)
    compose_hash=$(sha256sum infra/compose.yaml infra/compose.production.yaml | sha256sum | awk '{print $1}')
    ;;
  nginx)
    compose_hash=$(sha256sum infra/compose.yaml infra/compose.nginx.yaml | sha256sum | awk '{print $1}')
    ;;
  *)
    echo "unsupported compose overlay: $OVERLAY" >&2
    exit 2
    ;;
esac
api_lock_hash=$(sha256sum apps/api/requirements-runtime.lock | awk '{print $1}')
web_lock_hash=$(sha256sum apps/web/package-lock.json | awk '{print $1}')
rule_pack_hash=$(find apps/api/app/rule_packs -type f -name '*.py' -print0 | sort -z | xargs -0 sha256sum | sha256sum | awk '{print $1}')
alembic_head=$(grep -h '^revision = ' apps/api/alembic/versions/*.py | tail -1 | sed 's/^revision = //' | tr -d "'\"")

{
  echo "baseline=INTERNAL_ALPHA_BASELINE_FROZEN"
  echo "git_commit=$commit"
  echo "git_branch=$branch"
  echo "compose_sha256=$compose_hash"
  echo "api_runtime_lock_sha256=$api_lock_hash"
  echo "web_lock_sha256=$web_lock_hash"
  echo "rule_pack_source_sha256=$rule_pack_hash"
  echo "alembic_head=$alembic_head"
  echo "generated_at_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$TARGET/baseline.manifest"

sha256sum "$TARGET/baseline.manifest" > "$TARGET/baseline.manifest.sha256"
chmod -R go-rwx "$TARGET"
echo "alpha baseline evidence created: $TARGET"
