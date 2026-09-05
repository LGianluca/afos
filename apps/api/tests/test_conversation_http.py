from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.routers.conversations import create_conversation_router
from app.db.conversations import SQLAlchemyConversationTransaction
from app.persistence.errors import PersistenceOperationError
from app.services.authentication import AuthenticationRequiredError
from app.services.conversations import ConversationRecord, ConversationService, MessageRecord
from app.services.projects import (
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectPage,
    ProjectValidationError,
)
from app.services.tenancy import Actor

ORG, WS, PROJECT, CID, USER, SESSION, KEY, MID = (uuid4() for _ in range(8))
BASE = f"/v1/organizations/{ORG}/workspaces/{WS}"
ITEM = f"{BASE}/conversations/{CID}"
NOW = datetime.now(UTC)
CONVERSATION = ConversationRecord(CID, ORG, WS, PROJECT, USER, NOW, KEY, "0" * 64)
MESSAGE = MessageRecord(MID, CID, 1, "untrusted message", USER, NOW, KEY, "0" * 64)


@pytest.fixture
def boundary():
    service = MagicMock(spec=ConversationService)
    service.create_conversation.return_value = CONVERSATION
    service.get_conversation.return_value = CONVERSATION
    service.list_conversations.return_value = ProjectPage((CONVERSATION,), None)
    service.save_user_message.return_value = MESSAGE
    service.list_messages.return_value = ProjectPage((MESSAGE,), None)
    auth = MagicMock()
    auth.resolve_current_principal.return_value = SimpleNamespace(
        user=SimpleNamespace(user_id=USER), session_id=SESSION
    )
    app = FastAPI()
    app.include_router(
        create_conversation_router(
            lambda _: SimpleNamespace(service=service, authentication_service=auth)
        )
    )
    with TestClient(app) as client:
        client.cookies.set("afos_session", "test-token")
        yield client, service, auth


@pytest.mark.parametrize(
    "method,path,payload,status",
    [
        ("POST", f"{BASE}/conversations", {"idempotency_key": str(KEY)}, 201),
        (
            "POST",
            f"{BASE}/conversations",
            {"idempotency_key": str(KEY), "project_id": str(PROJECT)},
            201,
        ),
        ("GET", f"{BASE}/projects/{PROJECT}/conversations", None, 200),
        ("GET", ITEM, None, 200),
        ("POST", ITEM + "/messages", {"idempotency_key": str(KEY), "content": "test"}, 201),
        ("GET", ITEM + "/messages?limit=1&cursor=" + str(MID), None, 200),
    ],
)
def test_http_contract_dispatch_actor_and_no_private_fields(
    boundary, method, path, payload, status
):
    client, service, auth = boundary
    response = client.request(method, path, json=payload)
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "request_hash" not in response.text and "idempotency_key" not in response.text
    assert service.method_calls[0].args[:3] == (Actor(USER, SESSION), ORG, WS)
    auth.resolve_current_principal.assert_called_once_with("test-token")
    if path.endswith("/messages"):
        assert response.json()["role"] == "user"


@pytest.mark.parametrize(
    "extra",
    [{"role": role} for role in ["assistant", "system", "tool", "user"]]
    + [{"created_by_user_id": str(USER)}, {"organization_id": str(ORG)}, {"sequence": 1}],
)
def test_client_cannot_attribute_role_actor_or_sequence(boundary, extra):
    client, service, _ = boundary
    response = client.post(
        ITEM + "/messages", json={"content": "test", "idempotency_key": str(KEY)} | extra
    )
    assert response.status_code == 400
    service.save_user_message.assert_not_called()


@pytest.mark.parametrize(
    "query",
    ["?limit=0", "?limit=101", "?limit=01", "?limit=1&limit=2", "?cursor=bad", "?unknown=true"],
)
def test_pagination_fails_closed(boundary, query):
    client, service, _ = boundary
    assert client.get(ITEM + "/messages" + query).status_code == 400
    service.list_messages.assert_not_called()


@pytest.mark.parametrize(
    "body,status",
    [
        ('{"idempotency_key":"' + str(KEY) + '","content":"one","content":"two"}', 400),
        ('{"content":"' + "x" * 1_048_576 + '"}', 413),
        ("[]", 400),
    ],
    ids=["duplicate", "oversized", "array"],
)
def test_body_bounds_duplicates_and_error_sanitization(boundary, body, status):
    client, service, _ = boundary
    response = client.post(
        ITEM + "/messages", content=body, headers={"content-type": "application/json"}
    )
    assert response.status_code == status
    assert "content" not in response.text
    service.save_user_message.assert_not_called()


@pytest.mark.parametrize(
    "error,status",
    [
        (ProjectConflictError("private message"), 409),
        (ProjectNotFoundError("private message"), 404),
        (RuntimeError("private message"), 500),
        (PersistenceOperationError("private message"), 500),
    ],
)
def test_errors_never_echo_message_or_internals(boundary, error, status):
    client, service, _ = boundary
    service.get_conversation.side_effect = error
    response = client.get(ITEM)
    assert response.status_code == status
    assert "private" not in response.text


def test_session_failure_precedes_service_dispatch(boundary):
    client, service, auth = boundary
    auth.resolve_current_principal.side_effect = AuthenticationRequiredError("private")
    assert client.get(ITEM).status_code == 401
    service.get_conversation.assert_not_called()


@pytest.mark.parametrize("content", ["", "  ", "\x00", "a" * 8001, "\ud800", 4, None])
def test_invalid_untrusted_content_is_rejected_before_transaction(content):
    factory = MagicMock()
    service = ConversationService(factory)
    with pytest.raises(ProjectValidationError):
        service.save_user_message(Actor(USER, SESSION), ORG, WS, CID, KEY, content)
    factory.assert_not_called()


def test_adapter_sanitizes_database_exceptions():
    session = MagicMock(spec=Session)
    session.scalar.side_effect = SQLAlchemyError("private message and connection")
    tx = SQLAlchemyConversationTransaction(session)
    with pytest.raises(PersistenceOperationError) as captured:
        tx.conversation(ORG, WS, CID, lock=True)
    assert "private" not in str(captured.value)


def test_composition_owns_conversation_runtime_and_fails_closed():
    from app.api.lib.runtime_state import CONVERSATION_RUNTIME_STATE_KEY
    from app.main import create_app

    class Runtime:
        session_factory = staticmethod(lambda: object())

        def initialize(self, _environ):
            pass

        def is_ready(self):
            return True

        def dispose(self):
            pass

    created = []

    def factory(_session_factory):
        service = object()
        created.append(service)
        return service

    application = create_app(
        database_runtime_factory=Runtime,
        conversation_service_factory=factory,
        authentication_environ={"AFOS_SESSION_COOKIE_SECURE": "false"},
    )
    for _ in range(2):
        with TestClient(application) as client:
            runtime = getattr(application.state, CONVERSATION_RUNTIME_STATE_KEY)
            assert runtime.service is created[-1]
            assert client.get("/ready").status_code == 200
        assert not hasattr(application.state, CONVERSATION_RUNTIME_STATE_KEY)
    assert created[0] is not created[1]

    def failure(_session_factory):
        raise RuntimeError("private config")

    unavailable = create_app(
        database_runtime_factory=Runtime,
        conversation_service_factory=failure,
        authentication_environ={"AFOS_SESSION_COOKIE_SECURE": "false"},
    )
    with TestClient(unavailable) as client:
        assert client.get("/ready").status_code == 503
        response = client.get(ITEM)
        assert response.status_code == 503
        assert "private" not in response.text
