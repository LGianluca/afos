#!/bin/sh
set -eu

export POSTGRES_MIGRATION_PASSWORD="$(cat /run/secrets/postgres_migration_password)"
export POSTGRES_RUNTIME_PASSWORD="$(cat /run/secrets/postgres_runtime_password)"

psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -v ON_ERROR_STOP=1 <<'SQL'
\getenv migration_password POSTGRES_MIGRATION_PASSWORD
\getenv runtime_password POSTGRES_RUNTIME_PASSWORD
\getenv database_name POSTGRES_DB
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'afos_migrator') THEN
    CREATE ROLE afos_migrator LOGIN PASSWORD :'migration_password';
  ELSE
    ALTER ROLE afos_migrator LOGIN PASSWORD :'migration_password';
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'afos_runtime') THEN
    CREATE ROLE afos_runtime LOGIN PASSWORD :'runtime_password';
  ELSE
    ALTER ROLE afos_runtime LOGIN PASSWORD :'runtime_password';
  END IF;
END
$$;
ALTER DATABASE :"database_name" OWNER TO afos_migrator;
GRANT CONNECT ON DATABASE :"database_name" TO afos_runtime;
GRANT USAGE ON SCHEMA public TO afos_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE afos_migrator IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO afos_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE afos_migrator IN SCHEMA public
  GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO afos_runtime;
SQL
