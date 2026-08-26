#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE="docker compose --project-directory '$ROOT' --env-file '$ROOT/infra/.env' -f '$ROOT/infra/compose.yaml'"

case "${1:-}" in
  up) eval "$COMPOSE up -d --build" ;;
  down) eval "$COMPOSE down" ;;
  rebuild)
    eval "$COMPOSE down"
    eval "$COMPOSE up -d --build"
    ;;
  *) echo "usage: infra/alpha.sh {up|down|rebuild}" >&2; exit 2 ;;
esac
