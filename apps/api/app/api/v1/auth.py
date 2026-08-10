"""Minimal, cookie-session authentication routes for AFOS v0."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.security import hash_password, new_opaque_token, token_digest, verify_password
from app.core.runtime import get_db
from app.models.password_credential import PasswordCredential
from app.models.password_reset_token import PasswordResetToken
from app.models.user import User, UserStatus
from app.models.user_session import UserSession
from app.schemas.auth import (
    LoginRequest,
    LoginResponse,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    RegistrationRequest,
    UserRead,
)

router = APIRouter(prefix="/v1/auth", tags=["auth"])

SESSION_COOKIE_NAME = "afos_session"
SESSION_LIFETIME = timedelta(days=30)
PASSWORD_RESET_LIFETIME = timedelta(hours=1)
MAX_FAILED_LOGIN_ATTEMPTS = 5
LOGIN_LOCKOUT = timedelta(minutes=15)


def _now() -> datetime:
    return datetime.now(UTC)


def _normalized_email(email: str) -> str:
    return email.strip().casefold()


def _cookie_secure() -> bool:
    configured = os.environ.get("AFOS_COOKIE_SECURE")
    if configured is None:
        return os.environ.get("AFOS_ENV") != "development"
    return configured.strip().lower() in {"1", "true", "yes"}


def _user_read(user: User) -> UserRead:
    return UserRead(
        user_id=user.user_id,
        email=user.email_normalized,
        display_name=user.display_name,
        status=user.status.value,
        email_verified_at=user.email_verified_at,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


def _current_session(request: Request, db: Session) -> UserSession:
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    session = db.scalar(
        select(UserSession)
        .where(UserSession.token_digest == token_digest(raw_token))
        .options(joinedload(UserSession.user))
    )
    if (
        session is None
        or session.revoked_at is not None
        or session.expires_at <= _now()
        or session.user.status is not UserStatus.ACTIVE
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    session.last_seen_at = _now()
    return session


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(payload: RegistrationRequest, db: Session = Depends(get_db)) -> UserRead:  # noqa: B008
    email_normalized = _normalized_email(str(payload.email))
    if db.scalar(select(User.user_id).where(User.email_normalized == email_normalized)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Unable to register")
    user = User(email_normalized=email_normalized, display_name=payload.display_name)
    db.add(user)
    try:
        db.flush()
        db.add(PasswordCredential(user_id=user.user_id, password_hash=hash_password(payload.password)))
        db.flush()
    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Unable to register"
        ) from None
    db.refresh(user)
    return _user_read(user)


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    response: Response,
    request: Request,
    db: Session = Depends(get_db),  # noqa: B008
) -> LoginResponse:
    email_normalized = _normalized_email(str(payload.email))
    credential = db.scalar(
        select(PasswordCredential)
        .join(PasswordCredential.user)
        .where(User.email_normalized == email_normalized)
        .options(joinedload(PasswordCredential.user))
    )
    now = _now()
    credentials_are_valid = (
        credential is not None
        and credential.user.status is UserStatus.ACTIVE
        and (credential.locked_until is None or credential.locked_until <= now)
        and verify_password(payload.password, credential.password_hash)
    )
    if not credentials_are_valid:
        if credential is not None and credential.user.status is UserStatus.ACTIVE:
            credential.failed_login_count += 1
            if credential.failed_login_count >= MAX_FAILED_LOGIN_ATTEMPTS:
                credential.locked_until = now + LOGIN_LOCKOUT
                credential.failed_login_count = 0
            db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    credential.failed_login_count = 0
    raw_token = new_opaque_token()
    db.add(
        UserSession(
            user_id=credential.user_id,
            token_digest=token_digest(raw_token),
            expires_at=now + SESSION_LIFETIME,
            last_seen_at=now,
        )
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        secure=_cookie_secure(),
        samesite="lax",
        max_age=int(SESSION_LIFETIME.total_seconds()),
        path="/",
    )
    return LoginResponse(user=_user_read(credential.user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, db: Session = Depends(get_db)) -> Response:  # noqa: B008
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if raw_token:
        session = db.scalar(
            select(UserSession).where(UserSession.token_digest == token_digest(raw_token))
        )
        if session is not None and session.revoked_at is None:
            session.revoked_at = _now()
    logout_response = Response(status_code=status.HTTP_204_NO_CONTENT)
    logout_response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=_cookie_secure(),
        samesite="lax",
    )
    return logout_response


@router.get("/me", response_model=UserRead)
def read_me(request: Request, db: Session = Depends(get_db)) -> UserRead:  # noqa: B008
    return _user_read(_current_session(request, db).user)


@router.post("/password-reset/request", status_code=status.HTTP_202_ACCEPTED)
def request_password_reset(
    payload: PasswordResetRequest, db: Session = Depends(get_db)  # noqa: B008
) -> Response:
    user = db.scalar(
        select(User).where(User.email_normalized == _normalized_email(str(payload.email)))
    )
    if user is not None and user.status is UserStatus.ACTIVE:
        raw_token = new_opaque_token()
        db.add(
            PasswordResetToken(
                user_id=user.user_id,
                token_digest=token_digest(raw_token),
                expires_at=_now() + PASSWORD_RESET_LIFETIME,
            )
        )
        # Delivery is intentionally not implemented until AFOS has an approved mail channel.
    return Response(status_code=status.HTTP_202_ACCEPTED)


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
def confirm_password_reset(
    payload: PasswordResetConfirmRequest, db: Session = Depends(get_db)  # noqa: B008
) -> Response:
    now = _now()
    reset_token = db.scalar(
        select(PasswordResetToken).where(
            PasswordResetToken.token_digest == token_digest(payload.token),
            PasswordResetToken.consumed_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
    )
    if reset_token is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid reset request")
    credential = db.get(PasswordCredential, reset_token.user_id)
    if credential is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid reset request")
    credential.password_hash = hash_password(payload.new_password)
    credential.password_changed_at = now
    credential.failed_login_count = 0
    credential.locked_until = None
    reset_token.consumed_at = now
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == reset_token.user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
