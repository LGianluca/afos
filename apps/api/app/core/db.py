"""PostgreSQL connection and unit-of-work factories."""

from __future__ import annotations

import os
import unicodedata
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

DATABASE_URL_ENVIRONMENT_VARIABLE = "AFOS_DATABASE_URL"
_CONFIGURATION_MISSING = "AFOS_DATABASE_URL must be configured as a string"
_CONFIGURATION_INVALID = "AFOS_DATABASE_URL is not a valid database URL"
_DRIVER_INVALID = "AFOS_DATABASE_URL must use PostgreSQL with the psycopg driver"
_LOCATION_INVALID = "AFOS_DATABASE_URL must include a PostgreSQL host and database"
_ENGINE_CONFIGURATION_INVALID = "PostgreSQL engine configuration is invalid"
_ALLOWED_DRIVER_NAMES = frozenset({"postgresql", "postgresql+psycopg"})


class DatabaseConfigurationError(ValueError):
    """Raised when the API cannot obtain a valid PostgreSQL connection URL."""


def _normalize_database_url(value: object) -> str:
    """Validate an untrusted value and return the synchronous psycopg URL."""
    if type(value) is not str or value.strip() == "":
        raise DatabaseConfigurationError(_CONFIGURATION_MISSING)
    if any(unicodedata.category(character) == "Cc" for character in value):
        raise DatabaseConfigurationError(_CONFIGURATION_INVALID)

    try:
        url = make_url(value)
        drivername = url.drivername
        host = url.host
        database = url.database
    except Exception:
        raise DatabaseConfigurationError(_CONFIGURATION_INVALID) from None

    if type(drivername) is not str or drivername not in _ALLOWED_DRIVER_NAMES:
        raise DatabaseConfigurationError(_DRIVER_INVALID)
    if type(host) is not str or host == "" or type(database) is not str or database == "":
        raise DatabaseConfigurationError(_LOCATION_INVALID)

    try:
        if drivername == "postgresql":
            url = url.set(drivername="postgresql+psycopg")
        rendered_url = url.render_as_string(hide_password=False)
    except Exception:
        raise DatabaseConfigurationError(_CONFIGURATION_INVALID) from None
    if type(rendered_url) is not str:
        raise DatabaseConfigurationError(_CONFIGURATION_INVALID)
    return rendered_url


def database_url_from_env(environ: Mapping[str, str] | None = None) -> str:
    """Read AFOS_DATABASE_URL exactly once and return a validated psycopg URL."""
    source = os.environ if environ is None else environ
    try:
        value = source.get(DATABASE_URL_ENVIRONMENT_VARIABLE)
    except Exception:
        raise DatabaseConfigurationError(_CONFIGURATION_MISSING) from None
    return _normalize_database_url(value)


def create_engine_from_url(database_url: str) -> Engine:
    """Validate the boundary again and lazily create the synchronous engine."""
    normalized_url = _normalize_database_url(database_url)
    try:
        return create_engine(normalized_url, pool_pre_ping=True)
    except Exception:
        raise DatabaseConfigurationError(_ENGINE_CONFIGURATION_INVALID) from None


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a transaction-explicit SQLAlchemy session factory."""
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@contextmanager
def session_scope(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """Commit on success; otherwise preserve the original error and clean up."""
    session = session_factory()
    try:
        yield session
        session.commit()
    except BaseException as error:
        try:
            session.rollback()
        except BaseException:
            BaseException.add_note(error, "AFOS database rollback also failed")
        try:
            session.close()
        except BaseException:
            BaseException.add_note(error, "AFOS database session close also failed")
        raise
    else:
        session.close()

