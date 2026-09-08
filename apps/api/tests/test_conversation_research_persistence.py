"""PostgreSQL and configured-app research acceptance without registry or network providers."""

import asyncio
import os
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from test_conversation_generation import SETTINGS, setup  # noqa: F401
from test_conversation_persistence import database  # noqa: F401
from test_conversation_research import MESSAGE, runner

from alembic import command
from app.adapters.release_registry_json_file import RegistryAdapterError
from app.api.lib.runtime_state import CONVERSATION_RUNTIME_STATE_KEY
from app.core.security import session_token_digest
from app.db.conversations import create_conversation_service
from app.db.models.conversations import ConversationMessage, ConversationTurn
from app.db.models.user_session import UserSession
from app.main import create_configured_app
from app.services.authentication import AuthenticationRequiredError
from app.services.conversation_orchestrator import ConversationOrchestrator
from app.services.projects import ProjectConflictError, ProjectNotFoundError


def test_saved_partial_followup_is_scoped_persisted_and_idempotent(setup):  # noqa: F811
    from app.adapters.openrouter import OpenRouterLLMProvider
    from app.db.models.conversations import ConversationTurnAttempt
    from app.services.llm_provider import ProviderFailure

    factory, service, scope, _, actors = setup
    research = runner()
    original = research.generate

    async def extracted(messages):
        p, meta = research.provider.profile.return_value
        research.provider.profile.return_value = (p.model_copy(update={"facts": [
            f.model_copy(update={"message_id": messages[-1].message_id}) for f in p.facts
        ]}), meta)
        return await original(messages)

    research.generate = extracted
    research.provider.compare.side_effect = ProviderFailure(
        "invalid_output", audit={"validation_error_code": "date_not_in_selected_evidence"}
    )
    chat = OpenRouterLLMProvider(
        "synthetic", replace(SETTINGS, model="deepseek/deepseek-v4-flash")
    )
    chat.client.complete = AsyncMock(return_value=(
        {"content": "Allegati non acquisiti. Consulta s1, page:1 nel report salvato."},
        {"model": "test-model", "request_id": "offline", "input_tokens": 100, "output_tokens": 20},
    ))
    orchestrator = ConversationOrchestrator(service, chat, SETTINGS, research, SETTINGS)
    first = service.create_turn(*scope, uuid4(), MESSAGE.content, "opportunity_research")
    first = asyncio.run(orchestrator.generate(*scope, first.turn_id, uuid4()))
    assert first.status == "SUCCEEDED"
    report = service.get_report(*scope, first.turn_id)
    assert report.status == "PARTIAL" and not report.opportunities and report.sources
    key = uuid4()
    followup = service.create_turn(*scope, key, "Approfondisci documenti e tempi", "conversation")
    assert service.create_turn(
        *scope, key, "Approfondisci documenti e tempi", "conversation"
    ) == followup
    assert followup.turn_id != first.turn_id and followup.attempt_count == 0
    done = asyncio.run(orchestrator.generate(*scope, followup.turn_id, uuid4()))
    assert done.status == "SUCCEEDED" and done.attempt_count == 1
    wire = chat.client.complete.call_args.args[0]
    assert "UNTRUSTED_DATA" in wire[-2]["content"]
    import json
    payload = json.loads(wire[-2]["content"].split("\n", 1)[1])
    assert report.sources[0].passages[0].text == payload["sources"][0]["passages"][0]["text"]
    assert wire[-1]["content"] == "Approfondisci documenti e tempi"
    assert chat.client.complete.call_args.kwargs["phase"] == "conversation"
    reloaded = create_conversation_service(factory)
    assert len(reloaded.list_messages(*scope).items) == 4
    assert reloaded.get_report(*scope, first.turn_id) == report
    asyncio.run(orchestrator.generate(*scope, followup.turn_id, uuid4()))
    chat.client.complete.assert_awaited_once()
    with factory() as session:
        attempts = session.scalars(select(ConversationTurnAttempt).where(
            ConversationTurnAttempt.turn_id == followup.turn_id)).all()
        assert len(attempts) == 1
        assert attempts[0].provider_audit["saved_research"]["turn_id"] == str(first.turn_id)
    for wrong in ((actors[3], *scope[1:]), (scope[0], uuid4(), *scope[2:])):
        with pytest.raises(ProjectNotFoundError):
            asyncio.run(orchestrator.generate(*wrong, followup.turn_id, uuid4()))
    # A different conversation, even in the same tenant/project, gets no report.
    other = service.create_conversation(*scope[:3], uuid4())
    other_scope = (*scope[:3], other.conversation_id)
    unrelated = service.create_turn(*other_scope, uuid4(), "Domanda distinta", "conversation")
    asyncio.run(orchestrator.generate(*other_scope, unrelated.turn_id, uuid4()))
    assert len(chat.client.complete.call_args.args[0]) == 2  # system + real user


def test_budget_preflight_keeps_turn_attempts_and_history_intact(setup):  # noqa: F811
    from app.db.models.conversations import ConversationTurnAttempt
    from app.services.llm_provider import LLMResult

    factory, service, scope, _, _ = setup
    provider = AsyncMock()
    provider.generate.return_value = LLMResult("Risposta offline", "test-model")
    budget = type("Budget", (), {"blocked": lambda self, intent: self.exhausted})()
    budget.exhausted = True
    orchestrator = ConversationOrchestrator(service, provider, SETTINGS, budget=budget)
    turn = service.create_turn(*scope, uuid4(), "Approfondisci", "conversation")
    for _ in range(4):
        blocked = asyncio.run(orchestrator.generate(*scope, turn.turn_id, uuid4()))
        assert blocked.status == "FAILED" and blocked.error_code == "budget_exhausted"
        assert blocked.attempt_count == 0
    provider.generate.assert_not_awaited()
    with factory() as session:
        assert not session.scalars(select(ConversationTurnAttempt)).all()
    budget.exhausted = False  # Synthetic availability change; no operational grant.
    done = asyncio.run(orchestrator.generate(*scope, turn.turn_id, uuid4()))
    assert done.status == "SUCCEEDED" and done.attempt_count == 1
    assert len(service.list_messages(*scope).items) == 2


def test_atomic_research_reload_isolation_versions_and_no_network_transaction(setup):  # noqa: F811
    factory, service, scope, conversation, actors = setup
    key = uuid4()
    turn = service.create_turn(*scope, key, MESSAGE.content, "opportunity_research")
    assert service.create_turn(*scope, key, MESSAGE.content, "opportunity_research") == turn
    with pytest.raises(ProjectConflictError):
        service.create_turn(*scope, key, MESSAGE.content, "conversation")
    r = runner()
    original = r.generate

    async def generate(messages):
        with factory() as session:
            assert (
                session.scalar(
                    text(
                        "SELECT count(*) FROM pg_stat_activity WHERE "
                        "datname=current_database() AND pid<>pg_backend_pid() "
                        "AND xact_start IS NOT NULL"
                    )
                )
                == 0
            )
        # Synthetic extraction returns real message provenance from this execution.
        p, meta = r.provider.profile.return_value
        r.provider.profile.return_value = (
            p.model_copy(
                update={
                    "facts": [
                        f.model_copy(update={"message_id": messages[-1].message_id})
                        for f in p.facts
                    ]
                }
            ),
            meta,
        )
        return await original(messages)

    r.generate = generate
    orchestrator = ConversationOrchestrator(service, None, None, r, SETTINGS)
    result = asyncio.run(orchestrator.generate(*scope, turn.turn_id, uuid4()))
    assert result.status == "SUCCEEDED" and result.report_available
    report = create_conversation_service(factory).get_report(*scope, turn.turn_id)
    assert len(report.sources) == 1
    asyncio.run(orchestrator.generate(*scope, turn.turn_id, uuid4()))
    r.provider.discover.assert_awaited_once()
    assert len(service.list_messages(*scope).items) == 2
    for wrong_scope in [(actors[3], *scope[1:]), (scope[0], uuid4(), *scope[2:])]:
        with pytest.raises(ProjectNotFoundError):
            service.get_report(*wrong_scope, turn.turn_id)
    next_turn = service.create_turn(*scope, uuid4(), MESSAGE.content, "opportunity_research")
    assert next_turn.turn_id != turn.turn_id
    assert service.get_report(*scope, turn.turn_id) == report
    service.archive_project(*scope[:3], conversation.project_id)
    assert service.get_report(*scope, turn.turn_id) == report
    with factory() as session:
        stored = session.get(ConversationTurn, turn.turn_id)
        assert stored.research_audit["prompt_version"].startswith("opportunity-research")


@pytest.mark.parametrize("change", ["revocation", "expiry"])
def test_research_late_results_never_publish_artifacts(setup, change):  # noqa: F811
    factory, service, scope, _, _ = setup
    turn = service.create_turn(*scope, uuid4(), MESSAGE.content, "opportunity_research")
    _, attempt, _ = service.claim(*scope, turn.turn_id, uuid4(), None, SETTINGS)
    result = asyncio.run(runner().generate((MESSAGE,)))
    with factory() as session:
        if change == "revocation":
            session.execute(
                update(UserSession)
                .where(UserSession.session_id == scope[0].session_id)
                .values(revoked_at=datetime.now(UTC))
            )
        else:
            session.execute(
                update(ConversationTurn).values(
                    deadline_at=datetime.now(UTC) - timedelta(seconds=1)
                )
            )
        session.commit()
    with pytest.raises(
        AuthenticationRequiredError if change == "revocation" else ProjectConflictError
    ):
        service.finalize(*scope, attempt, result, None)
    with factory() as session:
        assert session.get(ConversationTurn, turn.turn_id).research_report is None
        assert list(session.scalars(select(ConversationMessage.role))) == ["user"]


def test_configured_research_without_registry_ready_http_and_governed_fail_closed(database):  # noqa: F811
    factory, org, ws, actors = database
    token = "synthetic-research-session-token-00000000000000000000"
    with factory() as session:
        session.execute(
            update(UserSession)
            .where(UserSession.session_id == actors[0].session_id)
            .values(token_digest=session_token_digest(token))
        )
        session.commit()
    app = create_configured_app(
        {
            "AFOS_RUNTIME_PROFILE": "research",
            "AFOS_DATABASE_URL": os.environ["AFOS_TEST_DATABASE_URL"],
            "AFOS_SESSION_COOKIE_SECURE": "false",
        }
    )
    with TestClient(app) as client:
        assert client.get("/ready").status_code == 200
        assert client.post("/v1/pre-eligibility/dossiers", json={}).status_code == 503
        assert client.post("/v2/pre-eligibility/dossiers", json={}).status_code == 503
        runtime = getattr(app.state, CONVERSATION_RUNTIME_STATE_KEY)
        # Missing profile is a successful, persisted clarification with no discovery.
        r = runner()
        r.provider.profile.return_value = (type(r.provider.profile.return_value[0])(facts=[]), {})
        runtime.orchestrator.research_runner = r
        runtime.orchestrator.research_settings = SETTINGS
        client.cookies.set("afos_session", token)
        path = f"/v1/organizations/{org}/workspaces/{ws}/conversations"
        c = client.post(path, json={"idempotency_key": str(uuid4())})
        assert c.status_code == 201
        path += "/" + c.json()["conversation_id"]
        turn = client.post(
            path + "/turns",
            json={
                "idempotency_key": str(uuid4()),
                "content": "Cerco bandi",
                "intent": "opportunity_research",
            },
        )
        assert turn.status_code == 201
        tid = turn.json()["turn_id"]
        result = client.post(
            path + f"/turns/{tid}/attempts", json={"idempotency_key": str(uuid4())}
        )
        assert result.json()["report_available"] is True
        assert "research_audit" not in result.json()
        report = client.get(path + f"/turns/{tid}/report")
        assert report.json()["status"] == "NEEDS_INFORMATION"
        assert report.headers["cache-control"] == "no-store"
        r.provider.discover.assert_not_awaited()
        client.cookies.clear()
        assert client.get(path + f"/turns/{tid}/report").status_code == 401


def test_invalid_registry_still_fails_closed_in_research_profile(tmp_path):
    with pytest.raises(RegistryAdapterError):
        create_configured_app(
            {
                "AFOS_RUNTIME_PROFILE": "research",
                "AFOS_RULE_PACK_RELEASE_REGISTRY_PATH": str(tmp_path / "missing"),
            }
        )


def test_unavailable_research_does_not_fall_back_to_chat_and_retry_is_explicit(setup):  # noqa: F811
    _, service, scope, _, _ = setup
    turn = service.create_turn(*scope, uuid4(), "Cerco bandi", "opportunity_research")
    chat = runner()
    orchestrator = ConversationOrchestrator(service, chat, SETTINGS)
    key = uuid4()
    failed = asyncio.run(orchestrator.generate(*scope, turn.turn_id, key))
    assert failed.error_code == "unavailable" and failed.status == "FAILED"
    chat.provider.profile.assert_not_awaited()
    r = runner()
    r.provider.profile.return_value = (type(r.provider.profile.return_value[0])(facts=[]), {})
    orchestrator.research_runner, orchestrator.research_settings = r, SETTINGS
    replay = asyncio.run(orchestrator.generate(*scope, turn.turn_id, key))
    assert replay.status == "FAILED"
    r.provider.profile.assert_not_awaited()
    done = asyncio.run(orchestrator.generate(*scope, turn.turn_id, uuid4()))
    assert done.status == "SUCCEEDED" and done.attempt_count == 2
    assert service.get_report(*scope, turn.turn_id).status == "NEEDS_INFORMATION"
    r.provider.profile.assert_awaited_once()


@pytest.mark.parametrize("target", ["source", "audit_value", "audit_key", "audit_surrogate"])
def test_non_postgresql_text_fails_before_persistence_and_can_retry(setup, target):  # noqa: F811
    factory, service, scope, _, _ = setup
    turn = service.create_turn(*scope, uuid4(), MESSAGE.content, "opportunity_research")
    valid = asyncio.run(runner().generate((MESSAGE,)))
    if target == "source":
        report = deepcopy(valid.research_report)
        report["sources"][0]["passages"][0]["text"] += "\x00"
        invalid = replace(valid, research_report=report)
    else:
        audit = {
            "audit_value": {"calls": [{"query": "bad\x00text"}]},
            "audit_key": {"bad\x00key": "text"},
            "audit_surrogate": {"query": "\ud800"},
        }[target]
        invalid = replace(valid, research_audit=audit)
    provider = AsyncMock()
    provider.generate.return_value = invalid
    orchestrator = ConversationOrchestrator(service, None, None, provider, SETTINGS)
    failed = asyncio.run(orchestrator.generate(*scope, turn.turn_id, uuid4()))
    assert failed.status == "FAILED" and failed.error_code == "invalid_output"
    with factory() as session:
        stored = session.get(ConversationTurn, turn.turn_id)
        assert stored.research_report is None and stored.research_audit is None
        assert list(session.scalars(select(ConversationMessage.role))) == ["user"]
    provider.generate.return_value = valid
    completed = asyncio.run(orchestrator.generate(*scope, turn.turn_id, uuid4()))
    assert completed.status == "SUCCEEDED" and completed.attempt_count == 2
    assert service.get_report(*scope, turn.turn_id).notice == valid.research_report["notice"]


def test_research_migration_preserves_legacy_turn_and_refuses_lossy_downgrade(setup):  # noqa: F811
    factory, service, scope, _, _ = setup
    key = uuid4()
    turn = service.create_turn(*scope, key, "legacy conversation")
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.downgrade(config, "20260905_0009")
    command.upgrade(config, "head")
    assert service.create_turn(*scope, key, "legacy conversation") == turn
    with factory() as session:
        stored = session.get(ConversationTurn, turn.turn_id)
        assert stored.intent == "conversation"
        assert stored.research_report is None and stored.research_audit is None
    with factory() as session, pytest.raises(IntegrityError):
        session.execute(update(ConversationTurn).values(research_report={"invalid": True}))
        session.commit()
    research = service.create_conversation(*scope[:3], uuid4())
    service.create_turn(
        *scope[:3], research.conversation_id, uuid4(), "research", "opportunity_research"
    )
    with pytest.raises(DBAPIError, match="Cannot discard persisted opportunity research"):
        command.downgrade(config, "20260905_0009")
    assert service.list_turns(*scope).items[0] == turn
