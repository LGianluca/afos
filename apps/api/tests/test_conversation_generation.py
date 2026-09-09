"""Generation acceptance on PostgreSQL. All external calls are test fakes."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError
from test_conversation_persistence import database  # noqa: F401

from alembic import command
from app.db.conversations import create_conversation_service
from app.db.models.conversations import (
    ConversationMessage,
    ConversationTurn,
    ConversationTurnAttempt,
)
from app.db.models.user_session import UserSession
from app.services.authentication import AuthenticationRequiredError
from app.services.conversation_orchestrator import ConversationOrchestrator
from app.services.llm_provider import GenerationSettings, LLMResult, ProviderFailure
from app.services.projects import ProjectConflictError, ProjectNotFoundError

SETTINGS = GenerationSettings("test-model")


@pytest.fixture
def setup(database):  # noqa: F811
    factory, org, ws, actors = database
    service = create_conversation_service(factory)
    conversation = service.create_conversation(actors[0], org, ws, uuid4())
    scope = (actors[0], org, ws, conversation.conversation_id)
    return factory, service, scope, conversation, actors


def test_success_atomic_provenance_no_open_transaction_and_replay(setup):
    factory, service, scope, _, _ = setup
    key = uuid4()
    turn = service.create_turn(*scope, key, "synthetic input")
    assert service.create_turn(*scope, key, "synthetic input") == turn

    class Provider:
        calls = 0

        async def generate(self, messages):
            self.calls += 1
            with factory() as session:
                # Other sessions must not have an open transaction across network I/O.
                assert (
                    session.scalar(
                        text(
                            "SELECT count(*) FROM pg_stat_activity "
                            "WHERE datname=current_database() "
                            "AND pid<>pg_backend_pid() AND xact_start IS NOT NULL"
                        )
                    )
                    == 0
                )
            assert messages[-1].content == "synthetic input"
            return LLMResult("synthetic response", "resolved-test-model", "req_test", 12, 4)

    provider = Provider()
    orchestrator = ConversationOrchestrator(service, provider, SETTINGS)
    attempt_key = uuid4()
    result = asyncio.run(orchestrator.generate(*scope, turn.turn_id, attempt_key))
    assert result.status == "SUCCEEDED"
    asyncio.run(orchestrator.generate(*scope, turn.turn_id, attempt_key))
    assert provider.calls == 1
    messages = service.list_messages(*scope).items
    assert [m.role for m in messages] == ["user", "assistant"]
    assert messages[1].created_by_user_id is None
    assert messages[1].turn_id == turn.turn_id
    with factory() as session:
        attempt = session.scalar(select(ConversationTurnAttempt))
        assert attempt.provider_request_id == "req_test"
        assert attempt.input_tokens == 12 and attempt.output_tokens == 4
        assert attempt.duration_ms >= 0 and attempt.resolved_model == "resolved-test-model"
        with pytest.raises(IntegrityError):
            session.execute(
                update(ConversationMessage)
                .where(ConversationMessage.role == "assistant")
                .values(created_by_user_id=scope[0].user_id)
            )
            session.commit()


def test_migrated_database_rejects_null_server_producer(setup):
    factory, service, scope, _, _ = setup
    turn = service.create_turn(*scope, uuid4(), "synthetic")
    _, attempt, _ = service.claim(*scope, turn.turn_id, uuid4(), SETTINGS)
    service.finalize(*scope, attempt, LLMResult("reply", "test"), None)
    with factory() as session, pytest.raises(IntegrityError):
        session.execute(
            update(ConversationMessage)
            .where(ConversationMessage.role == "assistant")
            .values(producer=None)
        )
        session.commit()


def test_concurrent_turn_and_claim_server_guards(setup):
    _, service, scope, _, _ = setup
    barrier = Barrier(2)

    def send():
        barrier.wait()
        try:
            return service.create_turn(*scope, uuid4(), "test")
        except ProjectConflictError:
            return None

    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(send) for _ in range(2)]
        turns = [f.result(timeout=10) for f in futures]
    assert sum(t is not None for t in turns) == 1
    turn = next(t for t in turns if t is not None)
    with pytest.raises(ProjectConflictError):
        service.save_user_message(*scope, uuid4(), "bypass")
    barrier = Barrier(2)

    def claim():
        barrier.wait()
        return service.claim(*scope, turn.turn_id, uuid4(), SETTINGS)

    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(claim) for _ in range(2)]
        claims = [f.result(timeout=10) for f in futures]
    assert sum(c[1] is not None for c in claims) == 1


@pytest.mark.parametrize("settings", [SETTINGS, pytest.param(GenerationSettings(
    "test-model", timeout_seconds=100, orchestration_timeout_seconds=340,
    attempt_deadline_seconds=355,
), id="research-355"), GenerationSettings(
    "test-model", timeout_seconds=100, orchestration_timeout_seconds=110,
    attempt_deadline_seconds=125,
)])
def test_expiry_crash_recovery_and_late_result_rejected(setup, settings):
    factory, service, scope, _, _ = setup
    turn = service.create_turn(*scope, uuid4(), "saved before crash")
    # Crash before claim: the user message survives and GET recovers the turn.
    with factory() as session:
        session.execute(
            update(ConversationTurn).values(deadline_at=datetime.now(UTC) - timedelta(1))
        )
        session.commit()
    assert service.list_turns(*scope).items[0].error_code == "expired"
    _, first, _ = service.claim(*scope, turn.turn_id, uuid4(), settings)
    assert first.timeout_seconds == settings.orchestration_seconds
    assert (first.deadline_at - first.created_at).total_seconds() == settings.deadline_seconds
    # Crash after provider result but before finalization.
    with factory() as session:
        session.execute(
            update(ConversationTurn).values(deadline_at=datetime.now(UTC) - timedelta(1))
        )
        session.commit()
    assert service.list_turns(*scope).items[0].status == "FAILED"
    _, second, _ = service.claim(*scope, turn.turn_id, uuid4(), settings)
    assert first.claim_token != second.claim_token
    with pytest.raises(ProjectConflictError):
        service.finalize(*scope, first, LLMResult("late", "test"), None)
    service.finalize(*scope, second, LLMResult("accepted", "test"), None)
    with pytest.raises(ProjectConflictError):
        service.finalize(*scope, second, LLMResult("duplicate", "test"), None)
    assert [m.content for m in service.list_messages(*scope).items] == [
        "saved before crash",
        "accepted",
    ]


def test_failed_attempt_replay_explicit_retry_and_out_of_order_guard(setup):
    _, service, scope, _, _ = setup
    turn = service.create_turn(*scope, uuid4(), "test")
    key = uuid4()
    _, attempt, _ = service.claim(*scope, turn.turn_id, key, SETTINGS)
    service.finalize(*scope, attempt, None, ProviderFailure("timeout"))
    assert service.claim(*scope, turn.turn_id, key, SETTINGS)[1] is None
    _, retry, _ = service.claim(*scope, turn.turn_id, uuid4(), SETTINGS)
    assert retry.number == 2
    service.finalize(*scope, retry, None, ProviderFailure("provider_error"))
    service.create_turn(*scope, uuid4(), "next")
    with pytest.raises(ProjectConflictError):
        service.claim(*scope, turn.turn_id, uuid4(), SETTINGS)
    assert len(service.list_messages(*scope).items) == 2


@pytest.mark.parametrize("change", ["session", "archive"])
def test_access_revalidated_after_network(setup, change):
    factory, service, scope, conversation, _ = setup
    turn = service.create_turn(*scope, uuid4(), "test")

    class Provider:
        async def generate(self, messages):
            if change == "archive":
                service.archive_project(*scope[:3], conversation.project_id)
            else:
                with factory() as session:
                    session.execute(
                        update(UserSession)
                        .where(UserSession.session_id == scope[0].session_id)
                        .values(revoked_at=datetime.now(UTC))
                    )
                    session.commit()
            return LLMResult("must not be published", "test")

    error = ProjectConflictError if change == "archive" else AuthenticationRequiredError
    with pytest.raises(error):
        asyncio.run(
            ConversationOrchestrator(service, Provider(), SETTINGS).generate(
                *scope, turn.turn_id, uuid4()
            )
        )
    with factory() as session:
        assert list(session.scalars(select(ConversationMessage.role))) == ["user"]


@pytest.mark.parametrize("operation", ["create", "claim", "finalize"])
def test_session_expiry_while_waiting_for_conversation_lock(setup, monkeypatch, operation):
    factory, service, scope, _, _ = setup
    turn = service.create_turn(*scope, uuid4(), "synthetic")
    _, attempt, _ = service.claim(*scope, turn.turn_id, uuid4(), SETTINGS)
    now = datetime.now(UTC)
    clock = [now]
    with factory() as session:
        session.execute(
            update(UserSession)
            .where(UserSession.session_id == scope[0].session_id)
            .values(expires_at=now + timedelta(seconds=5))
        )
        session.commit()
    original = service._read_conversation

    def delayed_read(*args, **kwargs):
        record = original(*args, **kwargs)
        clock[0] = now + timedelta(seconds=10)
        return record

    monkeypatch.setattr(service, "_clock", lambda: clock[0])
    monkeypatch.setattr(service, "_read_conversation", delayed_read)
    with pytest.raises(AuthenticationRequiredError):
        if operation == "create":
            service.create_turn(*scope, uuid4(), "blocked")
        elif operation == "claim":
            service.claim(*scope, turn.turn_id, uuid4(), SETTINGS)
        else:
            service.finalize(*scope, attempt, LLMResult("blocked", "test"), None)
    with factory() as session:
        assert list(session.scalars(select(ConversationMessage.role))) == ["user"]


def test_tenant_scope_and_context_limits(setup):
    _, service, scope, _, actors = setup
    for i in range(5):
        service.save_user_message(*scope, uuid4(), str(i) * 4000)
    turn = service.create_turn(*scope, uuid4(), "latest")
    with pytest.raises(ProjectNotFoundError):
        service.claim(actors[3], *scope[1:], turn.turn_id, uuid4(), SETTINGS)
    with pytest.raises(ProjectNotFoundError):
        service.claim(scope[0], uuid4(), *scope[2:], turn.turn_id, uuid4(), SETTINGS)
    _, attempt, context = service.claim(
        *scope,
        turn.turn_id,
        uuid4(),
        replace(SETTINGS, context_characters=8000, context_messages=3),
    )
    assert [m.content for m in context] == ["4" * 4000, "latest"]
    assert attempt.context_messages == 2
    assert len(service.list_messages(*scope).items) == 6


def test_generation_unavailable_preserves_history_and_turn(setup):
    _, service, scope, _, _ = setup
    turn = service.create_turn(*scope, uuid4(), "test")
    key = uuid4()
    result = asyncio.run(
        ConversationOrchestrator(service, None, None).generate(*scope, turn.turn_id, key)
    )
    assert result.error_code == "unavailable"
    assert len(service.list_messages(*scope).items) == 1
    assert service.claim(*scope, turn.turn_id, key, SETTINGS)[1] is None


def test_rate_limit_cooldown_attempt_cap_and_active_database_constraint(setup):
    factory, service, scope, _, _ = setup
    turn = service.create_turn(*scope, uuid4(), "test")
    _, attempt, _ = service.claim(*scope, turn.turn_id, uuid4(), SETTINGS)
    service.finalize(*scope, attempt, None, ProviderFailure("rate_limited"))
    with pytest.raises(ProjectConflictError):
        service.claim(*scope, turn.turn_id, uuid4(), SETTINGS)
    with factory() as session:
        session.execute(
            update(ConversationTurn).values(updated_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        session.commit()
    for _ in range(2):
        _, attempt, _ = service.claim(*scope, turn.turn_id, uuid4(), SETTINGS)
        service.finalize(*scope, attempt, None, ProviderFailure("timeout"))
    with pytest.raises(ProjectConflictError):
        service.claim(*scope, turn.turn_id, uuid4(), SETTINGS)
    service.create_turn(*scope, uuid4(), "next")
    with factory() as session, pytest.raises(IntegrityError):
        session.execute(
            update(ConversationTurn)
            .where(ConversationTurn.turn_id == turn.turn_id)
            .values(status="RUNNING")
        )
        session.commit()


def test_migration_preserves_existing_user_history(setup):
    _, service, scope, _, _ = setup
    original = service.save_user_message(*scope, uuid4(), "legacy user content")
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.downgrade(config, "20260905_0008")
    command.upgrade(config, "head")
    assert service.list_messages(*scope).items == (original,)


def test_atomic_finalize_rollback_and_lossless_migration_guard(setup, monkeypatch):
    factory, service, scope, _, _ = setup
    turn = service.create_turn(*scope, uuid4(), "test")
    _, attempt, _ = service.claim(*scope, turn.turn_id, uuid4(), SETTINGS)
    from app.db.conversations import SQLAlchemyConversationTransaction

    original = SQLAlchemyConversationTransaction.put_turn

    def fail(self, record):
        if record.status == "SUCCEEDED":
            raise RuntimeError("simulated crash")
        original(self, record)

    monkeypatch.setattr(SQLAlchemyConversationTransaction, "put_turn", fail)
    with pytest.raises(RuntimeError):
        service.finalize(*scope, attempt, LLMResult("rollback", "test"), None)
    assert len(service.list_messages(*scope).items) == 1
    assert service.list_turns(*scope).items[0].status == "RUNNING"
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    with pytest.raises(Exception, match="prevents lossless downgrade"):
        command.downgrade(config, "20260905_0008")
