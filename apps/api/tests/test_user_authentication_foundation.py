from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from argon2 import PasswordHasher, extract_parameters
from argon2.low_level import Type
from sqlalchemy import CheckConstraint, UniqueConstraint, delete, inspect, select
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.core.identity import (
    EMAIL_MAX_CHARACTERS,
    EmailIdentityError,
    normalize_email,
)
from app.core.security import (
    ARGON2_HASH_LENGTH,
    ARGON2_MEMORY_COST_KIB,
    ARGON2_PARALLELISM,
    ARGON2_SALT_LENGTH,
    ARGON2_TIME_COST,
    PASSWORD_HASH_MAX_CHARACTERS,
    PASSWORD_MAX_CHARACTERS,
    PasswordHashError,
    PasswordPolicyError,
    PasswordVerificationError,
    hash_password,
    needs_rehash,
    rehash_password,
    validate_password_hash,
    verify_password,
)
from app.db.base import Base
from app.db.models.password_credential import PasswordCredential
from app.db.models.user import User, UserStatus
from app.db.session import create_engine_from_url, create_session_factory

API_ROOT = Path(__file__).parents[1]
ALEMBIC_CONFIG = API_ROOT / "alembic.ini"


class HostileString(str):
    def __len__(self) -> int:
        raise AssertionError("hostile string must not be inspected")

    def encode(self, *args: object, **kwargs: object) -> bytes:
        raise AssertionError("hostile string must not be encoded")

    def strip(self, *args: object, **kwargs: object) -> str:
        raise AssertionError("hostile string must not be stripped")


def test_email_policy_normalizes_case_whitespace_and_idna_without_dns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []
    from app.core import identity

    real_validate_email = identity.validate_email

    def capture_validation(value: str, **kwargs: object) -> object:
        calls.append(kwargs)
        return real_validate_email(value, **kwargs)

    monkeypatch.setattr(identity, "validate_email", capture_validation)

    assert normalize_email("  User@Example.COM\t") == "user@example.com"
    unicode_domain = normalize_email("User@BÜCHER.example")
    decomposed_domain = normalize_email("user@BU\u0308CHER.example")
    assert unicode_domain == "user@xn--bcher-kva.example"
    assert decomposed_domain == unicode_domain
    assert normalize_email("USER@xn--bcher-kva.example") == unicode_domain
    assert calls
    assert all(call == {"allow_smtputf8": False, "check_deliverability": False} for call in calls)


@pytest.mark.parametrize(
    "value",
    [
        None,
        123,
        "",
        "not-an-email",
        "tést@example.com",
        "a" * (EMAIL_MAX_CHARACTERS + 1),
        f"{'é' * 260}@example.com",
    ],
)
def test_email_policy_rejects_invalid_exact_type_character_and_byte_inputs(
    value: object,
) -> None:
    with pytest.raises(EmailIdentityError) as captured:
        normalize_email(value)
    assert str(captured.value) == "email is invalid"
    assert "example.com" not in repr(captured.value)


def test_email_policy_rejects_hostile_string_subclasses_before_inspection() -> None:
    with pytest.raises(EmailIdentityError, match="^email is invalid$"):
        normalize_email(HostileString("user@example.com"))


def test_email_dependency_failures_are_sanitized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marker = "sensitive-email-dependency-marker"
    monkeypatch.setattr(
        "app.core.identity.validate_email",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError(marker)),
    )
    with pytest.raises(EmailIdentityError) as captured:
        normalize_email("user@example.com")
    assert str(captured.value) == "email is invalid"
    assert marker not in repr(captured.value)


def test_user_model_applies_email_policy_and_has_minimal_fields() -> None:
    user = User(
        email_normalized=" User@Example.COM ",
        display_name="Example User",
        status=UserStatus.ACTIVE,
    )
    assert user.email_normalized == "user@example.com"
    assert set(User.__table__.columns.keys()) == {
        "user_id",
        "email_normalized",
        "display_name",
        "status",
        "created_at",
        "updated_at",
    }
    assert User.__table__.c.created_at.type.timezone is True
    assert User.__table__.c.updated_at.type.timezone is True
    assert "user@example.com" not in repr(user)


@pytest.mark.parametrize(
    "script",
    [
        "from app.db.models.user import User, UserStatus; "
        "User(email_normalized='user@example.com', display_name='User', "
        "status=UserStatus.ACTIVE)",
        "from app.db.models.password_credential import PasswordCredential; "
        "from app.core.security import hash_password; "
        "PasswordCredential(password_hash=hash_password('a sufficiently long password'))",
    ],
)
def test_models_are_independently_importable_and_constructible(script: str) -> None:
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=API_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_metadata_has_only_named_minimal_constraints_without_redundant_indexes() -> None:
    assert set(Base.metadata.tables) >= {
        "users",
        "password_credentials",
        "user_sessions",
    }
    users = Base.metadata.tables["users"]
    credentials = Base.metadata.tables["password_credentials"]
    assert users.indexes == set()
    assert credentials.indexes == set()
    assert {str(constraint.name) for constraint in users.constraints} == {
        "pk_users",
        "uq_users_email_normalized",
        "ck_users_email_normalized_lowercase",
        "ck_users_email_normalized_ascii",
        "ck_users_email_normalized_trimmed",
        "ck_users_email_normalized_without_whitespace",
        "ck_users_display_name_trimmed",
        "ck_users_display_name_not_empty",
        "ck_users_display_name_utf8_bounded",
        "ck_users_display_name_without_control",
    }
    assert {str(constraint.name) for constraint in credentials.constraints} == {
        "pk_password_credentials",
        "fk_password_credentials_user_id_users",
        "ck_password_credentials_password_hash_argon2id",
        "ck_password_credentials_password_hash_ascii",
        "ck_password_credentials_failed_login_count_bounded",
    }
    assert sum(isinstance(item, UniqueConstraint) for item in users.constraints) == 1
    assert sum(isinstance(item, CheckConstraint) for item in credentials.constraints) == 3
    assert inspect(User).relationships.password_credential.uselist is False


def test_argon2id_parameters_salt_hashing_and_verification_are_explicit() -> None:
    password = "correct horse battery staple"
    first = hash_password(password)
    second = hash_password(password)
    parameters = extract_parameters(first)

    assert first != second
    assert password not in first
    assert parameters.type is Type.ID
    assert parameters.time_cost == ARGON2_TIME_COST
    assert parameters.memory_cost == ARGON2_MEMORY_COST_KIB
    assert parameters.parallelism == ARGON2_PARALLELISM
    assert parameters.hash_len == ARGON2_HASH_LENGTH
    assert parameters.salt_len == ARGON2_SALT_LENGTH
    assert verify_password(password, first)
    assert not verify_password("wrong password value", first)
    assert not needs_rehash(first)
    assert rehash_password(password, first) == first


def test_password_unicode_is_supported_but_never_normalized() -> None:
    composed = "pässword-café-安全"
    decomposed = "pa\u0308ssword-cafe\u0301-安全"
    encoded = hash_password(composed)
    assert verify_password(composed, encoded)
    assert not verify_password(decomposed, encoded)


@pytest.mark.parametrize(
    "value",
    [
        None,
        123,
        "",
        "short",
        "x" * (PASSWORD_MAX_CHARACTERS + 1),
        "😀" * 129,
    ],
)
def test_hash_password_rejects_invalid_exact_type_character_and_byte_inputs(
    value: object,
) -> None:
    with pytest.raises(PasswordPolicyError) as captured:
        hash_password(value)
    assert str(captured.value) == "password is invalid"
    assert "sufficiently" not in repr(captured.value)


def test_password_hashing_rejects_hostile_string_subclasses_before_inspection() -> None:
    with pytest.raises(PasswordPolicyError, match="^password is invalid$"):
        hash_password(HostileString("a sufficiently long password"))


@pytest.mark.parametrize(
    "encoded",
    [
        None,
        123,
        "",
        "not-an-argon2-hash",
        "x" * (PASSWORD_HASH_MAX_CHARACTERS + 1),
        "$argon2id$v=19$m=999999999,t=3,p=4$c2FsdHNhbHQ$YWJjZGVmZ2hpamtsbW5vcA",
    ],
)
def test_hash_validation_and_verification_fail_closed_without_sensitive_errors(
    encoded: object,
) -> None:
    assert not verify_password("a sufficiently long password", encoded)
    with pytest.raises(PasswordHashError) as captured:
        validate_password_hash(encoded)
    assert str(captured.value) == "password hash is invalid"
    assert "999999999" not in repr(captured.value)


def test_hash_validation_rejects_hostile_string_subclasses_before_inspection() -> None:
    hostile = HostileString("$argon2id$invalid")
    assert not verify_password("a sufficiently long password", hostile)
    with pytest.raises(PasswordHashError, match="^password hash is invalid$"):
        validate_password_hash(hostile)


def test_argon2_dependency_failures_and_outputs_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marker = "sensitive-argon2-dependency-marker"
    monkeypatch.setattr(
        "app.core.security.extract_parameters",
        lambda value: (_ for _ in ()).throw(RuntimeError(marker)),
    )
    with pytest.raises(PasswordHashError) as captured:
        validate_password_hash("$argon2id$malformed")
    assert str(captured.value) == "password hash is invalid"
    assert marker not in repr(captured.value)


def test_hashing_rejects_hostile_library_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marker = "sensitive-hostile-hash-output"
    monkeypatch.setattr(PasswordHasher, "hash", lambda self, value: marker)
    with pytest.raises(PasswordHashError) as captured:
        hash_password("a sufficiently long password")
    assert str(captured.value) == "password hash is invalid"
    assert marker not in repr(captured.value)


def test_extreme_parameters_are_rejected_before_argon2_verification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    encoded = hash_password("a sufficiently long password")
    extreme = encoded.replace("m=65536", "m=999999999")

    def forbidden_verify(*args: object, **kwargs: object) -> bool:
        raise AssertionError("Argon2 verification must not run for extreme parameters")

    monkeypatch.setattr(PasswordHasher, "verify", forbidden_verify)
    assert not verify_password("a sufficiently long password", extreme)
    with pytest.raises(PasswordHashError, match="^password hash is invalid$"):
        needs_rehash(extreme)


def test_hostile_verify_and_needs_rehash_exceptions_are_sanitized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    password = "a sufficiently long password"
    encoded = hash_password(password)
    marker = "sensitive-argon2-runtime-marker"

    def hostile_operation(*args: object, **kwargs: object) -> bool:
        raise RuntimeError(marker)

    monkeypatch.setattr(PasswordHasher, "verify", hostile_operation)
    assert not verify_password(password, encoded)
    monkeypatch.setattr(PasswordHasher, "check_needs_rehash", hostile_operation)
    with pytest.raises(PasswordHashError) as captured:
        needs_rehash(encoded)
    assert str(captured.value) == "password hash is invalid"
    assert marker not in repr(captured.value)


def test_needs_rehash_and_rehash_upgrade_a_bounded_legacy_hash() -> None:
    password = "a sufficiently long password"
    legacy_hasher = PasswordHasher(
        time_cost=2,
        memory_cost=32_768,
        parallelism=2,
        hash_len=32,
        salt_len=16,
        type=Type.ID,
    )
    legacy = legacy_hasher.hash(password)
    assert verify_password(password, legacy)
    assert needs_rehash(legacy)

    upgraded = rehash_password(password, legacy)
    assert upgraded != legacy
    assert verify_password(password, upgraded)
    assert not needs_rehash(upgraded)

    with pytest.raises(PasswordVerificationError) as captured:
        rehash_password("a different long password", legacy)
    assert str(captured.value) == "password verification failed"
    assert password not in repr(captured.value)
    assert legacy not in repr(captured.value)


def test_password_credential_rejects_plaintext_and_does_not_repr_hash() -> None:
    encoded = hash_password("a sufficiently long password")
    credential = PasswordCredential(user_id=uuid4(), password_hash=encoded)
    assert credential.password_hash == encoded
    assert encoded not in repr(credential)
    assert "sufficiently long password" not in repr(credential)
    with pytest.raises(PasswordHashError, match="^password hash is invalid$"):
        PasswordCredential(user_id=uuid4(), password_hash="plaintext password")


def _configured_test_database_url() -> str:
    value = os.environ.get("AFOS_TEST_DATABASE_URL")
    if value is None:
        pytest.skip("AFOS_TEST_DATABASE_URL is not configured for this test runtime")
    assert type(value) is str and value.strip() != ""
    return value


def test_real_postgresql_identity_uniqueness_one_to_one_and_cascade(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = _configured_test_database_url()
    monkeypatch.setenv("AFOS_DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    command.downgrade(config, "base")
    command.upgrade(config, "head")

    engine = create_engine_from_url(database_url)
    session_factory = create_session_factory(engine)
    password_hash = hash_password("a sufficiently long password")
    try:
        with session_factory.begin() as session:
            user = User(
                email_normalized="User@Example.COM",
                display_name="Example User",
                status=UserStatus.ACTIVE,
            )
            user.password_credential = PasswordCredential(password_hash=password_hash)
            session.add(user)
        user_id = user.user_id

        with session_factory.begin() as session:
            persisted = session.get(User, user_id)
            assert persisted is not None
            assert persisted.password_credential is not None
            assert persisted.password_credential.user_id == user_id

        with pytest.raises(IntegrityError):
            with session_factory.begin() as session:
                session.add(
                    User(
                        email_normalized="user@example.com",
                        display_name="Duplicate User",
                        status=UserStatus.ACTIVE,
                    )
                )

        with pytest.raises(IntegrityError):
            with session_factory.begin() as session:
                session.execute(
                    User.__table__.insert().values(
                        user_id=uuid4(),
                        email_normalized="UPPER@example.com",
                        status=UserStatus.ACTIVE,
                    )
                )

        with pytest.raises(IntegrityError):
            with session_factory.begin() as session:
                session.add(PasswordCredential(user_id=user_id, password_hash=password_hash))

        with session_factory.begin() as session:
            plaintext_user = User(
                email_normalized="plaintext-check@example.com",
                display_name="Plaintext Check",
                status=UserStatus.ACTIVE,
            )
            session.add(plaintext_user)
        with pytest.raises(IntegrityError):
            with session_factory.begin() as session:
                session.execute(
                    PasswordCredential.__table__.insert().values(
                        user_id=plaintext_user.user_id,
                        password_hash="plaintext password",
                    )
                )

        with session_factory.begin() as session:
            session.execute(delete(User).where(User.user_id == user_id))
        with session_factory() as session:
            assert (
                session.scalar(
                    select(PasswordCredential).where(PasswordCredential.user_id == user_id)
                )
                is None
            )
    finally:
        engine.dispose()
