"""Transport- and adapter-neutral authentication application boundary."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID

from app.core.display_name import DisplayNameError, normalize_display_name
from app.core.identity import EmailIdentityError, normalize_email
from app.core.security import (
    PasswordHashError,
    PasswordPolicyError,
    hash_password,
    needs_rehash,
    new_session_token,
    session_token_digest,
    verify_password,
)
from app.persistence.unit_of_work import UnitOfWork, unit_of_work_scope

_DUMMY_PASSWORD_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=4$"
    "bH13MQwx5bDminkpC7gshQ$TnPqgKvyr6P/Vz7H1kAMRAiP1qoPx8oRzeTUnUY9PtY"
)


class AuthenticationError(RuntimeError):
    """Base class for sanitized authentication failures."""


class AuthenticationValidationError(AuthenticationError, ValueError):
    """The request cannot satisfy the authentication input policy."""


class RegistrationConflictError(AuthenticationError):
    """Registration cannot create the requested identity."""


class AuthenticationFailedError(AuthenticationError):
    """Credentials or account state cannot be used for login."""


class AuthenticationRequiredError(AuthenticationError):
    """No active authenticated session was resolved."""


@dataclass(frozen=True, slots=True, repr=False)
class AuthenticatedUser:
    user_id: UUID
    email: str
    display_name: str
    status: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True, repr=False)
class AuthenticatedPrincipal:
    """Internal user/session binding; never serialized by the HTTP boundary."""

    user: AuthenticatedUser
    session_id: UUID


@dataclass(frozen=True, slots=True, repr=False)
class LoginAccount:
    user: AuthenticatedUser
    password_hash: str = field(repr=False)
    failed_login_count: int
    locked_until: datetime | None


@dataclass(frozen=True, slots=True, repr=False)
class LoginResult:
    user: AuthenticatedUser
    session_token: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class AuthenticationPolicy:
    maximum_failed_attempts: int = 5
    lockout_duration: timedelta = timedelta(minutes=15)
    session_lifetime: timedelta = timedelta(days=30)


class AuthenticationTransaction(UnitOfWork, Protocol):
    def register_user(
        self, email: str, display_name: str, password_hash: str
    ) -> AuthenticatedUser: ...

    def login_account_for_update(self, email: str) -> LoginAccount | None: ...

    def record_login_failure(
        self, user_id: UUID, failed_login_count: int, locked_until: datetime | None
    ) -> None: ...

    def record_login_success(
        self,
        user_id: UUID,
        password_hash: str | None,
        token_digest: str,
        now: datetime,
        expires_at: datetime,
    ) -> None: ...

    def resolve_session(self, token_digest: str, now: datetime) -> AuthenticatedUser | None: ...

    def resolve_principal(
        self, token_digest: str, now: datetime
    ) -> AuthenticatedPrincipal | None: ...

    def revoke_session(self, token_digest: str, now: datetime) -> None: ...


class AuthenticationTransactionFactory(Protocol):
    def __call__(self) -> AuthenticationTransaction: ...


class Clock(Protocol):
    def __call__(self) -> datetime: ...


class TokenGenerator(Protocol):
    def __call__(self) -> str: ...


def utc_now() -> datetime:
    return datetime.now(UTC)


class AuthenticationService:
    """Coordinate auth policy through one PR51 transaction per operation."""

    def __init__(
        self,
        transaction_factory: AuthenticationTransactionFactory,
        *,
        clock: Clock = utc_now,
        token_generator: TokenGenerator = new_session_token,
        policy: AuthenticationPolicy | None = None,
    ) -> None:
        self._transaction_factory = transaction_factory
        self._clock = clock
        self._token_generator = token_generator
        self._policy = AuthenticationPolicy() if policy is None else policy

    def register(self, email: object, display_name: object, password: object) -> AuthenticatedUser:
        try:
            canonical_email = normalize_email(email)
            canonical_name = normalize_display_name(display_name)
            password_hash = hash_password(password)
        except (EmailIdentityError, DisplayNameError, PasswordPolicyError, PasswordHashError):
            raise AuthenticationValidationError("authentication request is invalid") from None
        with unit_of_work_scope(self._transaction_factory) as transaction:
            return transaction.register_user(canonical_email, canonical_name, password_hash)

    def authenticate(self, email: object, password: object) -> LoginResult:
        try:
            canonical_email = normalize_email(email)
        except EmailIdentityError:
            canonical_email = None
        now = self._now()
        failed = False
        result: LoginResult | None = None
        with unit_of_work_scope(self._transaction_factory) as transaction:
            account = (
                None
                if canonical_email is None
                else transaction.login_account_for_update(canonical_email)
            )
            usable = (
                account is not None
                and account.user.status == "ACTIVE"
                and (account.locked_until is None or account.locked_until <= now)
            )
            password_matches = verify_password(
                password,
                account.password_hash if usable and account is not None else _DUMMY_PASSWORD_HASH,
            )
            if not usable or not password_matches:
                failed = True
                if account is not None and account.user.status == "ACTIVE":
                    if account.locked_until is None or account.locked_until <= now:
                        previous = (
                            0 if account.locked_until is not None else account.failed_login_count
                        )
                        failed_count = min(previous + 1, self._policy.maximum_failed_attempts)
                        locked_until = (
                            now + self._policy.lockout_duration
                            if failed_count >= self._policy.maximum_failed_attempts
                            else None
                        )
                        transaction.record_login_failure(
                            account.user.user_id, failed_count, locked_until
                        )
            else:
                assert account is not None
                replacement_hash = (
                    hash_password(password) if needs_rehash(account.password_hash) else None
                )
                raw_token = self._token_generator()
                digest = session_token_digest(raw_token)
                transaction.record_login_success(
                    account.user.user_id,
                    replacement_hash,
                    digest,
                    now,
                    now + self._policy.session_lifetime,
                )
                result = LoginResult(user=account.user, session_token=raw_token)
        if failed or result is None:
            raise AuthenticationFailedError("authentication failed")
        return result

    def resolve_current_session(self, token: object) -> AuthenticatedUser:
        try:
            digest = session_token_digest(token)
        except ValueError:
            raise AuthenticationRequiredError("authentication required") from None
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            user = transaction.resolve_session(digest, now)
        if user is None:
            raise AuthenticationRequiredError("authentication required")
        return user

    def resolve_current_principal(self, token: object) -> AuthenticatedPrincipal:
        """Resolve the private session binding used by transactional authorization."""
        try:
            digest = session_token_digest(token)
        except ValueError:
            raise AuthenticationRequiredError("authentication required") from None
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            principal = transaction.resolve_principal(digest, now)
        if principal is None:
            raise AuthenticationRequiredError("authentication required")
        return principal

    def logout(self, token: object) -> None:
        try:
            digest = session_token_digest(token)
        except ValueError:
            return
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            transaction.revoke_session(digest, now)

    def _now(self) -> datetime:
        value = self._clock()
        if type(value) is not datetime or value.tzinfo is None or value.utcoffset() is None:
            raise AuthenticationError("authentication clock is invalid")
        return value


__all__ = [
    "AuthenticatedPrincipal",
    "AuthenticatedUser",
    "AuthenticationError",
    "AuthenticationFailedError",
    "AuthenticationPolicy",
    "AuthenticationRequiredError",
    "AuthenticationService",
    "AuthenticationTransaction",
    "AuthenticationTransactionFactory",
    "AuthenticationValidationError",
    "LoginAccount",
    "LoginResult",
    "RegistrationConflictError",
]
