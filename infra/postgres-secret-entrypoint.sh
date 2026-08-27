#!/bin/sh
set -eu

TARGET=/run/afos-secrets

mkdir -p "$TARGET"
chown postgres:postgres "$TARGET"
chmod 0700 "$TARGET"

for name in \
  postgres_admin_password \
  postgres_migration_password \
  postgres_runtime_password
do
  cp "/run/secrets/$name" "$TARGET/$name"
  chown postgres:postgres "$TARGET/$name"
  chmod 0400 "$TARGET/$name"
done

exec /usr/local/bin/docker-entrypoint.sh "$@"
