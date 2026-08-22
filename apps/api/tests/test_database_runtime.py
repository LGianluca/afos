from __future__ import annotations

from collections.abc import Callable
from unittest.mock import Mock

import pytest
from sqlalchemy import text

from app.db.runtime import DatabaseRuntime, probe_database
from app.db.session import session_scope

DATABASE_URL = "postgresql+psycopg://user:password@database/afos"


class FakeConnection:
    def __init__(self, *, execute_error: Exception | None = None) -> None:
        self.execute_error = execute_error
        self.executions = 0
        self.exited = 0
        self.execution_options_calls: list[dict[str, str]] = []

    def __enter__(self) -> FakeConnection:
        return self

    def __exit__(self, *_args: object) -> None:
        self.exited += 1

    def execution_options(self, **options: str) -> FakeConnection:
        self.execution_options_calls.append(options)
        return self

    def execute(self, statement: object) -> None:
        assert str(statement) == str(text("SELECT 1"))
        self.executions += 1
        if self.execute_error is not None:
            raise self.execute_error


class FakeEngine:
    def __init__(
        self,
        connection_factory: Callable[[], FakeConnection],
        *,
        dispose_error: BaseException | None = None,
    ) -> None:
        self.connection_factory = connection_factory
        self.dispose_error = dispose_error
        self.connect_calls = 0
        self.dispose_calls = 0

    def connect(self) -> FakeConnection:
        self.connect_calls += 1
        return self.connection_factory()

    def dispose(self) -> None:
        self.dispose_calls += 1
        if self.dispose_error is not None:
            raise self.dispose_error


class FakeSession:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def commit(self) -> None:
        self.calls.append("commit")

    def rollback(self) -> None:
        self.calls.append("rollback")

    def close(self) -> None:
        self.calls.append("close")


def _runtime(engine: FakeEngine, **kwargs: object) -> DatabaseRuntime:
    return DatabaseRuntime(
        engine_factory=Mock(return_value=engine),  # type: ignore[arg-type]
        session_factory_factory=kwargs.get("session_factory_factory", Mock(return_value=object())),  # type: ignore[arg-type]
        readiness_probe=kwargs.get("readiness_probe", probe_database),  # type: ignore[arg-type]
    )


def test_runtime_creates_engine_once_and_binds_session_factory_to_it() -> None:
    engine = FakeEngine(FakeConnection)
    engine_factory = Mock(return_value=engine)
    session_factory = object()
    session_factory_factory = Mock(return_value=session_factory)
    runtime = DatabaseRuntime(
        engine_factory=engine_factory,  # type: ignore[arg-type]
        session_factory_factory=session_factory_factory,  # type: ignore[arg-type]
    )

    runtime.initialize({"AFOS_DATABASE_URL": DATABASE_URL})
    runtime.initialize({"AFOS_DATABASE_URL": "postgresql://other:secret@other/other"})

    engine_factory.assert_called_once_with(DATABASE_URL)
    session_factory_factory.assert_called_once_with(engine)
    assert runtime.engine is engine
    assert runtime.session_factory is session_factory
    assert engine.connect_calls == 0


def test_independent_runtimes_never_share_engine_or_session_factory() -> None:
    first_engine = FakeEngine(FakeConnection)
    second_engine = FakeEngine(FakeConnection)
    first = _runtime(first_engine)
    second = _runtime(second_engine)
    first.initialize({"AFOS_DATABASE_URL": DATABASE_URL})
    second.initialize({"AFOS_DATABASE_URL": DATABASE_URL})
    assert first.engine is first_engine
    assert second.engine is second_engine
    assert first.engine is not second.engine
    assert first.session_factory is not second.session_factory


def test_dispose_is_exactly_once_and_absent_without_an_engine() -> None:
    engine = FakeEngine(FakeConnection)
    runtime = _runtime(engine)
    runtime.initialize({"AFOS_DATABASE_URL": DATABASE_URL})
    runtime.dispose()
    runtime.dispose()
    assert engine.dispose_calls == 1
    assert runtime.engine is None
    assert runtime.session_factory is None

    unavailable_engine_factory = Mock()
    unavailable = DatabaseRuntime(engine_factory=unavailable_engine_factory)
    unavailable.initialize({})
    unavailable.dispose()
    unavailable.dispose()
    unavailable_engine_factory.assert_not_called()


def test_partial_initialization_disposes_candidate_and_stays_not_ready() -> None:
    engine = FakeEngine(FakeConnection)
    session_factory_factory = Mock(side_effect=RuntimeError("credential-canary"))
    runtime = _runtime(engine, session_factory_factory=session_factory_factory)
    runtime.initialize({"AFOS_DATABASE_URL": DATABASE_URL})
    assert engine.dispose_calls == 1
    assert runtime.engine is None
    assert runtime.session_factory is None
    assert runtime.is_ready() is False
    runtime.dispose()
    assert engine.dispose_calls == 1


@pytest.mark.parametrize("signal", [KeyboardInterrupt(), SystemExit()])
def test_control_exception_is_preserved_and_partial_engine_is_disposed(
    signal: BaseException,
) -> None:
    engine = FakeEngine(FakeConnection)
    runtime = _runtime(engine, session_factory_factory=Mock(side_effect=signal))
    with pytest.raises(type(signal)) as captured:
        runtime.initialize({"AFOS_DATABASE_URL": DATABASE_URL})
    assert captured.value is signal
    assert engine.dispose_calls == 1


def test_partial_cleanup_failure_adds_only_static_note_to_control_exception() -> None:
    marker = "postgresql://user:credential-canary@private/db"
    engine = FakeEngine(FakeConnection, dispose_error=RuntimeError(marker))
    signal = SystemExit()
    runtime = _runtime(engine, session_factory_factory=Mock(side_effect=signal))
    with pytest.raises(SystemExit) as captured:
        runtime.initialize({"AFOS_DATABASE_URL": DATABASE_URL})
    assert captured.value is signal
    assert engine.dispose_calls == 1
    assert getattr(signal, "__notes__", []) == [
        "AFOS database cleanup after initialization also failed"
    ]
    assert marker not in repr(signal.__notes__)


def test_probe_runs_once_without_retry_and_always_releases_connection() -> None:
    connection = FakeConnection()
    engine = FakeEngine(lambda: connection)
    runtime = _runtime(engine)
    runtime.initialize({"AFOS_DATABASE_URL": DATABASE_URL})
    assert runtime.is_ready() is True
    assert engine.connect_calls == 1
    assert connection.execution_options_calls == [{"isolation_level": "AUTOCOMMIT"}]
    assert connection.executions == 1
    assert connection.exited == 1

    failed_connection = FakeConnection(execute_error=RuntimeError("credential-canary"))
    failed_engine = FakeEngine(lambda: failed_connection)
    failed = _runtime(failed_engine)
    failed.initialize({"AFOS_DATABASE_URL": DATABASE_URL})
    assert failed.is_ready() is False
    assert failed_engine.connect_calls == 1
    assert failed_connection.execution_options_calls == [{"isolation_level": "AUTOCOMMIT"}]
    assert failed_connection.executions == 1
    assert failed_connection.exited == 1


def test_probe_failure_and_initialization_failure_are_sanitized() -> None:
    engine_factory = Mock(side_effect=RuntimeError("postgresql://user:secret@host/db"))
    runtime = DatabaseRuntime(engine_factory=engine_factory)
    runtime.initialize({"AFOS_DATABASE_URL": DATABASE_URL})
    assert runtime.is_ready() is False
    engine_factory.assert_called_once()

    engine = FakeEngine(FakeConnection)
    probe = Mock(side_effect=RuntimeError("driver-sensitive-marker"))
    runtime = _runtime(engine, readiness_probe=probe)
    runtime.initialize({"AFOS_DATABASE_URL": DATABASE_URL})
    assert runtime.is_ready() is False
    probe.assert_called_once_with(engine)


def test_runtime_session_factory_is_consumable_by_pr51_unit_of_work_boundary() -> None:
    engine = FakeEngine(FakeConnection)
    session = FakeSession()
    runtime = _runtime(
        engine,
        session_factory_factory=Mock(return_value=lambda: session),
    )
    runtime.initialize({"AFOS_DATABASE_URL": DATABASE_URL})
    factory = runtime.session_factory
    assert factory is not None

    with session_scope(factory):  # type: ignore[arg-type]
        pass

    assert session.calls == ["commit", "close"]
