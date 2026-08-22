"""Canonical non-sensitive display-name policy."""

from __future__ import annotations

import unicodedata

DISPLAY_NAME_MAX_CHARACTERS = 200
DISPLAY_NAME_MAX_UTF8_BYTES = 800
_DISPLAY_NAME_INVALID = "display name is invalid"


class DisplayNameError(ValueError):
    """Raised with a static message for an invalid display name."""


def normalize_display_name(value: object) -> str:
    """Trim, normalize to NFC, and reject controls and excessive values."""
    if type(value) is not str or len(value) > DISPLAY_NAME_MAX_CHARACTERS:
        raise DisplayNameError(_DISPLAY_NAME_INVALID)
    try:
        encoded = value.encode("utf-8")
    except UnicodeError:
        raise DisplayNameError(_DISPLAY_NAME_INVALID) from None
    if len(encoded) > DISPLAY_NAME_MAX_UTF8_BYTES:
        raise DisplayNameError(_DISPLAY_NAME_INVALID)
    normalized = unicodedata.normalize("NFC", value.strip())
    if (
        not normalized
        or len(normalized) > DISPLAY_NAME_MAX_CHARACTERS
        or any(unicodedata.category(character).startswith("C") for character in normalized)
    ):
        raise DisplayNameError(_DISPLAY_NAME_INVALID)
    try:
        if len(normalized.encode("utf-8")) > DISPLAY_NAME_MAX_UTF8_BYTES:
            raise DisplayNameError(_DISPLAY_NAME_INVALID)
    except UnicodeError:
        raise DisplayNameError(_DISPLAY_NAME_INVALID) from None
    return normalized
