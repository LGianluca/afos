"""Sanitized persistence failures independent from database and HTTP libraries."""


class PersistenceError(RuntimeError):
    """Base class for failures owned by the persistence boundary."""


class PersistenceConfigurationError(PersistenceError, ValueError):
    """Persistence configuration is missing, malformed, or unsupported."""


class PersistenceInitializationError(PersistenceError):
    """The configured infrastructure adapter could not be initialized."""


class PersistenceUnavailableError(PersistenceError):
    """A configured persistence resource could not be acquired."""


class PersistenceOperationError(PersistenceError):
    """A persistence operation failed after resource acquisition."""
