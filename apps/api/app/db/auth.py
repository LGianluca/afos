"""SQLAlchemy adapter for the authentication transaction port."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.application.authentication import AuthenticatedPrincipal, AuthenticatedUser, LoginAccount
from app.db.models.password_credential import PasswordCredential
from app.db.models.user import User, UserStatus
from app.db.models.user_session import UserSession
from app.db.session import acquire_session
from app.persistence.errors import PersistenceOperationError

_OPERATION_FAILED = "authentication persistence operation failed"
_COMMIT_FAILED = "authentication persistence commit failed"
_ROLLBACK_FAILED = "authentication persistence rollback failed"
_CLOSE_FAILED = "authentication persistence close failed"


def _is_email_collision(error: IntegrityError) -> bool:
    try:
        name = error.orig.diag.constraint_name
    except Exception:
        return False
    return type(name) is str and name == "uq_users_email_normalized"


def _principal(user: User) -> AuthenticatedUser:
    return AuthenticatedUser(
        user_id=user.user_id,
        email=user.email_normalized,
        display_name=user.display_name,
        status=user.status.value,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


class SQLAlchemyAuthenticationTransaction:
    """One non-reusable SQLAlchemy session implementing the auth port."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def commit(self) -> None:
        try:
            self._session.commit()
        except SQLAlchemyError:
            raise PersistenceOperationError(_COMMIT_FAILED) from None

    def rollback(self) -> None:
        try:
            self._session.rollback()
        except SQLAlchemyError:
            raise PersistenceOperationError(_ROLLBACK_FAILED) from None

    def close(self) -> None:
        try:
            self._session.close()
        except SQLAlchemyError:
            raise PersistenceOperationError(_CLOSE_FAILED) from None

    def register_user(self, email: str, display_name: str, password_hash: str) -> AuthenticatedUser:
        from app.application.authentication import RegistrationConflictError

        user = User(
            email_normalized=email,
            display_name=display_name,
            status=UserStatus.ACTIVE,
        )
        user.password_credential = PasswordCredential(password_hash=password_hash)
        try:
            self._session.add(user)
            self._session.flush()
            self._session.refresh(user)
        except IntegrityError as error:
            if _is_email_collision(error):
                raise RegistrationConflictError("registration conflict") from None
            raise PersistenceOperationError(_OPERATION_FAILED) from None
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None
        return _principal(user)

    def login_account_for_update(self, email: str) -> LoginAccount | None:
        statement = (
            select(User, PasswordCredential)
            .join(PasswordCredential, PasswordCredential.user_id == User.user_id)
            .where(User.email_normalized == email)
            .with_for_update(of=(User, PasswordCredential))
        )
        try:
            row = self._session.execute(statement).one_or_none()
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None
        if row is None:
            return None
        user, credential = row
        return LoginAccount(
            user=_principal(user),
            password_hash=credential.password_hash,
            failed_login_count=credential.failed_login_count,
            locked_until=credential.locked_until,
        )

    def record_login_failure(
        self, user_id: UUID, failed_login_count: int, locked_until: datetime | None
    ) -> None:
        try:
            self._session.execute(
                update(PasswordCredential)
                .where(PasswordCredential.user_id == user_id)
                .values(
                    failed_login_count=failed_login_count,
                    locked_until=locked_until,
                )
            )
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None

    def record_login_success(
        self,
        user_id: UUID,
        password_hash: str | None,
        token_digest: str,
        now: datetime,
        expires_at: datetime,
    ) -> None:
        values: dict[str, object] = {"failed_login_count": 0, "locked_until": None}
        if password_hash is not None:
            values["password_hash"] = password_hash
            values["password_changed_at"] = now
        try:
            self._session.execute(
                update(PasswordCredential)
                .where(PasswordCredential.user_id == user_id)
                .values(**values)
            )
            self._session.add(
                UserSession(
                    user_id=user_id,
                    token_digest=token_digest,
                    created_at=now,
                    expires_at=expires_at,
                    revoked_at=None,
                )
            )
            self._session.flush()
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None

    def resolve_session(self, token_digest: str, now: datetime) -> AuthenticatedUser | None:
        statement = (
            select(User)
            .join(UserSession, UserSession.user_id == User.user_id)
            .where(
                UserSession.token_digest == token_digest,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
                User.status == UserStatus.ACTIVE,
            )
        )
        try:
            user = self._session.scalar(statement)
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None
        return None if user is None else _principal(user)

    def resolve_principal(self, token_digest: str, now: datetime) -> AuthenticatedPrincipal | None:
        statement = (
            select(User, UserSession)
            .join(UserSession, UserSession.user_id == User.user_id)
            .where(
                UserSession.token_digest == token_digest,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
                User.status == UserStatus.ACTIVE,
            )
        )
        try:
            row = self._session.execute(statement).one_or_none()
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None
        if row is None:
            return None
        user, user_session = row
        return AuthenticatedPrincipal(user=_principal(user), session_id=user_session.session_id)

    def revoke_session(self, token_digest: str, now: datetime) -> None:
        try:
            probe = self._session.scalar(
                select(UserSession).where(UserSession.token_digest == token_digest)
            )
            user = None
            if probe is not None:
                user = self._session.scalar(
                    select(User).where(User.user_id == probe.user_id).with_for_update(of=User)
                )
            session = self._session.scalar(
                select(UserSession)
                .where(
                    UserSession.token_digest == token_digest,
                    UserSession.user_id == (None if probe is None else probe.user_id),
                )
                .with_for_update(of=UserSession)
            )
            if (
                user is not None
                and user.status is UserStatus.ACTIVE
                and session is not None
                and session.revoked_at is None
                and session.expires_at > now
            ):
                session.revoked_at = now
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None


def create_authentication_transaction_factory(
    session_factory: Callable[[], Session],
) -> Callable[[], SQLAlchemyAuthenticationTransaction]:
    """Acquire a fresh PR51-governed session for every auth transaction."""

    def factory() -> SQLAlchemyAuthenticationTransaction:
        return SQLAlchemyAuthenticationTransaction(acquire_session(session_factory))

    return factory


__all__ = [
    "SQLAlchemyAuthenticationTransaction",
    "create_authentication_transaction_factory",
]
