from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from argon2 import PasswordHasher
from argon2.low_level import Type

from app.application.authentication import (
    AuthenticatedPrincipal,
    AuthenticatedUser,
    AuthenticationError,
    AuthenticationFailedError,
    AuthenticationRequiredError,
    AuthenticationService,
    LoginAccount,
)
from app.core.security import hash_password, session_token_digest

NOW = datetime(2026, 8, 21, 10, 0, tzinfo=UTC)
USER_ID = UUID("11111111-1111-4111-8111-111111111111")
SESSION_ID = UUID("55555555-5555-4555-8555-555555555555")


def _user(status: str = "ACTIVE") -> AuthenticatedUser:
    return AuthenticatedUser(
        user_id=USER_ID,
        email="user@example.com",
        display_name="Example User",
        status=status,
        created_at=NOW,
        updated_at=NOW,
    )


class FakeTransaction:
    def __init__(
        self,
        account: LoginAccount | None = None,
        *,
        commit_error: BaseException | None = None,
    ) -> None:
        self.account = account
        self.calls: list[str] = []
        self.failure: tuple[int, datetime | None] | None = None
        self.success_digest: str | None = None
        self.replacement_hash: str | None = None
        self.session_user: AuthenticatedUser | None = None
        self.session_principal: AuthenticatedPrincipal | None = None
        self.commit_error = commit_error
        self.revoked_digests: list[str] = []

    def commit(self) -> None:
        self.calls.append("commit")
        if self.commit_error is not None:
            raise self.commit_error

    def rollback(self) -> None:
        self.calls.append("rollback")

    def close(self) -> None:
        self.calls.append("close")

    def register_user(self, email: str, display_name: str, password_hash: str):
        self.calls.append("register")
        assert email == "user@example.com"
        assert display_name == "Èxample User"
        assert "sufficiently long password" not in password_hash
        return _user()

    def login_account_for_update(self, email: str):
        self.calls.append("select-for-update")
        assert email == "user@example.com"
        return self.account

    def record_login_failure(self, user_id, failed_login_count, locked_until):
        self.calls.append("failure")
        assert user_id == USER_ID
        self.failure = (failed_login_count, locked_until)

    def record_login_success(self, user_id, password_hash, token_digest, now, expires_at) -> None:
        self.calls.append("success")
        assert user_id == USER_ID
        assert now == NOW
        assert expires_at == NOW + timedelta(days=30)
        self.success_digest = token_digest
        self.replacement_hash = password_hash

    def resolve_session(self, token_digest: str, now: datetime):
        self.calls.append("resolve")
        assert now == NOW
        return self.session_user

    def resolve_principal(self, token_digest: str, now: datetime):
        self.calls.append("resolve-principal")
        assert now == NOW
        return self.session_principal

    def revoke_session(self, token_digest: str, now: datetime) -> None:
        self.calls.append("revoke")
        self.revoked_digests.append(token_digest)


def _service(transaction: FakeTransaction, *, token: str = "A" * 43):
    return AuthenticationService(
        lambda: transaction,
        clock=lambda: NOW,
        token_generator=lambda: token,
    )


def test_register_normalizes_inputs_and_commits_once() -> None:
    transaction = FakeTransaction()
    user = _service(transaction).register(
        " User@Example.COM ", "  E\u0300xample User  ", "sufficiently long password"
    )
    assert user == _user()
    assert transaction.calls == ["register", "commit", "close"]


def test_fifth_password_failure_is_committed_before_generic_error() -> None:
    account = LoginAccount(
        user=_user(),
        password_hash=hash_password("correct sufficiently long password"),
        failed_login_count=4,
        locked_until=None,
    )
    transaction = FakeTransaction(account)
    with pytest.raises(AuthenticationFailedError, match="^authentication failed$"):
        _service(transaction).authenticate("user@example.com", "wrong but sufficiently long")
    assert transaction.failure == (5, NOW + timedelta(minutes=15))
    assert transaction.calls == ["select-for-update", "failure", "commit", "close"]


@pytest.mark.parametrize("account", [None, LoginAccount(_user("DISABLED"), "ignored", 0, None)])
def test_unknown_and_disabled_accounts_have_one_dummy_verification_and_generic_error(
    account: LoginAccount | None,
) -> None:
    transaction = FakeTransaction(account)
    with pytest.raises(AuthenticationFailedError, match="^authentication failed$"):
        _service(transaction).authenticate("user@example.com", "wrong but sufficiently long")
    assert transaction.calls[-2:] == ["commit", "close"]
    assert transaction.failure is None


def test_success_resets_state_creates_fresh_digest_and_returns_raw_token_only() -> None:
    password = "correct sufficiently long password"
    account = LoginAccount(_user(), hash_password(password), 3, None)
    first_transaction = FakeTransaction(account)
    second_transaction = FakeTransaction(account)
    first = _service(first_transaction, token="A" * 43).authenticate("user@example.com", password)
    second = _service(second_transaction, token="B" * 43).authenticate("user@example.com", password)
    assert first.session_token != second.session_token
    assert first_transaction.success_digest == session_token_digest(first.session_token)
    assert first.session_token not in repr(first)
    assert first_transaction.calls == ["select-for-update", "success", "commit", "close"]


def test_session_resolution_and_idempotent_invalid_logout() -> None:
    transaction = FakeTransaction()
    transaction.session_user = _user()
    service = _service(transaction)
    assert service.resolve_current_session("A" * 43) == _user()
    service.logout(None)
    assert transaction.calls == ["resolve", "commit", "close"]

    missing = FakeTransaction()
    with pytest.raises(AuthenticationRequiredError, match="^authentication required$"):
        _service(missing).resolve_current_session("A" * 43)
    assert missing.calls == ["resolve", "commit", "close"]


def test_private_principal_binds_session_without_exposing_token_or_digest() -> None:
    transaction = FakeTransaction()
    transaction.session_principal = AuthenticatedPrincipal(_user(), SESSION_ID)
    principal = _service(transaction).resolve_current_principal("A" * 43)
    assert principal.user == _user()
    assert principal.session_id == SESSION_ID
    assert "A" * 43 not in repr(principal)
    assert session_token_digest("A" * 43) not in repr(principal)
    assert transaction.calls == ["resolve-principal", "commit", "close"]


def test_legacy_hash_is_rehashed_in_the_session_creation_transaction() -> None:
    password = "correct sufficiently long password"
    legacy = PasswordHasher(
        time_cost=2,
        memory_cost=32_768,
        parallelism=2,
        hash_len=32,
        salt_len=16,
        type=Type.ID,
    ).hash(password)
    transaction = FakeTransaction(LoginAccount(_user(), legacy, 0, None))
    _service(transaction).authenticate("user@example.com", password)
    assert transaction.replacement_hash is not None
    assert transaction.replacement_hash != legacy
    assert transaction.calls == ["select-for-update", "success", "commit", "close"]


def test_lockout_lifecycle_is_deterministic_and_resets_after_expiry() -> None:
    password = "correct sufficiently long password"
    password_hash = hash_password(password)
    for prior in range(5):
        transaction = FakeTransaction(LoginAccount(_user(), password_hash, prior, None))
        with pytest.raises(AuthenticationFailedError):
            _service(transaction).authenticate("user@example.com", "wrong but sufficiently long")
        expected_count = prior + 1
        expected_lock = NOW + timedelta(minutes=15) if expected_count == 5 else None
        assert transaction.failure == (expected_count, expected_lock)
        assert "success" not in transaction.calls

    locked = FakeTransaction(LoginAccount(_user(), password_hash, 5, NOW + timedelta(minutes=1)))
    with pytest.raises(AuthenticationFailedError):
        _service(locked).authenticate("user@example.com", password)
    assert locked.failure is None
    assert "success" not in locked.calls

    expired_failure = FakeTransaction(
        LoginAccount(_user(), password_hash, 5, NOW - timedelta(seconds=1))
    )
    with pytest.raises(AuthenticationFailedError):
        _service(expired_failure).authenticate("user@example.com", "wrong but sufficiently long")
    assert expired_failure.failure == (1, None)

    expired_success = FakeTransaction(
        LoginAccount(_user(), password_hash, 5, NOW - timedelta(seconds=1))
    )
    result = _service(expired_success).authenticate("user@example.com", password)
    assert result.user == _user()
    assert expired_success.calls == ["select-for-update", "success", "commit", "close"]


def test_commit_failure_is_primary_and_never_returns_authentication_success() -> None:
    marker = AuthenticationError("commit failed")
    password = "correct sufficiently long password"
    transaction = FakeTransaction(
        LoginAccount(_user(), hash_password(password), 0, None),
        commit_error=marker,
    )
    with pytest.raises(AuthenticationError) as captured:
        _service(transaction).authenticate("user@example.com", password)
    assert captured.value is marker
    assert transaction.calls == ["select-for-update", "success", "commit", "rollback", "close"]

    fifth = FakeTransaction(
        LoginAccount(_user(), hash_password(password), 4, None),
        commit_error=marker,
    )
    with pytest.raises(AuthenticationError) as captured_failure:
        _service(fifth).authenticate("user@example.com", "wrong but sufficiently long")
    assert captured_failure.value is marker
    assert fifth.calls == ["select-for-update", "failure", "commit", "rollback", "close"]

    registration = FakeTransaction(commit_error=marker)
    with pytest.raises(AuthenticationError) as captured_registration:
        _service(registration).register(
            "user@example.com", "E\u0300xample User", "sufficiently long password"
        )
    assert captured_registration.value is marker
    assert registration.calls == ["register", "commit", "rollback", "close"]


@pytest.mark.parametrize(
    "token",
    [None, object(), "", "malformed token!", "x" * 513],
)
def test_rejected_session_tokens_never_acquire_a_transaction(token: object) -> None:
    calls = 0

    def transaction_factory() -> FakeTransaction:
        nonlocal calls
        calls += 1
        return FakeTransaction()

    service = AuthenticationService(transaction_factory, clock=lambda: NOW)
    with pytest.raises(AuthenticationRequiredError, match="^authentication required$"):
        service.resolve_current_session(token)
    service.logout(token)
    assert calls == 0


def test_hostile_string_subclass_is_rejected_without_invoking_overrides() -> None:
    class HostileToken(str):
        def encode(self, *args: object, **kwargs: object) -> bytes:
            raise AssertionError("hostile token method invoked")

        def __len__(self) -> int:
            raise AssertionError("hostile token method invoked")

    token = HostileToken("sensitive-session-token")
    service = AuthenticationService(
        lambda: (_ for _ in ()).throw(AssertionError("transaction acquired")),
        clock=lambda: NOW,
    )
    with pytest.raises(AuthenticationRequiredError) as captured:
        service.resolve_current_session(token)
    assert "sensitive-session-token" not in repr(captured.value)
    service.logout(token)


def test_bounded_long_token_is_digested_without_leaking_raw_value() -> None:
    transaction = FakeTransaction()
    token = "A" * 512
    service = _service(transaction)
    with pytest.raises(AuthenticationRequiredError) as captured:
        service.resolve_current_session(token)
    assert transaction.calls == ["resolve", "commit", "close"]
    assert token not in repr(captured.value)
