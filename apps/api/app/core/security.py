"""Bounded Argon2id primitives for the persistent password foundation."""

from __future__ import annotations

import hashlib
import secrets

from argon2 import PasswordHasher, extract_parameters
from argon2.exceptions import InvalidHashError, VerificationError
from argon2.low_level import Type

PASSWORD_MIN_CHARACTERS = 12
PASSWORD_MAX_CHARACTERS = 256
PASSWORD_MAX_UTF8_BYTES = 512
PASSWORD_HASH_MAX_CHARACTERS = 512
SESSION_TOKEN_BYTES = 32
SESSION_TOKEN_MAX_CHARACTERS = 512
SESSION_TOKEN_MAX_UTF8_BYTES = 1024
SESSION_TOKEN_ALPHABET = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
)

ARGON2_TIME_COST = 3
ARGON2_MEMORY_COST_KIB = 65_536
ARGON2_PARALLELISM = 4
ARGON2_HASH_LENGTH = 32
ARGON2_SALT_LENGTH = 16
ARGON2_VERSION = 19

_PASSWORD_INVALID = "password is invalid"
_PASSWORD_HASH_INVALID = "password hash is invalid"
_PASSWORD_VERIFICATION_FAILED = "password verification failed"

_PASSWORD_HASHER = PasswordHasher(
    time_cost=ARGON2_TIME_COST,
    memory_cost=ARGON2_MEMORY_COST_KIB,
    parallelism=ARGON2_PARALLELISM,
    hash_len=ARGON2_HASH_LENGTH,
    salt_len=ARGON2_SALT_LENGTH,
    type=Type.ID,
)


class PasswordPolicyError(ValueError):
    """Raised with a static message for password policy violations."""


class PasswordHashError(ValueError):
    """Raised with a static message for unsafe or malformed encoded hashes."""


class PasswordVerificationError(ValueError):
    """Raised without sensitive values when rehash verification fails."""


def _validated_password(password: object) -> str:
    if type(password) is not str:
        raise PasswordPolicyError(_PASSWORD_INVALID)
    if not PASSWORD_MIN_CHARACTERS <= len(password) <= PASSWORD_MAX_CHARACTERS:
        raise PasswordPolicyError(_PASSWORD_INVALID)
    try:
        encoded = password.encode("utf-8")
    except UnicodeError:
        raise PasswordPolicyError(_PASSWORD_INVALID) from None
    if len(encoded) > PASSWORD_MAX_UTF8_BYTES:
        raise PasswordPolicyError(_PASSWORD_INVALID)
    return password


def _validated_hash(encoded: object) -> str:
    if type(encoded) is not str or not encoded or len(encoded) > PASSWORD_HASH_MAX_CHARACTERS:
        raise PasswordHashError(_PASSWORD_HASH_INVALID)
    if not encoded.isascii():
        raise PasswordHashError(_PASSWORD_HASH_INVALID)
    try:
        parameters = extract_parameters(encoded)
    except Exception:
        raise PasswordHashError(_PASSWORD_HASH_INVALID) from None
    if (
        parameters.type is not Type.ID
        or parameters.version != ARGON2_VERSION
        or not 1 <= parameters.time_cost <= ARGON2_TIME_COST
        or not 8 <= parameters.memory_cost <= ARGON2_MEMORY_COST_KIB
        or not 1 <= parameters.parallelism <= ARGON2_PARALLELISM
        or not 16 <= parameters.hash_len <= ARGON2_HASH_LENGTH
        or not 8 <= parameters.salt_len <= ARGON2_SALT_LENGTH
    ):
        raise PasswordHashError(_PASSWORD_HASH_INVALID)
    return encoded


def validate_password_hash(encoded: object) -> str:
    """Validate the format and resource bounds of a persisted Argon2id hash."""
    return _validated_hash(encoded)


def hash_password(password: object) -> str:
    """Hash an exact built-in string after character and UTF-8 byte bounds."""
    validated = _validated_password(password)
    try:
        generated = _PASSWORD_HASHER.hash(validated)
        return _validated_hash(generated)
    except Exception:
        raise PasswordHashError(_PASSWORD_HASH_INVALID) from None


def verify_password(password: object, encoded: object) -> bool:
    """Fail closed for invalid passwords, malformed hashes, or verification errors."""
    try:
        validated_password = _validated_password(password)
        validated_hash = _validated_hash(encoded)
        return _PASSWORD_HASHER.verify(validated_hash, validated_password)
    except (PasswordPolicyError, PasswordHashError, VerificationError, InvalidHashError):
        return False
    except Exception:
        return False


def needs_rehash(encoded: object) -> bool:
    """Return whether a valid bounded hash differs from the declared policy."""
    validated_hash = _validated_hash(encoded)
    try:
        return _PASSWORD_HASHER.check_needs_rehash(validated_hash)
    except Exception:
        raise PasswordHashError(_PASSWORD_HASH_INVALID) from None


def rehash_password(password: object, encoded: object) -> str:
    """Verify and return either a fresh policy hash or the unchanged valid hash."""
    if not verify_password(password, encoded):
        raise PasswordVerificationError(_PASSWORD_VERIFICATION_FAILED)
    validated_hash = _validated_hash(encoded)
    return hash_password(password) if needs_rehash(validated_hash) else validated_hash


def new_session_token() -> str:
    """Generate a fresh URL-safe bearer token with 256 bits of entropy."""
    return secrets.token_urlsafe(SESSION_TOKEN_BYTES)


def session_token_digest(token: object) -> str:
    """Validate and hash a bearer token without retaining the raw value."""
    if (
        type(token) is not str
        or not token
        or len(token) > SESSION_TOKEN_MAX_CHARACTERS
        or any(character not in SESSION_TOKEN_ALPHABET for character in token)
    ):
        raise ValueError("session token is invalid")
    try:
        encoded = token.encode("utf-8")
    except UnicodeError:
        raise ValueError("session token is invalid") from None
    if len(encoded) > SESSION_TOKEN_MAX_UTF8_BYTES:
        raise ValueError("session token is invalid")
    return hashlib.sha256(encoded).hexdigest()
