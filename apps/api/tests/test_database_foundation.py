from __future__ import annotations

import os
import subprocess
import sys
from io import StringIO
from pathlib import Path
from typing import Any
from unittest.mock import Mock
from uuid import UUID

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import CheckConstraint, Column, Integer, MetaData, Table, inspect, text
from sqlalchemy.exc import InvalidRequestError

import app.db.models.document  # noqa: F401
import app.db.models.dossier  # noqa: F401
import app.db.models.password_credential  # noqa: F401
import app.db.models.projects  # noqa: F401
import app.db.models.tenancy  # noqa: F401
import app.db.models.user  # noqa: F401
from alembic import command
from app.db.base import NAMING_CONVENTION, Base
from app.db.session import (
    DatabaseConfigurationError,
    create_engine_from_url,
    create_session_factory,
    database_url_from_env,
    session_scope,
)
from app.persistence.errors import PersistenceInitializationError

API_ROOT = Path(__file__).parents[1]
ALEMBIC_CONFIG = API_ROOT / "alembic.ini"
REVISION = "20260907_0011"
STATIC_CONFIGURATION_ERRORS = {
    "AFOS_DATABASE_URL must be configured as a string",
    "AFOS_DATABASE_URL is not a valid database URL",
    "AFOS_DATABASE_URL must use PostgreSQL with the psycopg driver",
    "AFOS_DATABASE_URL must include a PostgreSQL host and database",
}


@pytest.mark.parametrize(
    ("configured", "expected"),
    [
        (
            "postgresql://afos:afos@localhost:5432/afos",
            "postgresql+psycopg://afos:afos@localhost:5432/afos",
        ),
        (
            "postgresql+psycopg://afos:afos@localhost:5432/afos",
            "postgresql+psycopg://afos:afos@localhost:5432/afos",
        ),
    ],
)
def test_database_url_accepts_only_supported_forms(configured: str, expected: str) -> None:
    assert database_url_from_env({"AFOS_DATABASE_URL": configured}) == expected


@pytest.mark.parametrize(
    "configured",
    [
        "postgresql+asyncpg://user:password@host/database",
        "postgresql+pg8000://user:password@host/database",
        "postgresql+psycopg2://user:password@host/database",
        "mysql://user:password@host/database",
        "sqlite:///database.db",
    ],
)
def test_database_url_rejects_foreign_schemes_and_drivers(configured: str) -> None:
    with pytest.raises(DatabaseConfigurationError) as captured:
        database_url_from_env({"AFOS_DATABASE_URL": configured})
    assert str(captured.value) in STATIC_CONFIGURATION_ERRORS


@pytest.mark.parametrize("configured", [None, "", "   ", 42, object()])
def test_database_url_rejects_missing_blank_and_non_string_values(configured: object) -> None:
    environ = {} if configured is None else {"AFOS_DATABASE_URL": configured}
    with pytest.raises(DatabaseConfigurationError) as captured:
        database_url_from_env(environ)  # type: ignore[arg-type]
    assert str(captured.value) == "AFOS_DATABASE_URL must be configured as a string"


def test_database_url_rejects_hostile_string_subclass_without_calling_protocols() -> None:
    class HostileString(str):
        def strip(self, *args: object, **kwargs: object) -> str:
            raise AssertionError("sensitive-string-marker")

    with pytest.raises(DatabaseConfigurationError) as captured:
        database_url_from_env({"AFOS_DATABASE_URL": HostileString("postgresql://host/db")})
    assert str(captured.value) == "AFOS_DATABASE_URL must be configured as a string"


@pytest.mark.parametrize("control", ["\x00", "\x01", "\t", "\n", "\r", "\x7f", "\x85"])
def test_database_url_rejects_nul_and_control_characters(control: str) -> None:
    configured = f"postgresql://user:sensitive@host/database{control}marker"
    with pytest.raises(DatabaseConfigurationError) as captured:
        database_url_from_env({"AFOS_DATABASE_URL": configured})
    assert str(captured.value) == "AFOS_DATABASE_URL is not a valid database URL"
    assert "sensitive" not in str(captured.value)
    assert "marker" not in str(captured.value)


@pytest.mark.parametrize(
    "configured",
    [
        "sensitive malformed marker",
        "postgresql://user-marker:password-marker@/database-marker",
        "postgresql://user-marker:password-marker@host-marker",
        "postgresql:///database-marker",
    ],
)
def test_database_url_rejects_malformed_or_incomplete_urls(configured: str) -> None:
    with pytest.raises(DatabaseConfigurationError) as captured:
        database_url_from_env({"AFOS_DATABASE_URL": configured})
    assert str(captured.value) in STATIC_CONFIGURATION_ERRORS
    for marker in ("sensitive", "user-marker", "password-marker", "host-marker", "database-marker"):
        assert marker not in str(captured.value)


def test_database_url_reads_exactly_once_and_never_falls_back() -> None:
    class CountingEnvironment:
        reads = 0

        def get(self, key: str, default: object = None) -> object:
            self.reads += 1
            assert key == "AFOS_DATABASE_URL"
            return "postgresql://afos:afos@localhost/afos"

    environment = CountingEnvironment()
    assert database_url_from_env(environment) == "postgresql+psycopg://afos:afos@localhost/afos"  # type: ignore[arg-type]
    assert environment.reads == 1

    with pytest.raises(DatabaseConfigurationError):
        database_url_from_env({"DATABASE_URL": "postgresql://sensitive:marker@unexpected/fallback"})


def test_database_url_can_be_loaded_from_external_secret_file(tmp_path: Path) -> None:
    secret = tmp_path / "database-url"
    secret.write_text("postgresql://runtime:secret@postgres/afos\n", encoding="utf-8")

    assert database_url_from_env({"AFOS_DATABASE_URL_FILE": str(secret)}) == (
        "postgresql+psycopg://runtime:secret@postgres/afos"
    )


def test_hostile_mapping_parser_and_url_object_fail_closed_without_leakage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marker = "sensitive-hostile-marker"

    class HostileEnvironment:
        def get(self, key: str, default: object = None) -> object:
            raise RuntimeError(marker)

    with pytest.raises(DatabaseConfigurationError) as mapping_error:
        database_url_from_env(HostileEnvironment())  # type: ignore[arg-type]
    assert str(mapping_error.value) == "AFOS_DATABASE_URL must be configured as a string"

    def hostile_parser(value: str) -> object:
        raise RuntimeError(marker)

    monkeypatch.setattr("app.db.config.make_url", hostile_parser)
    with pytest.raises(DatabaseConfigurationError) as parser_error:
        database_url_from_env({"AFOS_DATABASE_URL": "postgresql://host/database"})
    assert str(parser_error.value) == "AFOS_DATABASE_URL is not a valid database URL"

    class HostileUrl:
        @property
        def drivername(self) -> str:
            raise RuntimeError(marker)

    monkeypatch.setattr("app.db.config.make_url", lambda value: HostileUrl())
    with pytest.raises(DatabaseConfigurationError) as object_error:
        database_url_from_env({"AFOS_DATABASE_URL": "postgresql://host/database"})
    assert str(object_error.value) == "AFOS_DATABASE_URL is not a valid database URL"

    class HostileRenderedUrl:
        drivername = "postgresql+psycopg"
        host = "host"
        database = "database"

        def render_as_string(self, *, hide_password: bool) -> object:
            return object()

    monkeypatch.setattr("app.db.config.make_url", lambda value: HostileRenderedUrl())
    with pytest.raises(DatabaseConfigurationError) as render_error:
        database_url_from_env({"AFOS_DATABASE_URL": "postgresql+psycopg://host/database"})
    assert str(render_error.value) == "AFOS_DATABASE_URL is not a valid database URL"

    for captured in (mapping_error, parser_error, object_error, render_error):
        assert marker not in str(captured.value)
        assert captured.value.__cause__ is None


def test_engine_factory_revalidates_driver_normalizes_and_stays_lazy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = object()
    create_engine = Mock(return_value=engine)
    monkeypatch.setattr("app.db.session.create_engine", create_engine)

    result = create_engine_from_url("postgresql://user:password@localhost/afos")
    assert result is engine
    create_engine.assert_called_once_with(
        "postgresql+psycopg://user:password@localhost/afos", pool_pre_ping=True
    )

    with pytest.raises(DatabaseConfigurationError):
        create_engine_from_url("postgresql+asyncpg://user:password@localhost/afos")
    assert create_engine.call_count == 1


def test_engine_factory_sanitizes_configuration_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marker = "sensitive-engine-marker"
    monkeypatch.setattr(
        "app.db.session.create_engine",
        Mock(side_effect=RuntimeError(marker)),
    )
    with pytest.raises(PersistenceInitializationError) as captured:
        create_engine_from_url("postgresql+psycopg://user:password@localhost/afos")
    assert str(captured.value) == "PostgreSQL engine configuration is invalid"
    assert marker not in str(captured.value)
    assert captured.value.__cause__ is None


def test_session_factory_has_explicit_transaction_configuration() -> None:
    engine = Mock()
    factory = create_session_factory(engine)
    assert factory.kw["bind"] is engine
    assert factory.kw["autoflush"] is False
    assert factory.kw["expire_on_commit"] is False
    assert factory.kw["close_resets_only"] is False


class FakeSession:
    def __init__(
        self,
        *,
        commit_error: BaseException | None = None,
        rollback_error: BaseException | None = None,
        close_error: BaseException | None = None,
    ) -> None:
        self.calls: list[str] = []
        self.commit_error = commit_error
        self.rollback_error = rollback_error
        self.close_error = close_error

    def commit(self) -> None:
        self.calls.append("commit")
        if self.commit_error is not None:
            raise self.commit_error

    def rollback(self) -> None:
        self.calls.append("rollback")
        if self.rollback_error is not None:
            raise self.rollback_error

    def close(self) -> None:
        self.calls.append("close")
        if self.close_error is not None:
            raise self.close_error


def test_session_scope_commits_and_closes_on_success() -> None:
    session = FakeSession()
    with session_scope(lambda: session):  # type: ignore[arg-type]
        pass
    assert session.calls == ["commit", "close"]


def test_session_scope_rolls_back_and_closes_preserving_application_error() -> None:
    session = FakeSession()
    application_error = RuntimeError("application-marker")
    with pytest.raises(RuntimeError) as captured:
        with session_scope(lambda: session):  # type: ignore[arg-type]
            raise application_error
    assert captured.value is application_error
    assert session.calls == ["rollback", "close"]


def test_session_scope_preserves_commit_error_and_attempts_cleanup() -> None:
    commit_error = RuntimeError("commit-marker")
    session = FakeSession(commit_error=commit_error)
    with pytest.raises(RuntimeError) as captured:
        with session_scope(lambda: session):  # type: ignore[arg-type]
            pass
    assert captured.value is commit_error
    assert session.calls == ["commit", "rollback", "close"]


def test_session_scope_cleanup_failures_never_hide_original_error() -> None:
    application_error = RuntimeError("application-marker")
    session = FakeSession(
        rollback_error=RuntimeError("rollback-sensitive-marker"),
        close_error=RuntimeError("close-sensitive-marker"),
    )
    with pytest.raises(RuntimeError) as captured:
        with session_scope(lambda: session):  # type: ignore[arg-type]
            raise application_error
    assert captured.value is application_error
    assert session.calls == ["rollback", "close"]
    assert getattr(application_error, "__notes__", []) == [
        "AFOS persistence rollback also failed",
        "AFOS persistence close also failed",
    ]


def test_session_scope_bypasses_hostile_add_note_override() -> None:
    class HostileApplicationError(RuntimeError):
        def add_note(self, note: str) -> None:
            raise AssertionError("hostile add_note must not run")

    application_error = HostileApplicationError("application-marker")
    session = FakeSession(rollback_error=RuntimeError("rollback-marker"))
    with pytest.raises(HostileApplicationError) as captured:
        with session_scope(lambda: session):  # type: ignore[arg-type]
            raise application_error
    assert captured.value is application_error
    assert session.calls == ["rollback", "close"]


def test_session_scope_propagates_close_failure_after_successful_commit() -> None:
    close_error = RuntimeError("close-marker")
    session = FakeSession(close_error=close_error)
    with pytest.raises(RuntimeError) as captured:
        with session_scope(lambda: session):  # type: ignore[arg-type]
            pass
    assert captured.value is close_error
    assert session.calls == ["commit", "close"]


def test_check_constraints_require_explicit_names() -> None:
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    with pytest.raises(InvalidRequestError, match="explicitly named"):
        Table(
            "anonymous_check",
            metadata,
            Column("value", Integer),
            CheckConstraint("value > 0"),
        )

    named_table = Table(
        "named_check",
        MetaData(naming_convention=NAMING_CONVENTION),
        Column("value", Integer),
        CheckConstraint("value > 0", name="positive_value"),
    )
    check = next(
        constraint
        for constraint in named_table.constraints
        if isinstance(constraint, CheckConstraint)
    )
    assert str(check.name) == "ck_named_check_positive_value"


def test_alembic_configuration_and_persistence_metadata_are_exact() -> None:
    config = Config(str(ALEMBIC_CONFIG))
    scripts = ScriptDirectory.from_config(config)
    revision = scripts.get_current_head()
    assert revision == REVISION
    script = scripts.get_revision(REVISION)
    assert script is not None
    assert script.down_revision == "20260907_0010"
    assert set(Base.metadata.tables) == {
        "users",
        "password_credentials",
        "user_sessions",
        "organizations",
        "organization_memberships",
        "workspaces",
        "workspace_memberships",
        "projects",
        "dossiers",
        "documents",
        "conversations",
        "conversation_messages",
        "conversation_turns",
        "conversation_turn_attempts",
    }
    assert Path(scripts.dir).resolve() == (API_ROOT / "alembic").resolve()


def test_offline_migration_generates_postgresql_sql_without_database_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = StringIO()
    monkeypatch.setenv("AFOS_DATABASE_URL", "postgresql+psycopg://user:password@unreachable/afos")
    command.upgrade(Config(str(ALEMBIC_CONFIG), output_buffer=output), "head", sql=True)
    sql = output.getvalue()
    assert REVISION in sql
    assert "CREATE TABLE alembic_version" in sql
    for table_name in Base.metadata.tables:
        assert f"CREATE TABLE {table_name}" in sql
    for constraint_name in (
        "pk_users",
        "uq_users_email_normalized",
        "ck_users_email_normalized_lowercase",
        "pk_password_credentials",
        "fk_password_credentials_user_id_users",
        "ck_password_credentials_password_hash_argon2id",
        "pk_user_sessions",
        "fk_user_sessions_user_id_users",
        "uq_user_sessions_token_digest",
    ):
        assert f"CONSTRAINT {constraint_name}" in sql
    assert "CREATE INDEX ix_projects_org_workspace_project" in sql
    assert "CREATE INDEX ix_dossiers_org_workspace_project_dossier" in sql
    assert "CREATE INDEX ix_documents_scope_document" in sql
    assert "CREATE TABLE user_sessions" in sql
    assert "CREATE TABLE projects" in sql
    assert "CREATE TABLE dossiers" in sql
    assert "CREATE TABLE documents" in sql
    assert "password_reset_tokens" not in sql


def test_offline_downgrade_removes_only_the_foundation_in_dependency_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = StringIO()
    monkeypatch.setenv("AFOS_DATABASE_URL", "postgresql+psycopg://user:password@unreachable/afos")
    command.downgrade(
        Config(str(ALEMBIC_CONFIG), output_buffer=output),
        "20260810_0002:base",
        sql=True,
    )
    sql = output.getvalue()
    drops = [
        "DROP TABLE password_credentials",
        "DROP TABLE users",
        "DROP TYPE user_status",
    ]
    assert all(statement in sql for statement in drops)
    assert [sql.index(statement) for statement in drops] == sorted(
        sql.index(statement) for statement in drops
    )
    assert "user_sessions" not in sql
    assert "password_reset_tokens" not in sql


def test_import_does_not_read_environment_or_create_engine() -> None:
    script = """
import os
import sqlalchemy
import sqlalchemy.orm

class HostileEnvironment:
    def get(self, *args, **kwargs):
        raise AssertionError("environment accessed during import")

def forbidden_engine(*args, **kwargs):
    raise AssertionError("engine created during import")

os.environ = HostileEnvironment()
sqlalchemy.create_engine = forbidden_engine
import app.core.identity
import app.core.security
import app.db
import app.db.models.password_credential
import app.db.models.user
import app.persistence
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=API_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def _configured_test_database_url() -> str:
    value = os.environ.get("AFOS_TEST_DATABASE_URL")
    if value is None:
        pytest.skip("AFOS_TEST_DATABASE_URL is not configured for this test runtime")
    assert type(value) is str and value.strip() != ""
    return value


def _current_revision(engine: Any) -> str | None:
    with engine.connect() as connection:
        result = connection.execute(text("SELECT version_num FROM alembic_version"))
        return result.scalar_one_or_none()


def test_real_postgresql_upgrade_downgrade_upgrade(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_database_url = _configured_test_database_url()
    monkeypatch.setenv("AFOS_DATABASE_URL", test_database_url)
    config = Config(str(ALEMBIC_CONFIG))
    engine = create_engine_from_url(database_url_from_env())
    try:
        if inspect(engine).get_table_names():
            command.downgrade(config, "base")
        assert inspect(engine).get_table_names() in ([], ["alembic_version"])

        command.upgrade(config, "head")
        assert set(inspect(engine).get_table_names()) == {
            "alembic_version",
            "user_sessions",
            "users",
            "password_credentials",
            "organizations",
            "organization_memberships",
            "workspaces",
            "workspace_memberships",
            "projects",
            "dossiers",
            "documents",
            "conversations",
            "conversation_messages",
            "conversation_turns",
            "conversation_turn_attempts",
        }
        assert _current_revision(engine) == REVISION

        command.downgrade(config, "base")
        assert inspect(engine).get_table_names() == ["alembic_version"]
        assert _current_revision(engine) is None

        command.upgrade(config, "head")
        assert set(inspect(engine).get_table_names()) == {
            "alembic_version",
            "user_sessions",
            "users",
            "password_credentials",
            "organizations",
            "organization_memberships",
            "workspaces",
            "workspace_memberships",
            "projects",
            "dossiers",
            "documents",
            "conversations",
            "conversation_messages",
            "conversation_turns",
            "conversation_turn_attempts",
        }
        assert _current_revision(engine) == REVISION
    finally:
        engine.dispose()


def test_real_postgresql_auth_migration_backfills_character_limits_and_downgrades(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_database_url = _configured_test_database_url()
    monkeypatch.setenv("AFOS_DATABASE_URL", test_database_url)
    config = Config(str(ALEMBIC_CONFIG))
    engine = create_engine_from_url(database_url_from_env())
    unicode_domain = "b\u00fccher.example"
    idna_domain = unicode_domain.encode("idna").decode("ascii")
    assert idna_domain == "xn--bcher-kva.example"
    idna_suffix = f"@{idna_domain}"

    def email_of_length(length: int) -> str:
        if length == 1:
            return "a"
        return ("a" * (length - len(idna_suffix))) + idna_suffix

    rows = [
        (UUID(int=4), email_of_length(320)),
        (UUID(int=2), email_of_length(200)),
        (UUID(int=1), email_of_length(1)),
        (UUID(int=3), email_of_length(201)),
    ]
    try:
        if inspect(engine).get_table_names():
            command.downgrade(config, "base")
        command.upgrade(config, "20260810_0002")
        with engine.begin() as connection:
            for user_id, email in rows:
                connection.execute(
                    text(
                        "INSERT INTO users "
                        "(user_id, email_normalized, status) "
                        "VALUES (:user_id, :email, CAST('ACTIVE' AS user_status))"
                    ),
                    {"user_id": user_id, "email": email},
                )

        command.upgrade(config, REVISION)
        with engine.connect() as connection:
            migrated = {
                row.user_id: (row.email_normalized, row.display_name)
                for row in connection.execute(
                    text(
                        "SELECT user_id, email_normalized, display_name "
                        "FROM users ORDER BY user_id DESC"
                    )
                )
            }
            lengths = connection.execute(
                text(
                    "SELECT user_id, char_length(display_name), octet_length(display_name) "
                    "FROM users"
                )
            ).all()
            unicode_probe = connection.execute(
                text(
                    "SELECT left(:value, 200), "
                    "char_length(left(:value, 200)), "
                    "octet_length(left(:value, 200))"
                ),
                {"value": "\u00e0" * 201},
            ).one()
        assert set(migrated) == {user_id for user_id, _email in rows}
        for user_id, email in rows:
            stored_email, display_name = migrated[user_id]
            assert stored_email == email
            assert display_name == email[:200]
            assert display_name is not None
            assert len(display_name) == min(len(email), 200)
        assert all(
            character_length == octet_length for _, character_length, octet_length in lengths
        )
        assert any("xn--bcher-kva" in email for _user_id, email in rows)
        assert unicode_probe == ("\u00e0" * 200, 200, 400)

        command.downgrade(config, "20260810_0002")
        columns = {column["name"] for column in inspect(engine).get_columns("users")}
        credential_columns = {
            column["name"] for column in inspect(engine).get_columns("password_credentials")
        }
        assert "display_name" not in columns
        assert "failed_login_count" not in credential_columns
        assert "locked_until" not in credential_columns
        assert "user_sessions" not in inspect(engine).get_table_names()
        with engine.connect() as connection:
            preserved = dict(
                connection.execute(
                    text("SELECT user_id, email_normalized FROM users ORDER BY user_id")
                ).all()
            )
        assert preserved == {user_id: email for user_id, email in rows}
    finally:
        engine.dispose()
