"""Typed application failures without HTTP or infrastructure details."""


class ApplicationError(RuntimeError):
    """Base class for sanitized application-boundary failures."""


class ApplicationValidationError(ApplicationError, ValueError):
    """A semantically invalid application request."""


class ApplicationUnavailableError(ApplicationError):
    """A required application capability is not configured."""


class ApplicationExecutionError(ApplicationError):
    """An application workflow failed without a safe public detail."""
