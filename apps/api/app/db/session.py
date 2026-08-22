"""SQLAlchemy adapter for the version-neutral persistence boundary."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import cast

from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.db.config import database_url_from_env as database_url_from_env
from app.db.config import normalize_database_url
from app.persistence.errors import (
    PersistenceConfigurationError,
    PersistenceInitializationError,
    PersistenceUnavailableError,
)
from app.persistence.unit_of_work import unit_of_work_scope

_ENGINE_CONFIGURATION_INVALID = "PostgreSQL engine configuration is invalid"
_SESSION_ACQUISITION_FAILED = "PostgreSQL session acquisition failed"
DatabaseConfigurationError = PersistenceConfigurationError


def create_engine_from_url(database_url: str) -> Engine:
    """Validate the boundary again and lazily create the synchronous engine."""
    normalized_url = normalize_database_url(database_url)
    try:
        return create_engine(normalized_url, pool_pre_ping=True)
    except Exception:
        raise PersistenceInitializationError(_ENGINE_CONFIGURATION_INVALID) from None


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a transaction-explicit SQLAlchemy session factory."""
    return sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
        close_resets_only=False,
    )


def acquire_session(session_factory: Callable[[], Session]) -> Session:
    """Acquire one session and sanitize only expected SQLAlchemy failures."""
    try:
        return session_factory()
    except SQLAlchemyError:
        raise PersistenceUnavailableError(_SESSION_ACQUISITION_FAILED) from None


@contextmanager
def session_scope(session_factory: Callable[[], Session]) -> Iterator[Session]:
    """Adapt a SQLAlchemy session factory to the application unit-of-work port."""
    with unit_of_work_scope(lambda: acquire_session(session_factory)) as unit_of_work:
        yield cast(Session, unit_of_work)
