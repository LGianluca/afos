from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.routers.conversations import create_conversation_router
from app.services.conversation_orchestrator import ConversationTurnService, TurnRecord
from app.services.projects import ProjectPage


@pytest.fixture
def boundary():
    org, ws, cid, user, session, tid, mid = (uuid4() for _ in range(7))
    now = datetime.now(UTC)
    turn = TurnRecord(tid, cid, mid, 1, user, "PENDING", now, now, now)
    service = MagicMock(spec=ConversationTurnService)
    service.create_turn.return_value = turn
    service.list_turns.return_value = ProjectPage((turn,), None)
    auth = MagicMock()
    auth.resolve_current_principal.return_value = SimpleNamespace(
        user=SimpleNamespace(user_id=user), session_id=session
    )
    orchestrator = SimpleNamespace(provider=None, research_runner=None,
                                   budget_blocked=lambda intent: False,
                                   generate=AsyncMock(return_value=turn))
    app = FastAPI()
    app.include_router(
        create_conversation_router(
            lambda _: SimpleNamespace(
                service=service, authentication_service=auth, orchestrator=orchestrator
            )
        )
    )
    with TestClient(app) as client:
        client.cookies.set("afos_session", "synthetic-token")
        yield (
            client,
            service,
            orchestrator,
            f"/v1/organizations/{org}/workspaces/{ws}/conversations/{cid}",
            tid,
        )


def test_turn_dispatch_recovery_and_no_provider_metadata(boundary):
    client, service, orchestrator, path, tid = boundary
    response = client.post(
        path + "/turns", json={"idempotency_key": str(uuid4()), "content": "test"}
    )
    assert response.status_code == 201
    assert response.json()["status"] == "PENDING"
    assert "requested_by_user_id" not in response.json()
    assert response.headers["cache-control"] == "no-store"
    response = client.get(path + "/turns?limit=1")
    assert response.status_code == 200 and not response.json()["generation_available"]
    response = client.post(path + f"/turns/{tid}/attempts", json={"idempotency_key": str(uuid4())})
    assert response.status_code == 200
    orchestrator.generate.assert_awaited_once()


def test_current_budget_blocks_ui_availability_without_rewriting_historical_turns(boundary):
    client, service, orchestrator, path, _ = boundary
    orchestrator.provider = object()
    orchestrator.research_runner = object()
    orchestrator.budget_blocked = lambda intent: intent == "opportunity_research"
    response = client.get(path + "/turns")
    assert response.status_code == 200
    body = response.json()
    assert body["generation_available"] and not body["generation_blocked_by_budget"]
    assert not body["research_available"] and body["research_blocked_by_budget"]
    assert body["items"][0]["attempt_count"] == 0
    orchestrator.generate.assert_not_awaited()
    service.create_turn.assert_not_called()


@pytest.mark.parametrize(
    "extra",
    [
        {"role": "assistant"},
        {"role": "tool"},
        {"model": "x"},
        {"created_by_user_id": str(uuid4())},
        {"claim_token": str(uuid4())},
    ],
)
def test_turn_and_attempt_requests_are_user_only(boundary, extra):
    client, service, orchestrator, path, tid = boundary
    for endpoint, payload in [("/turns", {"content": "test"}), (f"/turns/{tid}/attempts", {})]:
        response = client.post(
            path + endpoint, json={"idempotency_key": str(uuid4())} | payload | extra
        )
        assert response.status_code == 400
    service.create_turn.assert_not_called()
    orchestrator.generate.assert_not_called()
