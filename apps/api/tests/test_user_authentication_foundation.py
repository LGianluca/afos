from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import create_engine_from_url, create_session_factory
from app.core.security import hash_password, token_digest, verify_password
from app.main import create_app
from app.models.password_reset_token import PasswordResetToken
from app.models.user import User, UserStatus
from app.models.user_session import UserSession

API_ROOT = Path(__file__).parents[1]
ALEMBIC_CONFIG = API_ROOT / "alembic.ini"


def test_argon2id_password_hashes_are_salted_and_never_return_the_password() -> None:
    first = hash_password("a password that meets the minimum")
    second = hash_password("a password that meets the minimum")

    assert first != second
    assert "a password that meets the minimum" not in first
    assert verify_password("a password that meets the minimum", first)
    assert not verify_password("wrong password", first)


def test_token_digest_does_not_retain_the_raw_token() -> None:
    raw_token = "raw-token-that-must-never-be-persisted"
    digest = token_digest(raw_token)

    assert digest != raw_token
    assert len(digest) == 64


def test_real_postgresql_authentication_flow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = os.environ.get("AFOS_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("AFOS_TEST_DATABASE_URL is not configured for this test runtime")
    monkeypatch.setenv("AFOS_DATABASE_URL", database_url)
    monkeypatch.setenv("AFOS_ENV", "development")
    config = Config(str(ALEMBIC_CONFIG))
    command.downgrade(config, "base")
    command.upgrade(config, "head")

    application = create_app()
    client = TestClient(application)
    registration = client.post(
        "/v1/auth/register",
        json={
            "email": "TeSt.User@Example.COM",
            "display_name": "  Test User  ",
            "password": "a password that meets the minimum",
        },
    )
    assert registration.status_code == 201
    assert registration.json()["email"] == "test.user@example.com"
    assert registration.json()["display_name"] == "Test User"
    assert "password" not in registration.text

    duplicate = client.post(
        "/v1/auth/register",
        json={
            "email": "test.user@example.com",
            "display_name": "Another User",
            "password": "a password that meets the minimum",
        },
    )
    assert duplicate.status_code == 409
    assert "example.com" not in duplicate.text

    invalid_login = client.post(
        "/v1/auth/login",
        json={"email": "test.user@example.com", "password": "wrong password"},
    )
    assert invalid_login.status_code == 401
    assert invalid_login.json() == {"detail": "Invalid credentials"}

    login = client.post(
        "/v1/auth/login",
        json={"email": "test.user@example.com", "password": "a password that meets the minimum"},
    )
    assert login.status_code == 200
    raw_session_token = client.cookies.get("afos_session")
    assert raw_session_token is not None
    assert client.get("/v1/auth/me").status_code == 200

    engine = create_engine_from_url(database_url)
    session_factory = create_session_factory(engine)
    with session_factory() as database_session:
        persisted_session = database_session.scalar(select(UserSession))
        assert persisted_session is not None
        assert persisted_session.token_digest == token_digest(raw_session_token)
        assert persisted_session.token_digest != raw_session_token

        user = database_session.scalar(select(User))
        assert user is not None
        user.status = UserStatus.DISABLED
        database_session.commit()
    assert client.get("/v1/auth/me").status_code == 401

    with session_factory() as database_session:
        user = database_session.scalar(select(User))
        assert user is not None
        user.status = UserStatus.ACTIVE
        reset_raw_token = "reset-token-that-is-long-enough-to-pass-schema-validation"
        database_session.add(
            PasswordResetToken(
                user_id=user.user_id,
                token_digest=token_digest(reset_raw_token),
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        database_session.commit()

    reset_request = client.post(
        "/v1/auth/password-reset/request", json={"email": "test.user@example.com"}
    )
    assert reset_request.status_code == 202
    assert reset_raw_token not in reset_request.text

    reset_confirmation = client.post(
        "/v1/auth/password-reset/confirm",
        json={"token": reset_raw_token, "new_password": "a different valid password"},
    )
    assert reset_confirmation.status_code == 204
    assert client.get("/v1/auth/me").status_code == 401
    assert (
        client.post(
            "/v1/auth/password-reset/confirm",
            json={"token": reset_raw_token, "new_password": "a different valid password"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/v1/auth/login",
            json={"email": "test.user@example.com", "password": "a different valid password"},
        ).status_code
        == 200
    )
    engine.dispose()
