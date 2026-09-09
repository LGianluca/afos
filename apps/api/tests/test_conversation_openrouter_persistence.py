"""Real PostgreSQL and HTTP-simulated provider across the existing authorized boundary."""

import asyncio
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from test_conversation_generation import setup  # noqa: F401
from test_conversation_openrouter import completion, reply, wire  # noqa: F401
from test_conversation_persistence import database  # noqa: F401
from test_conversation_research import MESSAGE, comparison, profile, source

from alembic import command
from app.adapters.openrouter import INITIAL_MODEL, PAID_MODEL, OpenRouterLLMProvider
from app.api.lib.runtime_state import CONVERSATION_RUNTIME_STATE_KEY
from app.api.v1.schemas.conversations import TurnRead
from app.core.security import session_token_digest
from app.db.models.conversations import ConversationMessage, ConversationTurnAttempt
from app.db.models.user_session import UserSession
from app.main import create_configured_app
from app.services.authentication import AuthenticationRequiredError
from app.services.conversation_orchestrator import ConversationOrchestrator
from app.services.llm_provider import GenerationSettings
from app.services.projects import ProjectConflictError, ProjectNotFoundError


def test_full_saved_context_http_preflight_and_manual_retry(setup, wire):  # noqa: F811
    from test_conversation_research import runner

    from app.services.llm_provider import ProviderFailure

    factory, service, scope, _, _ = setup
    calls, replies = wire
    research = runner()
    first = service.create_turn(*scope, uuid4(), MESSAGE.content, "opportunity_research")
    p, meta = research.provider.profile.return_value
    research.provider.profile.return_value = (p.model_copy(update={"facts": [
        f.model_copy(update={"message_id": str(first.input_message_id)}) for f in p.facts
    ]}), meta)
    research.provider.compare.side_effect = ProviderFailure("invalid_output")
    settings = GenerationSettings(PAID_MODEL)
    asyncio.run(ConversationOrchestrator(
        service, None, None, research, settings,
    ).generate(*scope, first.turn_id, uuid4()))
    report = service.get_report(*scope, first.turn_id)
    assert report.status == "PARTIAL" and report.sources
    token = "synthetic-context-limit-session-00000000000000000000"
    with factory() as session:
        session.execute(update(UserSession).where(
            UserSession.session_id == scope[0].session_id,
        ).values(token_digest=session_token_digest(token)))
        session.commit()
    app = create_configured_app({
        "AFOS_RUNTIME_PROFILE": "research",
        "AFOS_DATABASE_URL": os.environ["AFOS_TEST_DATABASE_URL"],
        "AFOS_SESSION_COOKIE_SECURE": "false",
        "AFOS_LLM_PROVIDER": "openrouter", "AFOS_LLM_MODEL": PAID_MODEL,
        "OPENROUTER_API_KEY": "synthetic-openrouter-key",
        "AFOS_LLM_CONTEXT_CHARACTERS": "8000",
        "AFOS_OPENROUTER_SMOKE_BUDGET": "5-posts-1-search",
    })
    with TestClient(app) as http:
        http.cookies.set("afos_session", token)
        path = f"/v1/organizations/{scope[1]}/workspaces/{scope[2]}/conversations/{scope[3]}"
        payload = {"content": "x" * 8000, "intent": "conversation",
                   "idempotency_key": str(uuid4())}
        created = http.post(path + "/turns", json=payload)
        assert created.status_code == 201
        tid = created.json()["turn_id"]
        attempts_path = path + f"/turns/{tid}/attempts"
        messages = http.get(path + "/messages").json()
        runtime = getattr(app.state, CONVERSATION_RUNTIME_STATE_KEY)
        budget = runtime.orchestrator.budget
        balance = (budget.requests, budget.searches)
        key = str(uuid4())
        with patch.object(budget, "consume", wraps=budget.consume) as reserve:
            # Initial generation, replay, and a new manual retry share the preflight.
            for attempt_key in (key, key, str(uuid4())):
                response = http.post(attempts_path, json={"idempotency_key": attempt_key})
                assert response.status_code == 200, response.json()
                failed = response.json()
                assert (failed["status"], failed["error_code"], failed["attempt_count"]) == (
                    "FAILED", "context_limit", 0,
                )
                assert failed["turn_id"] == tid
                reloaded = http.get(path + "/turns").json()["items"][0]
                assert TurnRead.model_validate(reloaded, strict=False) == (
                    TurnRead.model_validate(failed, strict=False)
                )
            reserve.assert_not_called()
        assert not calls and not replies
        assert (budget.requests, budget.searches) == balance
        assert http.get(path + "/messages").json() == messages
        assert service.get_report(*scope, first.turn_id) == report
        with factory() as session:
            assert session.scalar(select(ConversationTurnAttempt.attempt_id).where(
                ConversationTurnAttempt.turn_id == UUID(tid),
            )) is None
        assert http.post(path + "/turns", json=payload).json()["turn_id"] == tid
        # A separately configured larger context permits the same turn's manual retry.
        runtime.orchestrator.settings = replace(runtime.orchestrator.settings,
                                                context_characters=24000)
        replies.append(reply(completion()))
        done = http.post(attempts_path, json={"idempotency_key": str(uuid4())})
        assert done.status_code == 200 and done.json()["status"] == "SUCCEEDED", done.json()
        assert done.json()["attempt_count"] == 1
        assert len(calls) == 1 and budget.requests == balance[0] - 1
        assert budget.searches == balance[1]
        saved = http.get(path + "/messages").json()
        assert len(saved["items"]) == len(messages["items"]) + 1
        assert saved["items"][:-1] == messages["items"]
        assert http.get(path + "/messages").json() == saved
        reloaded = http.get(path + "/turns").json()["items"][0]
        assert TurnRead.model_validate(reloaded, strict=False) == (
            TurnRead.model_validate(done.json(), strict=False)
        )
        assert service.get_report(*scope, first.turn_id) == report
        assert len(calls) == 1


@pytest.mark.parametrize("selected_model", [INITIAL_MODEL, PAID_MODEL])
@pytest.mark.parametrize("research_seconds", [45, 330])
def test_configured_app_chat_clarification_research_reload_and_private_audit(  # noqa: F811
    setup, wire, selected_model, research_seconds,  # noqa: F811
):
    factory, service, scope, _, actors = setup
    calls, replies = wire
    token = "synthetic-openrouter-login-session-000000000000000000"
    with factory() as session:
        session.execute(
            update(UserSession)
            .where(UserSession.session_id == scope[0].session_id)
            .values(token_digest=session_token_digest(token))
        )
        session.commit()
    app = create_configured_app(
        {
            "AFOS_RUNTIME_PROFILE": "research",
            "AFOS_DATABASE_URL": os.environ["AFOS_TEST_DATABASE_URL"],
            "AFOS_SESSION_COOKIE_SECURE": "false",
            "AFOS_LLM_PROVIDER": "openrouter",
            "AFOS_LLM_MODEL": selected_model,
            "AFOS_RESEARCH_PROVIDER": "openrouter",
            "AFOS_RESEARCH_MODEL": selected_model,
            "OPENROUTER_API_KEY": "synthetic-openrouter-key",
            "AFOS_OPENROUTER_WEB_SEARCH": "exa",
            "AFOS_RESEARCH_TOOL_CALLS": "1",
            "AFOS_RESEARCH_TIMEOUT_SECONDS": str(research_seconds),
            "AFOS_RESEARCH_PROVIDER_TIMEOUT_SECONDS": "100" if research_seconds == 330 else "45",
            "AFOS_RESEARCH_ORCHESTRATION_TIMEOUT_SECONDS": (
                "340" if research_seconds == 330 else "45"
            ),
            "AFOS_RESEARCH_ATTEMPT_DEADLINE_SECONDS": (
                "355" if research_seconds == 330 else "55"
            ),
            "AFOS_OPENROUTER_SMOKE_BUDGET": "5-posts-1-search",
            "AFOS_OPENROUTER_STRUCTURED_OUTPUT": "json_schema",
        }
    )

    def response_without_transaction(data):
        def respond(request):
            with factory() as session:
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
            return reply(data)

        return respond

    with TestClient(app) as http:
        assert http.get("/ready").status_code == 200
        assert http.post("/v1/pre-eligibility/dossiers", json={}).status_code == 503
        assert http.post("/v2/pre-eligibility/dossiers", json={}).status_code == 503
        http.cookies.set("afos_session", token)
        path = f"/v1/organizations/{scope[1]}/workspaces/{scope[2]}/conversations/{scope[3]}"

        def turn(content, intent):
            response = http.post(
                path + "/turns",
                json={
                    "content": content,
                    "intent": intent,
                    "idempotency_key": str(uuid4()),
                },
            )
            assert response.status_code == 201
            return response.json()["turn_id"]

        def generate(tid):
            response = http.post(
                path + f"/turns/{tid}/attempts", json={"idempotency_key": str(uuid4())}
            )
            assert response.status_code == 200
            assert response.json()["status"] == "SUCCEEDED", response.json()["error_code"]
            assert "provider_audit" not in response.json()
            return response

        chat = turn("Quali dati servono per una ricerca?", "conversation")
        replies.append(response_without_transaction(completion(usage=False)))
        generate(chat)
        missing = turn("Cerco bandi", "opportunity_research")
        replies.append(response_without_transaction(completion('{"facts":[]}')))
        generate(missing)
        assert http.get(path + f"/turns/{missing}/report").json()["status"] == "NEEDS_INFORMATION"
        research = turn(MESSAGE.content, "opportunity_research")
        message_id = str(service.list_messages(*scope).items[-1].message_id)
        p = profile().model_copy(
            update={
                "facts": [f.model_copy(update={"message_id": message_id}) for f in profile().facts],
            }
        )
        annotations = [
            {
                "type": "url_citation",
                "url_citation": {
                    "url": source().requested_url,
                    "content": "Not evidence until the reader acquires it",
                },
            }
        ]
        replies.extend(
            [
                response_without_transaction(completion(p.model_dump_json())),
                response_without_transaction(
                    completion("piste", searches=1, annotations=annotations)
                ),
                response_without_transaction(completion(comparison().model_dump_json())),
            ]
        )
        runtime = getattr(app.state, CONVERSATION_RUNTIME_STATE_KEY)
        runtime.orchestrator.research_runner.reader = AsyncMock()
        runtime.orchestrator.research_runner.reader.read.return_value = source()
        generate(research)
        report = http.get(path + f"/turns/{research}/report")
        assert report.status_code == 200 and report.json()["sources"][0]["status"] == "READ"
        assert report.headers["cache-control"] == "no-store"
        assert http.get(path + f"/turns/{research}/report").json() == report.json()
        generate(research)  # Replay SUCCEEDED: no sixth provider request.
        assert len(calls) == 5 and not replies
        assert len(service.list_messages(*scope).items) == 6
        with pytest.raises(ProjectNotFoundError):
            service.get_report(actors[3], *scope[1:], UUID(research))
        extra = turn("Oltre il budget", "conversation")
        budget = runtime.orchestrator.budget
        remaining = (budget.requests, budget.searches)
        with patch.object(budget, "consume", wraps=budget.consume) as reserve:
            denied = http.post(
                path + f"/turns/{extra}/attempts", json={"idempotency_key": str(uuid4())},
            )
        reserve.assert_not_called()
        assert (budget.requests, budget.searches) == remaining
        assert denied.status_code == 200 and denied.json()["status"] == "FAILED"
        assert denied.json()["error_code"] == "budget_exhausted"
        assert denied.json()["attempt_count"] == 0
        with factory() as session:
            assert session.scalar(
                select(ConversationTurnAttempt.attempt_id).where(
                    ConversationTurnAttempt.turn_id == UUID(extra)
                )
            ) is None
        assert len(calls) == 5
        http.cookies.clear()
        assert http.get(path + f"/turns/{research}/report").status_code == 401
    with factory() as session:
        audits = list(
            session.scalars(
                select(ConversationTurnAttempt.provider_audit).order_by(
                    ConversationTurnAttempt.created_at
                )
            )
        )
        assert audits[0]["requested_model"] == selected_model
        assert (
            audits[0]["cost_usd"] is None and audits[0]["upstream_provider"] == "SyntheticEndpoint"
        )
        assert len(audits) == 3
        events = audits[-1]["calls"]
        assert [event["phase"] for event in events] == [
            "profile", "discovery", "source_acquisition", "comparison",
        ]
        provider_calls = [event for event in events if event["phase"] != "source_acquisition"]
        assert len(provider_calls) == 3
        assert sum(event["http_requests"] for event in provider_calls) == 3
        assert provider_calls[1]["web_search_requests"] == 1
        reader = events[2]
        assert reader["duration_ms"] >= 0
        assert reader == {
            "phase": "source_acquisition", "source_index": 0,
            "source_status": "READ", "http_status": source().http_status,
            "duration_ms": reader["duration_ms"],
            "text_characters": sum(len(p.text) for p in source().passages),
            "retained_text_characters": sum(len(p.text) for p in source().passages),
        }


def test_invalid_output_persists_usage_and_retry_does_not_duplicate_message(setup, wire):  # noqa: F811
    factory, service, scope, _, _ = setup
    calls, replies = wire
    settings = GenerationSettings(INITIAL_MODEL)
    provider = OpenRouterLLMProvider("synthetic-openrouter-key", settings)
    orchestrator = ConversationOrchestrator(service, provider, settings)
    turn = service.create_turn(*scope, uuid4(), "Domanda sintetica")
    data = completion()
    data["choices"][0]["finish_reason"] = "length"
    replies.append(reply(data))
    key = uuid4()
    failed = asyncio.run(orchestrator.generate(*scope, turn.turn_id, key))
    assert failed.status == "FAILED" and failed.error_code == "incomplete_output"
    with factory() as session:
        audit = session.scalar(select(ConversationTurnAttempt.provider_audit))
        assert audit["output_tokens"] == 3 and audit["cost_usd"] == "0.000000"
    asyncio.run(orchestrator.generate(*scope, turn.turn_id, key))
    assert len(calls) == 1
    replies.append(reply(completion()))
    assert asyncio.run(orchestrator.generate(*scope, turn.turn_id, uuid4())).status == "SUCCEEDED"
    assert len(calls) == 2 and len(service.list_messages(*scope).items) == 2


@pytest.mark.parametrize("change", ["revocation", "expiry"])
def test_openrouter_late_result_cannot_publish(setup, wire, change):  # noqa: F811
    factory, service, scope, _, _ = setup
    _, replies = wire
    settings = GenerationSettings(INITIAL_MODEL)
    provider = OpenRouterLLMProvider("synthetic-openrouter-key", settings)
    turn = service.create_turn(*scope, uuid4(), "Domanda sintetica")
    _, attempt, context = service.claim(*scope, turn.turn_id, uuid4(), settings)
    replies.append(reply(completion()))
    result = asyncio.run(provider.generate(context))
    if change == "revocation":
        with factory() as session:
            session.execute(
                update(UserSession)
                .where(UserSession.session_id == scope[0].session_id)
                .values(revoked_at=datetime.now(UTC))
            )
            session.commit()
    else:
        service._clock = lambda: attempt.deadline_at + timedelta(seconds=1)
    with pytest.raises(
        AuthenticationRequiredError if change == "revocation" else ProjectConflictError
    ):
        service.finalize(*scope, attempt, result, None)
    with factory() as session:
        assert session.scalar(select(ConversationTurnAttempt.provider_audit)) is None
        assert list(session.scalars(select(ConversationMessage.role))) == ["user"]


def test_provider_audit_migration_preserves_legacy_and_refuses_loss(setup):  # noqa: F811
    factory, service, scope, _, _ = setup
    turn = service.create_turn(*scope, uuid4(), "legacy")
    _, attempt, _ = service.claim(*scope, turn.turn_id, uuid4(), GenerationSettings("legacy-model"))
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.downgrade(config, "20260907_0010")
    command.upgrade(config, "head")
    with factory() as session:
        row = session.get(ConversationTurnAttempt, attempt.attempt_id)
        assert row.model == "legacy-model" and row.provider_audit is None
    for invalid in [["not an object"], {"data": "x" * 66000}]:
        with factory() as session, pytest.raises(IntegrityError):
            session.execute(update(ConversationTurnAttempt).values(provider_audit=invalid))
            session.commit()
    with factory() as session:
        session.execute(update(ConversationTurnAttempt).values(provider_audit={"cost_usd": None}))
        session.commit()
    with pytest.raises(DBAPIError, match="Cannot discard provider audit"):
        command.downgrade(config, "20260907_0010")


def test_429_diagnostics_persist_without_duplicate_message_or_budget_refund(setup, wire):  # noqa: F811
    from app.adapters.openrouter import OpenRouterCallBudget
    factory, service, scope, _, _ = setup
    calls, replies = wire
    budget = OpenRouterCallBudget(5, 1)
    settings = GenerationSettings(PAID_MODEL)
    provider = OpenRouterLLMProvider("synthetic-openrouter-key", settings, budget=budget)
    orchestrator = ConversationOrchestrator(service, provider, settings)
    message_key, attempt_key = uuid4(), uuid4()
    turn = service.create_turn(*scope, message_key, "Domanda sintetica")
    response = reply({"error": {"code": 429, "message": "private error", "metadata": {
        "provider_name": "DeepInfra", "provider_code": 429, "raw": "private raw"}}}, 429)
    response.headers["retry-after"] = "60"
    replies.append(response)
    failed = asyncio.run(orchestrator.generate(*scope, turn.turn_id, attempt_key))
    assert failed.status == "FAILED" and failed.error_code == "rate_limited"
    assert failed.turn_id == turn.turn_id and failed.input_message_id == turn.input_message_id
    assert failed.attempt_count == 1
    with factory() as session:
        row = session.scalar(select(ConversationTurnAttempt))
        assert row.provider_audit["retry_after"] == "60"
        assert row.provider_audit["http_status"] == 429
        assert row.provider_audit["provider_error_code"] == 429
        assert row.provider_audit["upstream_provider"] == "DeepInfra"
        assert row.provider_request_id == "req_123"
        assert "private" not in str(row.provider_audit)
    assert service.create_turn(*scope, message_key, "Domanda sintetica").turn_id == turn.turn_id
    assert asyncio.run(orchestrator.generate(*scope, turn.turn_id, attempt_key)) == failed
    assert service.list_turns(*scope).items[0] == failed
    with pytest.raises(ProjectConflictError):
        asyncio.run(orchestrator.generate(*scope, turn.turn_id, uuid4()))
    assert len(calls) == 1 and len(service.list_messages(*scope).items) == 1
    assert (budget.requests, budget.searches) == (4, 1)
