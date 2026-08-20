"""Version-neutral application persistence contracts."""

from app.persistence.errors import (
    PersistenceConfigurationError,
    PersistenceError,
    PersistenceInitializationError,
    PersistenceUnavailableError,
)
from app.persistence.unit_of_work import UnitOfWork, UnitOfWorkFactory, unit_of_work_scope

__all__ = [
    "PersistenceConfigurationError",
    "PersistenceError",
    "PersistenceInitializationError",
    "PersistenceUnavailableError",
    "UnitOfWork",
    "UnitOfWorkFactory",
    "unit_of_work_scope",
]
