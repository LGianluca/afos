"""Authentication HTTP settings loaded only by the composition lifecycle."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

from app.core.identity import EmailIdentityError, normalize_email

SESSION_COOKIE_SECURE_ENVIRONMENT_VARIABLE = "AFOS_SESSION_COOKIE_SECURE"
INTERNAL_AUTHORIZED_EMAILS_ENVIRONMENT_VARIABLE = "AFOS_INTERNAL_AUTHORIZED_EMAILS"
DEPLOYMENT_ENVIRONMENT_VARIABLE = "AFOS_ENV"
DEFAULT_SESSION_COOKIE_SECURE = True


class AuthenticationConfigurationError(ValueError):
    """Authentication runtime configuration is unavailable."""


@dataclass(frozen=True, slots=True)
class AuthenticationSettings:
    cookie_secure: bool
    authorized_emails: frozenset[str] = frozenset()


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
        cookie_secure = DEFAULT_SESSION_COOKIE_SECURE
    else:
        if type(value) is not str or value not in {"true", "false"}:
            raise AuthenticationConfigurationError("authentication configuration is invalid")
        if environment in {"alpha", "production"} and value != "true":
            raise AuthenticationConfigurationError("authentication configuration is invalid")
        cookie_secure = value == "true"
    raw_authorized = source.get(INTERNAL_AUTHORIZED_EMAILS_ENVIRONMENT_VARIABLE)
    if raw_authorized is None:
        authorized_emails = frozenset()
    elif type(raw_authorized) is not str:
        raise AuthenticationConfigurationError("authentication configuration is invalid")
    else:
        try:
            values = tuple(item.strip() for item in raw_authorized.split(","))
            if not values or any(not item for item in values):
                raise ValueError
            authorized_emails = frozenset(normalize_email(item) for item in values)
        except (EmailIdentityError, ValueError):
            raise AuthenticationConfigurationError(
                "authentication configuration is invalid"
            ) from None
    return AuthenticationSettings(
        cookie_secure=cookie_secure,
        authorized_emails=authorized_emails,
    )


__all__ = [
    "AuthenticationConfigurationError",
    "AuthenticationSettings",
    "DEFAULT_SESSION_COOKIE_SECURE",
    "INTERNAL_AUTHORIZED_EMAILS_ENVIRONMENT_VARIABLE",
    "SESSION_COOKIE_SECURE_ENVIRONMENT_VARIABLE",
    "authentication_settings_from_env",
]
