"""PostgreSQL connection and unit-of-work factories."""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

DATABASE_URL_ENVIRONMENT_VARIABLE = "AFOS_DATABASE_URL"


class DatabaseConfigurationError(ValueError):
    """Raised when the API cannot obtain a valid PostgreSQL connection URL."""


def database_url_from_env(environ: Mapping[str, str] | None = None) -> str:
    """Return a validated PostgreSQL SQLAlchemy URL from the process environment."""
    source = os.environ if environ is None else environ
    value = source.get(DATABASE_URL_ENVIRONMENT_VARIABLE)
    if not isinstance(value, str) or not value.strip():
        raise DatabaseConfigurationError(
            f"{DATABASE_URL_ENVIRONMENT_VARIABLE} must be configured"
        )
    try:
        url = make_url(value)
    except Exception as error:
        raise DatabaseConfigurationError(
            "AFOS_DATABASE_URL is not a valid database URL"
        ) from error
    if url.get_backend_name() != "postgresql":
        raise DatabaseConfigurationError("AFOS_DATABASE_URL must use PostgreSQL")
    if not url.host or not url.database:
        raise DatabaseConfigurationError(
            "AFOS_DATABASE_URL must include a PostgreSQL host and database"
        )
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
    return url.render_as_string(hide_password=False)


def create_engine_from_url(database_url: str) -> Engine:
    """Create the synchronous PostgreSQL engine used by repository adapters."""
    return create_engine(database_url, pool_pre_ping=True)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a transaction-explicit SQLAlchemy session factory."""
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@contextmanager
def session_scope(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """Provide one transactional session and always release its connection."""
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
