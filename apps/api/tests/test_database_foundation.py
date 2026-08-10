from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import inspect, text

from alembic import command
from app.db.base import Base
from app.db.session import (
    DatabaseConfigurationError,
    create_engine_from_url,
    database_url_from_env,
    session_scope,
)


def test_database_url_defaults_to_psycopg_driver() -> None:
    url = database_url_from_env(
        {"AFOS_DATABASE_URL": "postgresql://afos:afos@localhost:5432/afos"}
    )
    assert url == "postgresql+psycopg://afos:afos@localhost:5432/afos"


def test_database_url_rejects_missing_or_non_postgresql_values() -> None:
    with pytest.raises(DatabaseConfigurationError, match="must be configured"):
        database_url_from_env({})
    with pytest.raises(DatabaseConfigurationError, match="must use PostgreSQL"):
        database_url_from_env({"AFOS_DATABASE_URL": "sqlite:///afos.db"})


def test_database_url_does_not_fall_back_to_unexpected_environment_variables() -> None:
    with pytest.raises(DatabaseConfigurationError, match="must be configured"):
        database_url_from_env({"DATABASE_URL": "postgresql://afos:afos@localhost:5432/afos"})


def test_metadata_has_stable_constraint_naming_convention() -> None:
    assert Base.metadata.naming_convention is not None
    assert Base.metadata.naming_convention["pk"] == "pk_%(table_name)s"


def test_engine_factory_keeps_connection_creation_lazy() -> None:
    engine = create_engine_from_url(
        "postgresql+psycopg://afos:afos@localhost:5432/afos"
    )
    assert engine.url.get_backend_name() == "postgresql"


def test_session_scope_commits_and_closes_on_success() -> None:
    class FakeSession:
        committed = False
        closed = False

        def commit(self) -> None:
            self.committed = True

        def rollback(self) -> None:
            raise AssertionError("rollback should not run")

        def close(self) -> None:
            self.closed = True

    fake = FakeSession()
    with session_scope(lambda: fake):  # type: ignore[arg-type]
        pass
    assert fake.committed is True
    assert fake.closed is True


def test_session_scope_rolls_back_and_closes_on_error() -> None:
    class FakeSession:
        rolled_back = False
        closed = False

        def commit(self) -> None:
            raise AssertionError("commit should not run")

        def rollback(self) -> None:
            self.rolled_back = True

        def close(self) -> None:
            self.closed = True

    fake = FakeSession()
    with pytest.raises(RuntimeError, match="expected"):
        with session_scope(lambda: fake):  # type: ignore[arg-type]
            raise RuntimeError("expected")
    assert fake.rolled_back is True
    assert fake.closed is True


def test_upgrade_and_downgrade_empty_database_when_test_url_is_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_database_url = os.environ.get("AFOS_TEST_DATABASE_URL")
    if not test_database_url:
        pytest.skip("AFOS_TEST_DATABASE_URL is not configured")

    monkeypatch.setenv("AFOS_DATABASE_URL", test_database_url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "head")
    engine = create_engine_from_url(database_url_from_env())
    try:
        assert "alembic_version" in inspect(engine).get_table_names()
        with engine.connect() as connection:
            version = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
            assert version == "20260810_0001"
    finally:
        engine.dispose()

    command.downgrade(config, "base")
    engine = create_engine_from_url(database_url_from_env())
    try:
        assert "alembic_version" in inspect(engine).get_table_names()
        with engine.connect() as connection:
            version = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()
            assert version is None
    finally:
        engine.dispose()
