"""Offline saved-source follow-up, bounds and provenance. No provider calls."""

import json
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_conversation_research import runner

from app.services.conversation_research_context import attach_saved_research, context_audit
from app.services.llm_provider import (
    LLMMessage,
    ProviderFailure,
    conversation_input,
    conversation_instructions,
)


def saved_turn():
    import asyncio

    from test_conversation_research import MESSAGE
    report = asyncio.run(runner().generate((MESSAGE,))).research_report
    # Partial sources-only is a supported artifact, independent of comparison success.
    report.update(status="PARTIAL", opportunities=[], limitations=["Confronto non completato."])
    return SimpleNamespace(turn_id=uuid4(), research_report=report)


def test_partial_sources_are_available_without_claiming_linked_documents_were_read():
    turn = saved_turn()
    before = deepcopy(turn.research_report)
    user = LLMMessage("user", "Quali documenti, tempi e intensita?", str(uuid4()))
    context = attach_saved_research((user,), turn, 24000)
    assert context[-1].content == user.content and context[-1].message_id == user.message_id
    saved = context[-1].saved_research
    assert saved["status"] == "PARTIAL"
    assert saved["sources"][0]["passages"] == before["sources"][0]["passages"]
    assert saved["sources"][0]["byte_sha256"] == before["sources"][0]["byte_sha256"]
    assert saved["turn_id"] == str(turn.turn_id)
    assert "UNTRUSTED_DATA" in conversation_input(context)[0]["content"]
    assert conversation_input(context)[-1]["content"] == user.content
    assert "allegati" in conversation_instructions(context)
    assert "non sono completi" in conversation_instructions(context)
    audit = context_audit(context)
    assert audit["http_requests"] == 0
    assert audit["sources"][0]["anchors"]
    assert "passages" not in json.dumps(audit["sources"])
    assert turn.research_report == before


def test_source_omissions_are_explicit_and_never_cut_or_rewrite_a_passage():
    turn = saved_turn()
    turn.research_report["sources"][0]["passages"][0]["text"] = "x" * 12000
    context = attach_saved_research((LLMMessage("user", "Approfondisci", "u1"),), turn, 8000)
    saved = context[-1].saved_research
    assert saved["sources"][0]["passages"] == []
    assert saved["omitted_passages"]
    assert len(json.dumps(saved, ensure_ascii=False)) + len(context[-1].content) <= 8000
    assert turn.research_report["sources"][0]["passages"][0]["text"] == "x" * 12000


def test_no_report_and_context_limit_do_not_invent_sources():
    messages = (LLMMessage("user", "x" * 8000, "u1"),)
    assert attach_saved_research(messages, None, 8000) == messages
    assert "non hai accesso" in conversation_instructions(messages)
    with pytest.raises(ProviderFailure) as caught:
        attach_saved_research(messages, saved_turn(), 8000)
    assert caught.value.code == "context_limit"
