"""Canonical email identity policy for the persistent user foundation."""

from __future__ import annotations

import unicodedata

from email_validator import validate_email

EMAIL_MAX_CHARACTERS = 320
EMAIL_MAX_UTF8_BYTES = 512
EMAIL_NORMALIZED_MAX_CHARACTERS = 320
_EMAIL_INVALID = "email is invalid"


class EmailIdentityError(ValueError):
    """Raised with a static message when an email is outside the AFOS policy."""


def normalize_email(value: object) -> str:
    """Return the canonical ASCII identity without performing DNS checks.

    AFOS trims surrounding Unicode whitespace, applies NFC, accepts an ASCII
    local part plus an ASCII or IDNA domain, and treats the complete identity
    as case-insensitive. The returned value is therefore lowercase ASCII.
    """
    if type(value) is not str:
        raise EmailIdentityError(_EMAIL_INVALID)
    if len(value) > EMAIL_MAX_CHARACTERS:
        raise EmailIdentityError(_EMAIL_INVALID)
    try:
        encoded = value.encode("utf-8")
    except UnicodeError:
        raise EmailIdentityError(_EMAIL_INVALID) from None
    if len(encoded) > EMAIL_MAX_UTF8_BYTES:
        raise EmailIdentityError(_EMAIL_INVALID)

    candidate = unicodedata.normalize("NFC", value.strip())
    if not candidate:
        raise EmailIdentityError(_EMAIL_INVALID)
    try:
        validated = validate_email(
            candidate,
            allow_smtputf8=False,
            check_deliverability=False,
        )
        ascii_email = validated.ascii_email
    except Exception:
        raise EmailIdentityError(_EMAIL_INVALID) from None
    if type(ascii_email) is not str:
        raise EmailIdentityError(_EMAIL_INVALID)

    normalized = ascii_email.lower()
    if len(normalized) > EMAIL_NORMALIZED_MAX_CHARACTERS or not normalized.isascii():
        raise EmailIdentityError(_EMAIL_INVALID)
    return normalized
