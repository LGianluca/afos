"""Fail-closed, single-runner Alembic migration entrypoint."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg
from alembic.config import Config

from alembic import command
from app.db.config import database_url_from_env

_LOCK_KEY = "afos:alembic:migrations:v1"
_EXPECTED_ENV = "AFOS_EXPECTED_ALEMBIC_REVISION"
_ERROR = "database migration failed"


def _expected_revision() -> str:
    value = os.environ.get(_EXPECTED_ENV)
    if type(value) is not str or not value or len(value) > 64 or not value.isascii():
        raise ValueError("expected migration revision is invalid")
    return value


def main() -> int:
    try:
        url = database_url_from_env()
        expected = _expected_revision()
        config_path = Path(os.environ.get("AFOS_ALEMBIC_CONFIG", "alembic.ini"))
        config = Config(str(config_path))
        script_location = config_path.parent / "alembic"
        config.set_main_option("script_location", str(script_location))
        config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
        psycopg_url = url.replace(
            "postgresql+psycopg://", "postgresql://", 1
        )
        with psycopg.connect(psycopg_url, autocommit=True) as lock_connection:
            lock_connection.execute(
                "SELECT pg_advisory_lock(hashtextextended(%s, 0))", (_LOCK_KEY,)
            )
            try:
                command.upgrade(config, "head")
                current = tuple(
                    row[0]
                    for row in lock_connection.execute(
                        "SELECT version_num FROM alembic_version ORDER BY version_num"
                    ).fetchall()
                )
                if current != (expected,):
                    raise RuntimeError("unexpected migration revision")
            finally:
                lock_connection.execute(
                    "SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (_LOCK_KEY,)
                )
        return 0
    except Exception:
        sys.stderr.write(f"{_ERROR}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
