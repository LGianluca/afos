from __future__ import annotations

from unittest.mock import MagicMock

from app.cli import migrate

REVISION = "20260825_0007"
DATABASE_URL = "postgresql+psycopg://migration:secret@postgres/afos"


def _connection() -> MagicMock:
    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.__exit__.return_value = None
    return connection


def test_migration_runner_holds_advisory_lock_and_verifies_head(monkeypatch) -> None:
    connection = _connection()
    connection.execute.return_value.fetchall.return_value = [(REVISION,)]
    monkeypatch.setenv("AFOS_DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("AFOS_EXPECTED_ALEMBIC_REVISION", REVISION)
    monkeypatch.setattr(migrate.psycopg, "connect", MagicMock(return_value=connection))
    monkeypatch.setattr(migrate.command, "upgrade", MagicMock())

    assert migrate.main() == 0
    assert connection.execute.call_count == 3
    assert "pg_advisory_lock" in connection.execute.call_args_list[0].args[0]
    assert connection.execute.call_args_list[1].args[0] == (
        "SELECT version_num FROM alembic_version ORDER BY version_num"
    )
    assert "pg_advisory_unlock" in connection.execute.call_args_list[2].args[0]
    migrate.psycopg.connect.assert_called_once_with(
        DATABASE_URL.replace("postgresql+psycopg://", "postgresql://", 1), autocommit=True
    )
    migrate.command.upgrade.assert_called_once()
    assert migrate.command.upgrade.call_args.args[1] == "head"


def test_migration_runner_fails_closed_on_unexpected_head(monkeypatch, capsys) -> None:
    connection = _connection()
    connection.execute.return_value.fetchall.return_value = [("unexpected",)]
    monkeypatch.setenv("AFOS_DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("AFOS_EXPECTED_ALEMBIC_REVISION", REVISION)
    monkeypatch.setattr(migrate.psycopg, "connect", MagicMock(return_value=connection))
    monkeypatch.setattr(migrate.command, "upgrade", MagicMock())

    assert migrate.main() == 1
    error = capsys.readouterr().err
    assert error == "database migration failed\n"
    assert "secret" not in error
    assert "pg_advisory_unlock" in connection.execute.call_args_list[-1].args[0]
