from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import InvalidRequestError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.config import PersistenceSettings, database_url_from_env
from app.db.session import acquire_session, create_session_factory, session_scope
from app.persistence.errors import (
    PersistenceConfigurationError,
    PersistenceUnavailableError,
)
from app.persistence.unit_of_work import unit_of_work_scope

API_ROOT = Path(__file__).parents[1]
APP_ROOT = API_ROOT / "app"


class ControlSignal(BaseException):
    pass


class InMemoryUnitOfWork:
    """Transaction-only test adapter; it is not a production database."""

    def __init__(
        self,
        *,
        commit_error: BaseException | None = None,
        rollback_error: BaseException | None = None,
        close_error: BaseException | None = None,
    ) -> None:
        self.values: dict[str, str] = {}
        self.calls: list[str] = []
        self.closed = False
        self.commit_error = commit_error
        self.rollback_error = rollback_error
        self.close_error = close_error

    def commit(self) -> None:
        self.calls.append("commit")
        if self.commit_error is not None:
            raise self.commit_error

    def rollback(self) -> None:
        self.calls.append("rollback")
        self.values.clear()
        if self.rollback_error is not None:
            raise self.rollback_error

    def close(self) -> None:
        if self.closed:
            raise AssertionError("unit of work closed more than once")
        self.calls.append("close")
        self.closed = True
        if self.close_error is not None:
            raise self.close_error


class CountingFactory:
    def __init__(self) -> None:
        self.calls = 0
        self.created: list[InMemoryUnitOfWork] = []

    def __call__(self) -> InMemoryUnitOfWork:
        self.calls += 1
        unit_of_work = InMemoryUnitOfWork()
        self.created.append(unit_of_work)
        return unit_of_work


def test_nominal_scope_commits_and_closes_exactly_once() -> None:
    factory = CountingFactory()
    with unit_of_work_scope(factory) as unit_of_work:
        assert isinstance(unit_of_work, InMemoryUnitOfWork)
        unit_of_work.values["project"] = "isolated"

    assert factory.calls == 1
    assert factory.created[0].calls == ["commit", "close"]


def test_exception_rolls_back_closes_propagates_and_never_retries() -> None:
    factory = CountingFactory()
    signal = ControlSignal("stop")

    with pytest.raises(ControlSignal) as captured:
        with unit_of_work_scope(factory) as unit_of_work:
            assert isinstance(unit_of_work, InMemoryUnitOfWork)
            unit_of_work.values["uncommitted"] = "value"
            raise signal

    assert captured.value is signal
    assert factory.calls == 1
    assert factory.created[0].calls == ["rollback", "close"]
    assert factory.created[0].values == {}


def test_transaction_scopes_do_not_share_in_memory_state() -> None:
    factory = CountingFactory()
    with unit_of_work_scope(factory) as first:
        assert isinstance(first, InMemoryUnitOfWork)
        first.values["scope"] = "first"
    with unit_of_work_scope(factory) as second:
        assert isinstance(second, InMemoryUnitOfWork)
        assert second.values == {}

    assert factory.calls == 2
    assert first is not second
    assert all(item.calls == ["commit", "close"] for item in factory.created)


def test_commit_failure_is_not_retried_and_preserves_the_original_error() -> None:
    error = RuntimeError("commit-marker")
    unit_of_work = InMemoryUnitOfWork(commit_error=error)
    calls = 0

    def factory() -> InMemoryUnitOfWork:
        nonlocal calls
        calls += 1
        return unit_of_work

    with pytest.raises(RuntimeError) as captured:
        with unit_of_work_scope(factory):
            pass

    assert captured.value is error
    assert calls == 1
    assert unit_of_work.calls == ["commit", "rollback", "close"]


def test_commit_and_cleanup_failures_preserve_primary_error_with_static_notes() -> None:
    commit_error = RuntimeError("commit-marker")
    unit_of_work = InMemoryUnitOfWork(
        commit_error=commit_error,
        rollback_error=RuntimeError("sensitive-rollback-detail"),
        close_error=RuntimeError("sensitive-close-detail"),
    )
    calls = 0

    def factory() -> InMemoryUnitOfWork:
        nonlocal calls
        calls += 1
        return unit_of_work

    with pytest.raises(RuntimeError) as captured:
        with unit_of_work_scope(factory):
            pass

    assert captured.value is commit_error
    assert calls == 1
    assert unit_of_work.calls == ["commit", "rollback", "close"]
    assert getattr(commit_error, "__notes__", []) == [
        "AFOS persistence rollback also failed",
        "AFOS persistence close also failed",
    ]
    assert "sensitive" not in repr(commit_error.__notes__)


def test_close_failure_after_successful_commit_is_observable() -> None:
    close_error = RuntimeError("close-marker")
    unit_of_work = InMemoryUnitOfWork(close_error=close_error)

    with pytest.raises(RuntimeError) as captured:
        with unit_of_work_scope(lambda: unit_of_work):
            pass

    assert captured.value is close_error
    assert unit_of_work.calls == ["commit", "close"]


@pytest.mark.parametrize("signal", [KeyboardInterrupt(), SystemExit()])
def test_control_exception_preserves_identity_and_cleans_up_once(signal: BaseException) -> None:
    unit_of_work = InMemoryUnitOfWork()
    calls = 0

    def factory() -> InMemoryUnitOfWork:
        nonlocal calls
        calls += 1
        return unit_of_work

    with pytest.raises(type(signal)) as captured:
        with unit_of_work_scope(factory):
            raise signal

    assert captured.value is signal
    assert calls == 1
    assert unit_of_work.calls == ["rollback", "close"]


def test_sqlalchemy_session_acquisition_is_exactly_once() -> None:
    session = Session()
    calls = 0

    def factory() -> Session:
        nonlocal calls
        calls += 1
        return session

    assert acquire_session(factory) is session
    assert calls == 1
    session.close()


def test_sqlalchemy_acquisition_failure_is_sanitized_without_cleanup_or_retry() -> None:
    marker = "credential-canary"
    calls = 0
    cleanup_calls: list[str] = []

    class AcquisitionFailure(SQLAlchemyError):
        pass

    def factory() -> Session:
        nonlocal calls
        calls += 1
        raise AcquisitionFailure(marker)

    with pytest.raises(PersistenceUnavailableError) as captured:
        with session_scope(factory):
            cleanup_calls.append("body")

    assert calls == 1
    assert cleanup_calls == []
    assert str(captured.value) == "PostgreSQL session acquisition failed"
    assert marker not in repr(captured.value)
    assert captured.value.__cause__ is None


@pytest.mark.parametrize("error", [RuntimeError("application-marker"), KeyboardInterrupt()])
def test_acquisition_does_not_misclassify_non_sqlalchemy_errors(error: BaseException) -> None:
    calls = 0

    def factory() -> Session:
        nonlocal calls
        calls += 1
        raise error

    with pytest.raises(type(error)) as captured:
        acquire_session(factory)

    assert captured.value is error
    assert calls == 1


def _assert_permanently_closed(session: Session) -> None:
    with pytest.raises(InvalidRequestError, match="permanently closed"):
        session.execute(text("SELECT 1"))
    assert session.in_transaction() is False


def test_sqlalchemy_session_cannot_be_reused_after_nominal_scope() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        factory = create_session_factory(engine)
        with session_scope(factory) as session:
            session.execute(text("SELECT 1"))
        _assert_permanently_closed(session)
    finally:
        engine.dispose()


def test_sqlalchemy_session_cannot_be_reused_after_application_failure() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    error = RuntimeError("application-marker")
    try:
        factory = create_session_factory(engine)
        with pytest.raises(RuntimeError) as captured:
            with session_scope(factory) as session:
                session.execute(text("SELECT 1"))
                raise error
        assert captured.value is error
        _assert_permanently_closed(session)
    finally:
        engine.dispose()


def test_sqlalchemy_session_cannot_be_reused_after_commit_failure() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    error = RuntimeError("commit-marker")
    try:
        factory = create_session_factory(engine)
        with pytest.raises(RuntimeError) as captured:
            with session_scope(factory) as session:
                session.execute(text("SELECT 1"))

                def fail_commit() -> None:
                    raise error

                session.commit = fail_commit  # type: ignore[method-assign]
        assert captured.value is error
        _assert_permanently_closed(session)
    finally:
        engine.dispose()


def test_persistence_settings_and_boundary_errors_do_not_disclose_credentials() -> None:
    marker = "credential-canary"
    settings = PersistenceSettings(
        database_url=f"postgresql+psycopg://user:{marker}@localhost/afos"
    )
    assert marker not in repr(settings)
    assert marker not in str(settings)

    with pytest.raises(PersistenceConfigurationError) as captured:
        database_url_from_env({"AFOS_DATABASE_URL": f"malformed-{marker}"})
    assert marker not in repr(captured.value)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported.add(node.module)
    return imported


def _python_files(directory: Path) -> tuple[Path, ...]:
    return tuple(sorted(directory.rglob("*.py")))


def test_application_persistence_port_has_no_http_or_adapter_dependency() -> None:
    forbidden = ("fastapi", "sqlalchemy", "app.api", "app.db")
    for path in _python_files(APP_ROOT / "persistence"):
        assert not any(
            dependency == prefix or dependency.startswith(f"{prefix}.")
            for dependency in _imports(path)
            for prefix in forbidden
        ), path


def test_deterministic_domain_has_no_orm_http_or_database_dependency() -> None:
    forbidden = ("fastapi", "sqlalchemy", "psycopg", "app.api", "app.db")
    domain_files = (
        *_python_files(APP_ROOT / "models"),
        *_python_files(APP_ROOT / "rule_packs"),
        *_python_files(APP_ROOT / "rules"),
    )
    for path in domain_files:
        assert not any(
            dependency == prefix or dependency.startswith(f"{prefix}.")
            for dependency in _imports(path)
            for prefix in forbidden
        ), path


def test_api_versions_do_not_import_each_other() -> None:
    for version, other in (("v1", "v2"), ("v2", "v1")):
        for path in _python_files(APP_ROOT / "api" / version):
            assert not any(
                dependency == f"app.api.{other}" or dependency.startswith(f"app.api.{other}.")
                for dependency in _imports(path)
            ), path


def test_persistence_imports_do_not_read_environment_or_initialize_database() -> None:
    script = """
import os
import sqlalchemy

class HostileEnvironment:
    def get(self, *args, **kwargs):
        raise AssertionError("environment accessed during import")

def forbidden_engine(*args, **kwargs):
    raise AssertionError("engine created during import")

os.environ = HostileEnvironment()
sqlalchemy.create_engine = forbidden_engine
import app.persistence
import app.db.config
import app.db.session
import app.db.models
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=API_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stderr
