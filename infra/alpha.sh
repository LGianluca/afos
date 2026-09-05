#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
ENV_FILE=${AFOS_ENV_FILE:-$ROOT/infra/.env}
OVERLAY=${AFOS_COMPOSE_OVERLAY:-}
COMMAND=${1:-}
set -- docker compose --project-directory "$ROOT" --env-file "$ENV_FILE" -f "$ROOT/infra/compose.yaml"
if [ -n "$OVERLAY" ]; then
  case "$OVERLAY" in
    production) set -- "$@" -f "$ROOT/infra/compose.production.yaml" ;;
    nginx) set -- "$@" -f "$ROOT/infra/compose.nginx.yaml" ;;
    *) echo "unsupported compose overlay: $OVERLAY" >&2; exit 2 ;;
  esac
fi

case "$COMMAND" in
  up) "$@" up -d --build ;;
  down) "$@" down ;;
  config) "$@" config ;;
  rebuild)
    "$@" down
    "$@" up -d --build
    ;;
  *) echo "usage: infra/alpha.sh {config|up|down|rebuild}" >&2; exit 2 ;;
esac
