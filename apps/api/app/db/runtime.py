"""Explicit per-application lifecycle for the SQLAlchemy adapter."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Protocol

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.db.config import database_url_from_env
from app.db.session import create_engine_from_url, create_session_factory

_INITIALIZATION_DISPOSE_NOTE = "AFOS database cleanup after initialization also failed"


class ReadinessProbe(Protocol):
    """Test the configured engine without exposing database failure details."""

    def __call__(self, engine: Engine) -> bool: ...


def probe_database(engine: Engine) -> bool:
    """Acquire one short-lived connection and run the minimal readiness query."""
    try:
        with engine.connect() as connection:
            connection.execution_options(isolation_level="AUTOCOMMIT").execute(text("SELECT 1"))
    except Exception:
        return False
    return True


class DatabaseRuntime:
    """Own one engine, its session factory, and its readiness probe."""

    def __init__(
        self,
        *,
        engine_factory: Callable[[str], Engine] = create_engine_from_url,
        session_factory_factory: Callable[[Engine], sessionmaker[Session]] = (
            create_session_factory
        ),
        readiness_probe: ReadinessProbe = probe_database,
    ) -> None:
        self._engine_factory = engine_factory
        self._session_factory_factory = session_factory_factory
        self._readiness_probe = readiness_probe
        self._engine: Engine | None = None
        self._session_factory: sessionmaker[Session] | None = None
        self._initialized = False
        self._disposed = False

    @property
    def engine(self) -> Engine | None:
        return self._engine

    @property
    def session_factory(self) -> sessionmaker[Session] | None:
        return self._session_factory

    def initialize(self, environ: Mapping[str, str] | None = None) -> None:
        """Read configuration and create the lazy engine at most once."""
        if self._initialized:
            return
        self._initialized = True

        candidate: Engine | None = None
        try:
            database_url = database_url_from_env(environ)
            candidate = self._engine_factory(database_url)
            session_factory = self._session_factory_factory(candidate)
        except Exception:
            if candidate is not None:
                try:
                    candidate.dispose()
                except Exception:
                    pass
            return
        except BaseException as error:
            if candidate is not None:
                try:
                    candidate.dispose()
                except BaseException:
                    BaseException.add_note(error, _INITIALIZATION_DISPOSE_NOTE)
            raise

        self._engine = candidate
        self._session_factory = session_factory

    def is_ready(self) -> bool:
        """Run exactly one injected probe when an engine is available."""
        engine = self._engine
        if engine is None or self._disposed:
            return False
        try:
            return self._readiness_probe(engine) is True
        except Exception:
            return False

    def dispose(self) -> None:
        """Dispose an owned engine no more than once."""
        if self._disposed:
            return
        self._disposed = True
        engine = self._engine
        self._engine = None
        self._session_factory = None
        if engine is not None:
            engine.dispose()


__all__ = ["DatabaseRuntime", "ReadinessProbe", "probe_database"]
