#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
ENV_FILE=${AFOS_ENV_FILE:-$ROOT/infra/.env}
OVERLAY=${AFOS_COMPOSE_OVERLAY:-production}
TARGET=${1:?usage: infra/backup-alpha.sh /absolute/backup/directory}

case "$TARGET" in
  /*) ;;
  *) echo "backup target must be an absolute path" >&2; exit 2 ;;
esac

compose() {
  if [ "$OVERLAY" = "production" ]; then
    docker compose --project-directory "$ROOT" --env-file "$ENV_FILE" \
      -f "$ROOT/infra/compose.yaml" -f "$ROOT/infra/compose.production.yaml" "$@"
  elif [ "$OVERLAY" = "nginx" ]; then
    docker compose --project-directory "$ROOT" --env-file "$ENV_FILE" \
      -f "$ROOT/infra/compose.yaml" -f "$ROOT/infra/compose.nginx.yaml" "$@"
  else
    echo "unsupported compose overlay: $OVERLAY" >&2
    exit 2
  fi
}

mkdir -p "$TARGET"

# Credentials are read inside the container and never enter the shell output.
compose exec -T postgres sh -c \
  'PGPASSWORD="$(cat /run/secrets/postgres_admin_password)" pg_dump --format=custom --no-owner --username "$POSTGRES_USER" "$POSTGRES_DB"' \
  > "$TARGET/postgres.dump"

api_id=$(compose ps -q api)
storage_id=$(compose ps -q object-storage)
if [ -z "$api_id" ] || [ -z "$storage_id" ]; then
  echo "api and object-storage must be running" >&2
  exit 1
fi

docker cp "$api_id:/var/lib/afos-rule-pack-registry/registry.json" "$TARGET/registry.json"
docker cp "$storage_id:/data" "$TARGET/object-storage"

(
  cd "$TARGET"
  sha256sum postgres.dump registry.json > manifest.sha256
  find object-storage -type f -print0 | sort -z | xargs -0 sha256sum >> manifest.sha256
)
chmod -R go-rwx "$TARGET"
echo "alpha backup created: $TARGET"
