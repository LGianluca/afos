"""Database infrastructure owned by the API composition root."""

from app.db.base import Base
from app.db.config import (
    PersistenceSettings,
    database_url_from_env,
    persistence_settings_from_env,
)
from app.db.session import (
    DatabaseConfigurationError,
    acquire_session,
    create_engine_from_url,
    create_session_factory,
    session_scope,
)

__all__ = [
    "Base",
    "DatabaseConfigurationError",
    "PersistenceSettings",
    "acquire_session",
    "create_engine_from_url",
    "create_session_factory",
    "database_url_from_env",
    "persistence_settings_from_env",
    "session_scope",
]
