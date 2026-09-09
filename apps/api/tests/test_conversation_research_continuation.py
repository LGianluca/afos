"""Synthetic multi-turn clarification replay; no credentials or external transport."""

import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

from app.services.llm_provider import LLMMessage
from app.services.opportunity_research import Profile, ProfileFact, ResearchLimits, ResearchRunner
from app.services.research_drafting import ResearchDrafting


def test_clarification_reply_and_further_clarification_reuse_ordered_user_context():
    first = LLMMessage("user", "Microimpresa: cerco contributi per digitalizzazione.", str(uuid4()))
    reply = LLMMessage(
        "user", "Sede legale Torino; operativa Cuneo. Attivita software; investimento AI.",
        str(uuid4()),
    )
    clarification = LLMMessage("user", "Investimento nella sede di Cuneo.", str(uuid4()))
    payloads = []

    def fact(field, value, message, nature="USER_DECLARED"):
        return ProfileFact(field=field, value=value, nature=nature,
                           message_id=message.message_id, quote=message.content)

    class Provider(ResearchDrafting):
        model = "offline-test"
        discover = AsyncMock(return_value=([], {"phase": "discovery"}))

        async def _structured(self, schema, instructions, payload):
            # Use the production profile serializer; synthetic extraction only.
            assert schema is Profile
            payloads.append(payload)
            facts = [fact("size", "Microimpresa", first)]
            if len(payload) >= 2:
                facts.extend([
                    fact("activity", "software", reply),
                    fact("investment", "AI", reply),
                    # Two company locations do not declare the investment site.
                    fact("territory", "Cuneo", reply, "INFERRED"),
                ])
            if len(payload) == 3:
                facts = [f for f in facts if f.field != "territory"]
                facts.append(fact("territory", "Cuneo", clarification))
            return Profile(facts=facts), {"phase": "profile"}

    provider, reader = Provider(), AsyncMock()
    runner = ResearchRunner(provider, reader, ResearchLimits())
    initial = asyncio.run(runner.generate((first,)))
    assert initial.research_report["status"] == "NEEDS_INFORMATION"
    assert len(initial.research_report["missing_information"]) == 3
    assistant = LLMMessage("assistant", initial.content, str(uuid4()))
    context = (first, assistant, reply)
    second = asyncio.run(runner.generate(context))
    assert second.research_report["status"] == "NEEDS_INFORMATION"
    assert len(second.research_report["missing_information"]) == 1
    assert "sede" in second.content
    assert {f["field"] for f in second.research_report["profile"]["facts"]} == {
        "territory", "activity", "investment", "size",
    }
    provider.discover.assert_not_awaited()
    context += (LLMMessage("assistant", second.content, str(uuid4())), clarification)
    final = asyncio.run(runner.generate(context))
    assert final.research_report["status"] == "COMPLETED"
    assert not final.research_report["missing_information"]
    provider.discover.assert_awaited_once()
    reader.read.assert_not_awaited()
    for count, payload in enumerate(payloads, start=1):
        assert payload == [
            {"message_id": m.message_id, "text": m.content}
            for m in (first, reply, clarification)[:count]
        ]
