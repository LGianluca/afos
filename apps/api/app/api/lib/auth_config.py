"""Authentication HTTP settings loaded only by the composition lifecycle."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

SESSION_COOKIE_SECURE_ENVIRONMENT_VARIABLE = "AFOS_SESSION_COOKIE_SECURE"
DEPLOYMENT_ENVIRONMENT_VARIABLE = "AFOS_ENV"
DEFAULT_SESSION_COOKIE_SECURE = True


class AuthenticationConfigurationError(ValueError):
    """Authentication runtime configuration is unavailable."""


@dataclass(frozen=True, slots=True)
class AuthenticationSettings:
    cookie_secure: bool


def authentication_settings_from_env(
    environ: Mapping[str, str] | None = None,
) -> AuthenticationSettings:
    """Read the cookie policy once, defaulting fail-safe to Secure."""
    source = os.environ if environ is None else environ
    try:
        value = source.get(SESSION_COOKIE_SECURE_ENVIRONMENT_VARIABLE)
    except Exception:
        raise AuthenticationConfigurationError("authentication configuration is invalid") from None
    environment = source.get(DEPLOYMENT_ENVIRONMENT_VARIABLE, "local")
    if value is None:
        return AuthenticationSettings(cookie_secure=DEFAULT_SESSION_COOKIE_SECURE)
    if type(value) is not str or value not in {"true", "false"}:
        raise AuthenticationConfigurationError("authentication configuration is invalid")
    if environment in {"alpha", "production"} and value != "true":
        raise AuthenticationConfigurationError("authentication configuration is invalid")
    return AuthenticationSettings(cookie_secure=value == "true")


__all__ = [
    "AuthenticationConfigurationError",
    "AuthenticationSettings",
    "DEFAULT_SESSION_COOKIE_SECURE",
    "SESSION_COOKIE_SECURE_ENVIRONMENT_VARIABLE",
    "authentication_settings_from_env",
]
