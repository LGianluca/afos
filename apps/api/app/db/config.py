"""PostgreSQL adapter configuration loaded explicitly at composition boundaries."""

from __future__ import annotations

import os
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.engine import make_url

from app.persistence.errors import PersistenceConfigurationError

DATABASE_URL_ENVIRONMENT_VARIABLE = "AFOS_DATABASE_URL"
DATABASE_URL_FILE_ENVIRONMENT_VARIABLE = "AFOS_DATABASE_URL_FILE"
_CONFIGURATION_MISSING = "AFOS_DATABASE_URL must be configured as a string"
_CONFIGURATION_INVALID = "AFOS_DATABASE_URL is not a valid database URL"
_DRIVER_INVALID = "AFOS_DATABASE_URL must use PostgreSQL with the psycopg driver"
_LOCATION_INVALID = "AFOS_DATABASE_URL must include a PostgreSQL host and database"
_ALLOWED_DRIVER_NAMES = frozenset({"postgresql", "postgresql+psycopg"})


@dataclass(frozen=True, slots=True)
class PersistenceSettings:
    """Validated runtime settings; credentials are excluded from representations."""

    database_url: str = field(repr=False)


def normalize_database_url(value: object) -> str:
    """Validate an untrusted value and return the synchronous psycopg URL."""
    if type(value) is not str or value.strip() == "":
        raise PersistenceConfigurationError(_CONFIGURATION_MISSING)
    if any(unicodedata.category(character) == "Cc" for character in value):
        raise PersistenceConfigurationError(_CONFIGURATION_INVALID)

    try:
        url = make_url(value)
        drivername = url.drivername
        host = url.host
        database = url.database
    except Exception:
        raise PersistenceConfigurationError(_CONFIGURATION_INVALID) from None

    if type(drivername) is not str or drivername not in _ALLOWED_DRIVER_NAMES:
        raise PersistenceConfigurationError(_DRIVER_INVALID)
    if type(host) is not str or host == "" or type(database) is not str or database == "":
        raise PersistenceConfigurationError(_LOCATION_INVALID)

    try:
        if drivername == "postgresql":
            url = url.set(drivername="postgresql+psycopg")
        rendered_url = url.render_as_string(hide_password=False)
    except Exception:
        raise PersistenceConfigurationError(_CONFIGURATION_INVALID) from None
    if type(rendered_url) is not str:
        raise PersistenceConfigurationError(_CONFIGURATION_INVALID)
    return rendered_url


def persistence_settings_from_env(
    environ: Mapping[str, str] | None = None,
) -> PersistenceSettings:
    """Read the runtime environment once and fail closed without fallback keys."""
    source = os.environ if environ is None else environ
    try:
        direct = source.get(DATABASE_URL_ENVIRONMENT_VARIABLE)
        file_name = (
            None if direct is not None else source.get(DATABASE_URL_FILE_ENVIRONMENT_VARIABLE)
        )
    except Exception:
        raise PersistenceConfigurationError(_CONFIGURATION_MISSING) from None
    if direct is not None and file_name is not None:
        raise PersistenceConfigurationError(_CONFIGURATION_INVALID)
    if file_name is not None:
        if type(file_name) is not str or not file_name or "\x00" in file_name:
            raise PersistenceConfigurationError(_CONFIGURATION_MISSING)
        try:
            value = Path(file_name).read_text(encoding="utf-8").rstrip("\r\n")
        except (OSError, UnicodeError):
            raise PersistenceConfigurationError(_CONFIGURATION_MISSING) from None
    else:
        value = direct
    return PersistenceSettings(database_url=normalize_database_url(value))


def database_url_from_env(environ: Mapping[str, str] | None = None) -> str:
    """Compatibility facade returning the validated URL from centralized settings."""
    return persistence_settings_from_env(environ).database_url
