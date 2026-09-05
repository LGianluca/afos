#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
ENV_FILE=${AFOS_ENV_FILE:-$ROOT/infra/.env}
OVERLAY=${AFOS_COMPOSE_OVERLAY:-}
COMMAND=${1:-}

compose() {
  if [ "$OVERLAY" = "production" ]; then
    docker compose --project-directory "$ROOT" --env-file "$ENV_FILE" \
      -f "$ROOT/infra/compose.yaml" -f "$ROOT/infra/compose.production.yaml" "$@"
  elif [ "$OVERLAY" = "nginx" ]; then
    docker compose --project-directory "$ROOT" --env-file "$ENV_FILE" \
      -f "$ROOT/infra/compose.yaml" -f "$ROOT/infra/compose.nginx.yaml" "$@"
  elif [ -z "$OVERLAY" ]; then
    docker compose --project-directory "$ROOT" --env-file "$ENV_FILE" \
      -f "$ROOT/infra/compose.yaml" "$@"
  else
    echo "unsupported compose overlay: $OVERLAY" >&2
    exit 2
  fi
}

check_http() {
  base_url=${AFOS_ALPHA_BASE_URL:?AFOS_ALPHA_BASE_URL is required}
  health=$(curl --fail --silent --show-error --max-time 10 "$base_url/api/afos/health")
  case "$health" in
    *'"status":"ok"'*'"service":"afos-api"'*) ;;
    *) echo "alpha health contract failed" >&2; exit 1 ;;
  esac
  echo "alpha health: PASS"
}

audit_logs() {
  logs=$(compose logs --no-color 2>&1)
  if printf '%s\n' "$logs" | grep -Eiq '(password|secret|authorization: bearer|token=|signed.?url|set-cookie=)'; then
    echo "sensitive log material detected" >&2
    exit 1
  fi
  echo "log sensitivity audit: PASS"
}

case "$COMMAND" in
  config)
    compose config >/dev/null
    echo "compose configuration: PASS"
    ;;
  health)
    check_http
    ;;
  status)
    compose ps
    ;;
  logs-audit)
    audit_logs
    ;;
  preflight)
    compose config >/dev/null
    compose ps
    check_http
    audit_logs
    echo "technical alpha preflight: PASS"
    ;;
  *)
    echo "usage: infra/alpha-gate.sh {config|health|status|logs-audit|preflight}" >&2
    exit 2
    ;;
esac
