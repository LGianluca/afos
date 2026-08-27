#!/bin/sh
set -eu

TARGET=/run/afos-secrets
AFOS_UID=10001
AFOS_GID=10001

mkdir -p "$TARGET"
chmod 0700 "$TARGET"

for source in /run/secrets/*; do
  [ -f "$source" ] || continue
  destination="$TARGET/${source##*/}"
  cp "$source" "$destination"
  chmod 0400 "$destination"
  chown "$AFOS_UID:$AFOS_GID" "$destination"
done

chown "$AFOS_UID:$AFOS_GID" "$TARGET"

rewrite_file_variable() {
  variable=$1
  eval "value=\${$variable-}"
  case "$value" in
    /run/secrets/*)
      value="$TARGET/${value##*/}"
      export "$variable=$value"
      ;;
  esac
}

rewrite_file_variable AFOS_DATABASE_URL_FILE
rewrite_file_variable AFOS_BOOTSTRAP_ADMIN_PASSWORD_FILE
rewrite_file_variable AFOS_DOCUMENT_STORAGE_ACCESS_KEY_ID_FILE
rewrite_file_variable AFOS_DOCUMENT_STORAGE_SECRET_ACCESS_KEY_FILE

exec setpriv \
  --reuid="$AFOS_UID" \
  --regid="$AFOS_GID" \
  --init-groups \
  -- "$@"
