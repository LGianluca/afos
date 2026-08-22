from __future__ import annotations

import ast
import os
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from alembic.config import Config
from sqlalchemy import delete, event, func, inspect, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from alembic import command
from app.core.security import hash_password, session_token_digest
from app.db.auth import (
    SQLAlchemyAuthenticationTransaction,
    create_authentication_transaction_factory,
)
from app.db.base import Base
from app.db.models.password_credential import PasswordCredential
from app.db.models.user import User, UserStatus
from app.db.models.user_session import UserSession
from app.db.session import create_engine_from_url, create_session_factory
from app.persistence.errors import PersistenceOperationError, PersistenceUnavailableError
from app.services.authentication import (
    AuthenticationFailedError,
    AuthenticationRequiredError,
    AuthenticationService,
    RegistrationConflictError,
)

NOW = datetime(2026, 8, 21, 10, 0, tzinfo=UTC)
USER_ID = UUID("11111111-1111-4111-8111-111111111111")
SESSION_ID = UUID("55555555-5555-4555-8555-555555555555")
API_ROOT = Path(__file__).parents[1]
ALEMBIC_CONFIG = API_ROOT / "alembic.ini"


def test_auth_metadata_is_minimal_named_and_validated() -> None:
    assert set(Base.metadata.tables) >= {"users", "password_credentials", "user_sessions"}
    sessions = Base.metadata.tables["user_sessions"]
    assert sessions.indexes == set()
    assert {str(constraint.name) for constraint in sessions.constraints} == {
        "pk_user_sessions",
        "fk_user_sessions_user_id_users",
        "uq_user_sessions_token_digest",
        "ck_user_sessions_token_digest_lowercase_hex",
        "ck_user_sessions_expires_after_creation",
    }
    credential = PasswordCredential(
        user_id=USER_ID,
        password_hash=hash_password("sufficiently long password"),
        failed_login_count=5,
        locked_until=NOW + timedelta(minutes=15),
    )
    assert credential.failed_login_count == 5
    with pytest.raises(ValueError, match="failed login count is invalid"):
        credential.failed_login_count = 6

    digest = session_token_digest("A" * 43)
    session = UserSession(
        user_id=USER_ID,
        token_digest=digest,
        created_at=NOW,
        expires_at=NOW + timedelta(days=30),
    )
    assert session.token_digest == digest
    assert digest not in repr(session)
    with pytest.raises(ValueError, match="session token digest is invalid"):
        UserSession(token_digest="A" * 64)


def test_adapter_login_query_uses_row_lock_and_maps_query_failure_without_retry() -> None:
    session = MagicMock(spec=Session)
    session.execute.side_effect = SQLAlchemyError("sensitive query detail")
    transaction = SQLAlchemyAuthenticationTransaction(session)
    with pytest.raises(
        PersistenceOperationError, match="authentication persistence operation failed"
    ):
        transaction.login_account_for_update("user@example.com")
    assert session.execute.call_count == 1
    statement = session.execute.call_args.args[0]
    compiled = " ".join(str(statement.compile(dialect=postgresql.dialect())).split())
    assert compiled.endswith("FOR UPDATE OF users, password_credentials")


def test_registration_unique_race_maps_only_named_email_collision() -> None:
    session = MagicMock(spec=Session)
    original = SimpleNamespace(diag=SimpleNamespace(constraint_name="uq_users_email_normalized"))
    session.flush.side_effect = IntegrityError("statement", {}, original)
    transaction = SQLAlchemyAuthenticationTransaction(session)
    with pytest.raises(RegistrationConflictError, match="^registration conflict$"):
        transaction.register_user(
            "user@example.com",
            "Example User",
            hash_password("sufficiently long password"),
        )
    assert session.flush.call_count == 1
    session.refresh.assert_not_called()


def test_session_digest_collision_is_internal_and_never_retried() -> None:
    session = MagicMock(spec=Session)
    original = SimpleNamespace(
        diag=SimpleNamespace(constraint_name="uq_user_sessions_token_digest")
    )
    session.flush.side_effect = IntegrityError("statement", {}, original)
    transaction = SQLAlchemyAuthenticationTransaction(session)
    with pytest.raises(
        PersistenceOperationError, match="^authentication persistence operation failed$"
    ):
        transaction.record_login_success(
            USER_ID,
            None,
            session_token_digest("A" * 43),
            NOW,
            NOW + timedelta(days=30),
        )
    assert session.flush.call_count == 1


@pytest.mark.parametrize(
    ("method", "message"),
    [
        ("commit", "authentication persistence commit failed"),
        ("rollback", "authentication persistence rollback failed"),
        ("close", "authentication persistence close failed"),
    ],
)
def test_adapter_lifecycle_failures_are_static_and_exactly_once(method: str, message: str) -> None:
    session = MagicMock(spec=Session)
    getattr(session, method).side_effect = SQLAlchemyError("postgresql://user:secret@host/db")
    transaction = SQLAlchemyAuthenticationTransaction(session)
    with pytest.raises(PersistenceOperationError, match=f"^{message}$") as captured:
        getattr(transaction, method)()
    assert getattr(session, method).call_count == 1
    assert "secret" not in repr(captured.value)


def test_session_acquisition_failure_is_unavailable_and_not_retried() -> None:
    factory = MagicMock(side_effect=SQLAlchemyError("private database URL"))
    transaction_factory = create_authentication_transaction_factory(factory)
    with pytest.raises(PersistenceUnavailableError, match="PostgreSQL session acquisition failed"):
        transaction_factory()
    factory.assert_called_once_with()


def test_private_principal_resolution_binds_internal_session_id_without_secret_fields() -> None:
    user = User(
        user_id=USER_ID,
        email_normalized="principal@example.com",
        display_name="Principal",
        status=UserStatus.ACTIVE,
        created_at=NOW,
        updated_at=NOW,
    )
    user_session = UserSession(
        session_id=SESSION_ID,
        user_id=USER_ID,
        token_digest=session_token_digest("A" * 43),
        created_at=NOW,
        expires_at=NOW + timedelta(days=1),
    )
    result = MagicMock()
    result.one_or_none.return_value = (user, user_session)
    session = MagicMock(spec=Session)
    session.execute.return_value = result
    principal = SQLAlchemyAuthenticationTransaction(session).resolve_principal(
        user_session.token_digest, NOW
    )
    assert principal is not None
    assert principal.user.user_id == USER_ID
    assert principal.session_id == SESSION_ID
    assert user_session.token_digest not in repr(principal)
    statement = session.execute.call_args.args[0]
    compiled = " ".join(str(statement.compile(dialect=postgresql.dialect())).split())
    assert "user_sessions.token_digest" in compiled
    assert "user_sessions.revoked_at IS NULL" in compiled
    assert "user_sessions.expires_at >" in compiled
    assert "users.status" in compiled


def test_logout_lock_order_is_user_then_specific_session() -> None:
    user = User(
        user_id=USER_ID,
        email_normalized="logout-order@example.com",
        display_name="Logout Order",
        status=UserStatus.ACTIVE,
    )
    user_session = UserSession(
        session_id=SESSION_ID,
        user_id=USER_ID,
        token_digest=session_token_digest("B" * 43),
        created_at=NOW,
        expires_at=NOW + timedelta(days=1),
    )
    session = MagicMock(spec=Session)
    session.scalar.side_effect = [user_session, user, user_session]
    SQLAlchemyAuthenticationTransaction(session).revoke_session(user_session.token_digest, NOW)
    statements = [
        " ".join(str(call.args[0].compile(dialect=postgresql.dialect())).split())
        for call in session.scalar.call_args_list
    ]
    assert "FOR UPDATE" not in statements[0]
    assert statements[1].endswith("FOR UPDATE OF users")
    assert statements[2].endswith("FOR UPDATE OF user_sessions")
    assert user_session.revoked_at == NOW


def test_auth_service_boundary_has_no_http_or_orm_imports() -> None:
    path = API_ROOT / "app" / "services" / "authentication.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    forbidden = ("fastapi", "starlette", "sqlalchemy", "psycopg", "app.db", "app.api")
    assert not any(name.startswith(forbidden) for name in imported)


def test_router_has_no_sqlalchemy_or_orm_imports() -> None:
    path = API_ROOT / "app" / "api" / "v1" / "routers" / "auth.py"
    source = path.read_text(encoding="utf-8")
    assert "sqlalchemy" not in source
    assert "app.db" not in source
    assert "HTTPException" not in source


def test_real_postgresql_session_constraints_and_user_cascade(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = os.environ.get("AFOS_TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("AFOS_TEST_DATABASE_URL is not configured for this test runtime")
    monkeypatch.setenv("AFOS_DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine_from_url(database_url)
    session_factory = create_session_factory(engine)
    try:
        with session_factory.begin() as session:
            user = User(
                email_normalized="session-cascade@example.com",
                display_name="Session Cascade",
                status=UserStatus.ACTIVE,
            )
            user.password_credential = PasswordCredential(
                password_hash=hash_password("sufficiently long password")
            )
            session.add(user)
            session.flush()
            record = UserSession(
                user_id=user.user_id,
                token_digest=session_token_digest("A" * 43),
                created_at=NOW,
                expires_at=NOW + timedelta(days=30),
            )
            session.add(record)
        session_id = record.session_id
        with session_factory.begin() as session:
            session.execute(delete(User).where(User.user_id == user.user_id))
        with session_factory() as session:
            assert (
                session.scalar(select(UserSession).where(UserSession.session_id == session_id))
                is None
            )
    finally:
        engine.dispose()


def _configured_postgresql(
    monkeypatch: pytest.MonkeyPatch,
):
    database_url = os.environ.get("AFOS_TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("AFOS_TEST_DATABASE_URL is not configured for this test runtime")
    monkeypatch.setenv("AFOS_DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    engine = create_engine_from_url(database_url)
    if inspect(engine).get_table_names():
        command.downgrade(config, "base")
    command.upgrade(config, "head")
    return engine, create_session_factory(engine)


def _seed_login_account(session_factory, *, failed_login_count: int = 0) -> UUID:
    with session_factory.begin() as session:
        user = User(
            email_normalized="concurrent-login@example.com",
            display_name="Concurrent Login",
            status=UserStatus.ACTIVE,
        )
        user.password_credential = PasswordCredential(
            password_hash=hash_password("correct sufficiently long password"),
            failed_login_count=failed_login_count,
        )
        session.add(user)
        session.flush()
        return user.user_id


def test_real_postgresql_disabling_user_serializes_login_and_prevents_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, session_factory = _configured_postgresql(monkeypatch)
    user_id = _seed_login_account(session_factory)
    disabling = session_factory()
    statement_started = threading.Event()
    outcome: list[object] = []
    login_thread: threading.Thread | None = None
    try:
        disabling.begin()
        disabling.scalar(select(User).where(User.user_id == user_id).with_for_update(of=User))
        disabling.execute(
            update(User).where(User.user_id == user_id).values(status=UserStatus.DISABLED)
        )

        def observe_login_statement(
            _connection, _cursor, statement, _parameters, _context, _executemany
        ) -> None:
            normalized = " ".join(statement.split()).lower()
            if "for update of users, password_credentials" in normalized:
                statement_started.set()

        event.listen(engine, "before_cursor_execute", observe_login_statement)

        def authenticate() -> None:
            service = AuthenticationService(
                create_authentication_transaction_factory(session_factory),
                clock=lambda: NOW,
                token_generator=lambda: "A" * 43,
            )
            try:
                outcome.append(
                    service.authenticate(
                        "concurrent-login@example.com",
                        "correct sufficiently long password",
                    )
                )
            except BaseException as error:
                outcome.append(error)

        login_thread = threading.Thread(target=authenticate, daemon=True)
        login_thread.start()
        assert statement_started.wait(timeout=5), "concurrent login query was not issued"
        assert login_thread.is_alive(), "login crossed the held users row lock"
        event.remove(engine, "before_cursor_execute", observe_login_statement)
        disabling.commit()
        login_thread.join(timeout=5)
        assert not login_thread.is_alive(), "login did not resume after disabling commit"
        assert len(outcome) == 1
        assert isinstance(outcome[0], AuthenticationFailedError)
        with session_factory() as session:
            assert session.scalar(select(User.status).where(User.user_id == user_id)) == (
                UserStatus.DISABLED
            )
            assert session.scalar(select(func.count()).select_from(UserSession)) == 0
    finally:
        if login_thread is not None and login_thread.is_alive():
            disabling.rollback()
            login_thread.join(timeout=5)
        disabling.close()
        engine.dispose()


def test_real_postgresql_concurrent_failures_apply_fifth_lockout_without_lost_update(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, session_factory = _configured_postgresql(monkeypatch)
    user_id = _seed_login_account(session_factory, failed_login_count=3)
    barrier = threading.Barrier(3)
    outcomes: list[BaseException | None] = []

    def fail_login() -> None:
        service = AuthenticationService(
            create_authentication_transaction_factory(session_factory),
            clock=lambda: NOW,
        )
        barrier.wait(timeout=5)
        try:
            service.authenticate("concurrent-login@example.com", "wrong but sufficiently long")
        except BaseException as error:
            outcomes.append(error)
        else:
            outcomes.append(None)

    threads = [threading.Thread(target=fail_login, daemon=True) for _ in range(2)]
    try:
        for thread in threads:
            thread.start()
        barrier.wait(timeout=5)
        for thread in threads:
            thread.join(timeout=10)
        assert all(not thread.is_alive() for thread in threads)
        assert len(outcomes) == 2
        assert all(isinstance(error, AuthenticationFailedError) for error in outcomes)
        with session_factory() as session:
            credential = session.get(PasswordCredential, user_id)
            assert credential is not None
            assert credential.failed_login_count == 5
            assert credential.locked_until == NOW + timedelta(minutes=15)
            assert session.scalar(select(func.count()).select_from(UserSession)) == 0
    finally:
        for thread in threads:
            thread.join(timeout=5)
        engine.dispose()


def test_real_postgresql_session_lifecycle_matrix_is_read_only_until_logout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, session_factory = _configured_postgresql(monkeypatch)
    tokens = {
        name: character * 43
        for name, character in zip(
            ("valid", "expired", "revoked", "disabled"), ("A", "B", "C", "D"), strict=True
        )
    }
    with session_factory.begin() as session:
        user = User(
            email_normalized="session-matrix@example.com",
            display_name="Session Matrix",
            status=UserStatus.ACTIVE,
        )
        user.password_credential = PasswordCredential(
            password_hash=hash_password("correct sufficiently long password")
        )
        session.add(user)
        session.flush()
        user_id = user.user_id
        records = {
            "valid": UserSession(
                user_id=user_id,
                token_digest=session_token_digest(tokens["valid"]),
                created_at=NOW - timedelta(days=1),
                expires_at=NOW + timedelta(days=1),
            ),
            "expired": UserSession(
                user_id=user_id,
                token_digest=session_token_digest(tokens["expired"]),
                created_at=NOW - timedelta(days=2),
                expires_at=NOW - timedelta(days=1),
            ),
            "revoked": UserSession(
                user_id=user_id,
                token_digest=session_token_digest(tokens["revoked"]),
                created_at=NOW - timedelta(days=1),
                expires_at=NOW + timedelta(days=1),
                revoked_at=NOW - timedelta(hours=1),
            ),
            "disabled": UserSession(
                user_id=user_id,
                token_digest=session_token_digest(tokens["disabled"]),
                created_at=NOW - timedelta(days=1),
                expires_at=NOW + timedelta(days=1),
            ),
        }
        session.add_all(records.values())

    service = AuthenticationService(
        create_authentication_transaction_factory(session_factory), clock=lambda: NOW
    )
    try:
        assert service.resolve_current_session(tokens["valid"]).user_id == user_id
        for token in (tokens["expired"], tokens["revoked"], "E" * 43):
            with pytest.raises(AuthenticationRequiredError):
                service.resolve_current_session(token)

        with session_factory.begin() as session:
            session.execute(
                update(User).where(User.user_id == user_id).values(status=UserStatus.DISABLED)
            )
        with pytest.raises(AuthenticationRequiredError):
            service.resolve_current_session(tokens["disabled"])

        with session_factory.begin() as session:
            session.execute(
                update(User).where(User.user_id == user_id).values(status=UserStatus.ACTIVE)
            )
        service.logout(tokens["valid"])
        service.logout(tokens["valid"])
        service.logout(tokens["revoked"])
        with session_factory() as session:
            persisted = {
                record.token_digest: record
                for record in session.scalars(
                    select(UserSession).where(UserSession.user_id == user_id)
                )
            }
            assert persisted[session_token_digest(tokens["valid"])].revoked_at == NOW
            assert persisted[session_token_digest(tokens["expired"])].revoked_at is None
            assert persisted[session_token_digest(tokens["revoked"])].revoked_at == (
                NOW - timedelta(hours=1)
            )
            assert persisted[session_token_digest(tokens["disabled"])].revoked_at is None
            assert all(record.expires_at is not None for record in persisted.values())
    finally:
        engine.dispose()
