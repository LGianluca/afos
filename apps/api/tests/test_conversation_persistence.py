"""PostgreSQL acceptance tests: no substitute database for locks or constraints."""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DataError, IntegrityError

from alembic import command
from app.db.conversations import SQLAlchemyConversationTransaction, create_conversation_service
from app.db.models.conversations import Conversation, ConversationMessage
from app.db.models.projects import Project
from app.db.models.tenancy import (
    Organization,
    OrganizationMembership,
    Workspace,
    WorkspaceMembership,
)
from app.db.models.user import User, UserStatus
from app.db.models.user_session import UserSession
from app.db.session import create_engine_from_url, create_session_factory
from app.services.authentication import AuthenticationRequiredError
from app.services.conversations import ConversationService
from app.services.projects import (
    ProjectAuthorizationDeniedError,
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectValidationError,
)
from app.services.tenancy import (
    Actor,
    OrganizationRole,
    OrganizationStatus,
    WorkspaceRole,
    WorkspaceStatus,
)


@pytest.fixture
def database(monkeypatch):
    url = os.environ.get("AFOS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("AFOS_TEST_DATABASE_URL is not configured")
    monkeypatch.setenv("AFOS_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine_from_url(url)
    factory = create_session_factory(engine)
    now = datetime.now(UTC)
    org, workspace = uuid4(), uuid4()
    actors = [Actor(uuid4(), uuid4()) for _ in range(4)]
    with factory() as session:
        session.add(
            Organization(
                organization_id=org,
                display_name="Test",
                status=OrganizationStatus.ACTIVE,
                created_at=now,
                updated_at=now,
            )
        )
        for i, actor in enumerate(actors):
            session.add(
                User(
                    user_id=actor.user_id,
                    email_normalized=f"user{i}@example.com",
                    display_name="Test",
                    status=UserStatus.ACTIVE,
                    created_at=now,
                    updated_at=now,
                )
            )
        session.flush()
        session.add(
            Workspace(
                workspace_id=workspace,
                organization_id=org,
                display_name="Test",
                normalized_name="test",
                status=WorkspaceStatus.ACTIVE,
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        for i, actor in enumerate(actors):
            session.add(
                UserSession(
                    session_id=actor.session_id,
                    user_id=actor.user_id,
                    token_digest=f"{i:064x}",
                    created_at=now,
                    expires_at=now + timedelta(days=1),
                )
            )
            if i < 3:
                session.add(
                    OrganizationMembership(
                        organization_id=org,
                        user_id=actor.user_id,
                        role=OrganizationRole.OWNER if i == 0 else OrganizationRole.MEMBER,
                        created_at=now,
                    )
                )
                session.flush()
                if i:
                    session.add(
                        WorkspaceMembership(
                            organization_id=org,
                            workspace_id=workspace,
                            user_id=actor.user_id,
                            role=WorkspaceRole.CONTRIBUTOR if i == 1 else WorkspaceRole.VIEWER,
                            created_at=now,
                        )
                    )
        session.commit()
    try:
        yield factory, org, workspace, actors
    finally:
        # This fixture owns the disposable acceptance database. Remove synthetic
        # generation data before the next test's intentionally lossless downgrade.
        with engine.begin() as connection:
            connection.execute(text("TRUNCATE conversation_messages, conversation_turns, "
                                    "conversation_turn_attempts CASCADE"))
        engine.dispose()


def test_persistent_resume_atomic_creation_idempotency_and_pagination(database):
    factory, org, ws, actors = database
    actor = actors[0]
    service = create_conversation_service(factory)
    key = uuid4()
    conversation = service.create_conversation(actor, org, ws, key)
    assert service.create_conversation(actor, org, ws, key) == conversation
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Project)) == 1
    with pytest.raises(ProjectConflictError):
        service.create_conversation(actor, org, ws, key, conversation.project_id)
    second = service.create_conversation(actor, org, ws, uuid4(), conversation.project_id)
    assert second.conversation_id != conversation.conversation_id
    page = service.list_conversations(actor, org, ws, conversation.project_id, limit=1)
    tail = service.list_conversations(
        actor, org, ws, conversation.project_id, after=page.next_cursor
    )
    assert {p.conversation_id for p in (*page.items, *tail.items)} == {
        conversation.conversation_id,
        second.conversation_id,
    }
    assert tail.next_cursor is None
    # A fixed timestamp demonstrates that time is not the ordering key.
    service._clock = lambda: conversation.created_at
    messages = [
        service.save_user_message(
            actor, org, ws, conversation.conversation_id, uuid4(), f"message {i}"
        )
        for i in range(3)
    ]
    assert (
        service.save_user_message(
            actor, org, ws, conversation.conversation_id, messages[0].idempotency_key, "message 0"
        )
        == messages[0]
    )
    with pytest.raises(ProjectConflictError):
        service.save_user_message(
            actor, org, ws, conversation.conversation_id, messages[0].idempotency_key, "changed"
        )
    reopened = create_conversation_service(factory)
    assert reopened.get_conversation(actor, org, ws, conversation.conversation_id) == conversation
    page = reopened.list_messages(actor, org, ws, conversation.conversation_id, limit=2)
    tail = reopened.list_messages(
        actor, org, ws, conversation.conversation_id, after=page.next_cursor
    )
    assert [m.sequence for m in (*page.items, *tail.items)] == [1, 2, 3]
    assert len({m.created_at for m in messages}) == 1
    assert tail.next_cursor is None
    with pytest.raises(ProjectValidationError):
        reopened.list_messages(actor, org, ws, second.conversation_id, after=messages[0].message_id)


def test_creation_failure_rolls_back_project_and_retry_succeeds(database):
    factory, org, ws, actors = database

    class FailingTransaction(SQLAlchemyConversationTransaction):
        def add_conversation(self, record):
            super().add_conversation(record)
            raise RuntimeError("injected failure")

    failing = ConversationService(lambda: FailingTransaction(factory()))
    key = uuid4()
    with pytest.raises(RuntimeError):
        failing.create_conversation(actors[0], org, ws, key)
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Project)) == 0
        assert session.scalar(select(func.count()).select_from(Conversation)) == 0
    create_conversation_service(factory).create_conversation(actors[0], org, ws, key)


def _concurrent(actions):
    barrier = Barrier(len(actions))

    def run(action):
        barrier.wait(timeout=10)
        return action()

    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        return list(pool.map(run, actions))


def test_concurrent_creation_sends_and_divergent_payloads(database):
    factory, org, ws, actors = database
    service = create_conversation_service(factory)
    key = uuid4()
    records = _concurrent([lambda: service.create_conversation(actors[0], org, ws, key)] * 4)
    assert len({r.conversation_id for r in records}) == 1
    conversation = records[0]
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Project)) == 1
    key = uuid4()
    records = _concurrent(
        [
            lambda: service.save_user_message(
                actors[0], org, ws, conversation.conversation_id, key, "same"
            )
        ]
        * 4
    )
    assert len({r.message_id for r in records}) == 1
    actions = [
        lambda a=a: service.save_user_message(
            a, org, ws, conversation.conversation_id, uuid4(), "different actors"
        )
        for a in actors[:2]
    ]
    assert sorted(r.sequence for r in _concurrent(actions)) == [2, 3]
    key = uuid4()

    def divergent(content):
        try:
            return service.save_user_message(
                actors[0], org, ws, conversation.conversation_id, key, content
            )
        except ProjectConflictError:
            return None

    results = _concurrent([lambda: divergent("one"), lambda: divergent("two")])
    assert sum(r is None for r in results) == 1
    assert len(service.list_messages(actors[0], org, ws, conversation.conversation_id).items) == 4


def test_authorization_hiding_archive_and_session_revocation(database):
    factory, org, ws, actors = database
    service = create_conversation_service(factory)
    conversation = service.create_conversation(actors[0], org, ws, uuid4())
    cid = conversation.conversation_id
    for actor, expected in [
        (actors[2], ProjectAuthorizationDeniedError),
        (actors[3], ProjectNotFoundError),
    ]:
        with pytest.raises(expected):
            service.create_conversation(actor, org, ws, uuid4(), conversation.project_id)
        with pytest.raises(expected):
            service.save_user_message(actor, org, ws, cid, uuid4(), "test")
    assert service.get_conversation(actors[2], org, ws, cid) == conversation
    for operation in [
        lambda: service.get_conversation(actors[3], org, ws, cid),
        lambda: service.list_messages(actors[0], uuid4(), ws, cid),
        lambda: service.list_conversations(actors[0], org, uuid4(), conversation.project_id),
        lambda: service.create_conversation(actors[0], org, ws, uuid4(), uuid4()),
    ]:
        with pytest.raises(ProjectNotFoundError):
            operation()
    service.archive_project(actors[0], org, ws, conversation.project_id)
    assert service.get_conversation(actors[0], org, ws, cid) == conversation
    with pytest.raises(ProjectConflictError):
        service.save_user_message(actors[0], org, ws, cid, uuid4(), "test")
    with factory() as session:
        session.execute(
            update(UserSession)
            .where(UserSession.session_id == actors[0].session_id)
            .values(revoked_at=datetime.now(UTC))
        )
        session.commit()
    with pytest.raises(AuthenticationRequiredError):
        service.get_conversation(actors[0], org, ws, cid)


def test_database_constraints_reject_invalid_writes(database):
    factory, org, ws, actors = database
    service = create_conversation_service(factory)
    conversation = service.create_conversation(actors[0], org, ws, uuid4())
    message = service.save_user_message(
        actors[0], org, ws, conversation.conversation_id, uuid4(), "ok"
    )
    for changes in [
        {"role": "assistant"},
        {"role": "system"},
        {"role": "tool"},
        {"sequence": 0},
        {"content": ""},
        {"conversation_id": uuid4()},
    ]:
        with factory() as session, pytest.raises(IntegrityError):
            session.execute(
                update(ConversationMessage)
                .where(ConversationMessage.message_id == message.message_id)
                .values(**changes)
            )
            session.commit()
    with factory() as session, pytest.raises(DataError):
        session.execute(
            update(ConversationMessage)
            .where(ConversationMessage.message_id == message.message_id)
            .values(content="a" * 8001)
        )
        session.commit()
    for changes in [
        {"organization_id": uuid4()},
        {"workspace_id": uuid4()},
        {"project_id": uuid4()},
    ]:
        with factory() as session, pytest.raises(IntegrityError):
            session.execute(
                update(Conversation)
                .where(Conversation.conversation_id == conversation.conversation_id)
                .values(**changes)
            )
            session.commit()
    for changes in [{"sequence": 2}, {"idempotency_key": uuid4()}]:
        with factory() as session, pytest.raises(IntegrityError):
            values = asdict(message) | {"message_id": uuid4(), "role": "user"} | changes
            session.add(ConversationMessage(**values))
            session.commit()


def test_concurrent_creation_payload_conflict_and_replay_across_sessions(database):
    factory, org, ws, actors = database
    service = create_conversation_service(factory)
    original = service.create_conversation(actors[0], org, ws, uuid4())
    key = uuid4()

    def create(project):
        try:
            return service.create_conversation(actors[0], org, ws, key, project)
        except ProjectConflictError:
            return None

    results = _concurrent([lambda: create(None), lambda: create(original.project_id)])
    assert sum(result is None for result in results) == 1
    winner = next(result for result in results if result is not None)
    new_session = uuid4()
    with factory() as session:
        session.add(
            UserSession(
                session_id=new_session,
                user_id=actors[0].user_id,
                token_digest="f" * 64,
                created_at=datetime.now(UTC),
                expires_at=datetime.now(UTC) + timedelta(days=1),
            )
        )
        session.commit()
    actor = Actor(actors[0].user_id, new_session)
    requested_project = original.project_id if winner.project_id == original.project_id else None
    assert service.create_conversation(actor, org, ws, key, requested_project) == winner
    with factory() as session:
        count = session.scalar(select(func.count()).select_from(Project))
        assert count == (1 if requested_project else 2)
    # Same key belongs independently to another authorized user.
    other = service.create_conversation(actors[1], org, ws, key, original.project_id)
    assert other.conversation_id != winner.conversation_id
