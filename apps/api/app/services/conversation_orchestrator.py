"""Three short authorized UoWs separated by a single external generation attempt."""

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Protocol
from uuid import UUID

from app.services import conversation_grounded_answer
from app.services.conversation_research_context import (
    attach_focused_research,
    attach_saved_research,
    context_audit,
)
from app.services.conversations import ConversationService, ConversationTransaction
from app.services.llm_provider import (
    PROMPT_VERSION,
    GenerationBudget,
    GenerationSettings,
    LLMMessage,
    LLMProvider,
    LLMResult,
    ProviderCancelled,
    ProviderFailure,
    bounded_context,
)
from app.services.opportunity_research import PROMPT as RESEARCH_PROMPT
from app.services.opportunity_research import ResearchReport, validate_jsonb_text
from app.services.projects import (
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectPage,
    ProjectValidationError,
)
from app.services.tenancy import Actor

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3


def _validated_provider_audit(audit: dict | None) -> dict | None:
    if audit is not None:
        try:
            validate_jsonb_text(audit)
            if not isinstance(audit, dict) or len(json.dumps(audit).encode()) > 60000:
                raise ValueError("audit limit")
        except (ValueError, TypeError):
            raise ProviderFailure("invalid_output") from None
    return audit


def _validated_research_result(result: LLMResult) -> ResearchReport:
    try:
        report = ResearchReport.model_validate(result.research_report)
        validate_jsonb_text(result.research_audit)
        if len(json.dumps(result.research_audit).encode()) > 65536:
            raise ValueError("audit limit")
        return report
    except (ValueError, TypeError):
        raise ProviderFailure("invalid_output") from None


@dataclass(frozen=True, slots=True, repr=False)
class TurnRecord:
    turn_id: UUID
    conversation_id: UUID
    input_message_id: UUID
    input_sequence: int
    requested_by_user_id: UUID
    status: str
    created_at: datetime
    updated_at: datetime
    deadline_at: datetime
    attempt_count: int = 0
    error_code: str | None = None
    intent: str = "conversation"
    research_report: dict | None = None
    research_audit: dict | None = None
    research_report_turn_id: UUID | None = None
    research_opportunity_index: int | None = None

    @property
    def report_available(self) -> bool:
        return self.research_report is not None


@dataclass(frozen=True, slots=True, repr=False)
class AttemptRecord:
    attempt_id: UUID
    turn_id: UUID
    conversation_id: UUID
    idempotency_key: UUID
    number: int
    requested_by_user_id: UUID
    claim_token: UUID
    status: str
    created_at: datetime
    deadline_at: datetime
    model: str | None
    prompt_version: str
    context_max_sequence: int
    context_messages: int
    context_characters: int
    max_output_tokens: int
    timeout_seconds: int
    error_code: str | None = None
    resolved_model: str | None = None
    provider_request_id: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    duration_ms: int | None = None
    provider_audit: dict | None = None


class TurnTransaction(ConversationTransaction, Protocol):
    def prior_report(self, conversation_id: UUID, before_sequence: int) -> TurnRecord | None: ...
    def turn_for_message(self, message_id: UUID) -> TurnRecord | None: ...
    def turn(self, conversation_id: UUID, turn_id: UUID) -> TurnRecord | None: ...
    def turns(
        self, conversation_id: UUID, after: UUID | None, limit: int
    ) -> tuple[TurnRecord, ...]: ...
    def put_turn(self, record: TurnRecord) -> None: ...
    def attempt(self, turn_id: UUID, key: UUID) -> AttemptRecord | None: ...
    def current_attempt(self, turn_id: UUID) -> AttemptRecord | None: ...
    def put_attempt(self, record: AttemptRecord) -> None: ...
    def context(
        self, conversation_id: UUID, sequence: int, limit: int
    ) -> tuple[LLMMessage, ...]: ...
    def latest_sequence(self, conversation_id: UUID) -> int: ...
    def expired_turns(self, conversation_id: UUID, now: datetime) -> tuple[TurnRecord, ...]: ...
    def append_assistant(
        self, turn: TurnRecord, attempt: AttemptRecord, content: str, now: datetime
    ) -> None: ...


class ConversationTurnService(ConversationService):
    def create_turn(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        conversation_id: UUID,
        idempotency_key: UUID,
        content: str,
        intent: str = "conversation",
        research_report_turn_id: UUID | None = None,
        research_opportunity_index: int | None = None,
    ) -> TurnRecord:
        self._uuid(idempotency_key)
        self._validate_content(content)
        if intent not in {"conversation", "opportunity_research"}:
            raise ProjectValidationError("invalid intent")
        if research_report_turn_id is not None:
            self._uuid(research_report_turn_id)
            if intent != "conversation":
                raise ProjectValidationError("invalid research focus")
        if research_opportunity_index is not None and (
            research_report_turn_id is None
            or type(research_opportunity_index) is not int
            or not 0 <= research_opportunity_index <= 2
        ):
            raise ProjectValidationError("invalid research focus")
        payload = content if intent == "conversation" else intent + "\x00" + content
        if research_report_turn_id is not None:
            payload += "\x00research-focus-v1\x00" + json.dumps(
                [str(research_report_turn_id), research_opportunity_index]
            )
        fingerprint = sha256(payload.encode()).hexdigest()
        with self._scope(actor, organization_id, workspace_id, write=True) as (tx, now, _):
            self._read_conversation(tx, organization_id, workspace_id, conversation_id, write=True)
            now = self._now()
            self._require_principal(tx, actor, now, lock=True)
            self._recover(tx, conversation_id, now)
            previous = tx.sent_message(conversation_id, actor.user_id, idempotency_key)
            if previous is not None:
                self._same_payload(previous.request_hash, fingerprint)
                turn = tx.turn_for_message(previous.message_id)
                if turn is None:
                    raise ProjectConflictError("resource conflict")
                return turn
            tx.require_no_active_turn(conversation_id)
            if research_report_turn_id is not None:
                self._selected_report(
                    tx, conversation_id, research_report_turn_id,
                    tx.latest_sequence(conversation_id) + 1, research_opportunity_index,
                )
            message = tx.append_message(
                conversation_id,
                self._new_id(),
                actor.user_id,
                idempotency_key,
                content,
                fingerprint,
                now,
            )
            turn = TurnRecord(
                self._new_id(),
                conversation_id,
                message.message_id,
                message.sequence,
                actor.user_id,
                "PENDING",
                now,
                now,
                now + timedelta(seconds=120),
                intent=intent,
                research_report_turn_id=research_report_turn_id,
                research_opportunity_index=research_opportunity_index,
            )
            tx.put_turn(turn)
            return turn

    @staticmethod
    def _selected_report(
        tx: TurnTransaction, conversation_id: UUID, report_turn_id: UUID,
        before_sequence: int, opportunity_index: int | None,
    ) -> TurnRecord:
        # Scope comes from the authorized conversation, never from the client report.
        report_turn = tx.turn(conversation_id, report_turn_id)
        if (
            report_turn is None
            or report_turn.status != "SUCCEEDED"
            or report_turn.intent != "opportunity_research"
            or report_turn.research_report is None
            or report_turn.input_sequence >= before_sequence
        ):
            raise ProjectNotFoundError("resource not found")
        report = ResearchReport.model_validate(report_turn.research_report)
        if opportunity_index is not None and opportunity_index >= len(report.opportunities):
            raise ProjectValidationError("invalid research focus")
        return report_turn

    @staticmethod
    def _recover(tx: TurnTransaction, conversation_id: UUID, now: datetime) -> None:
        for turn in tx.expired_turns(conversation_id, now):
            attempt = tx.current_attempt(turn.turn_id)
            if attempt is not None and attempt.status == "RUNNING":
                tx.put_attempt(replace(attempt, status="FAILED", error_code="expired"))
            tx.put_turn(replace(turn, status="FAILED", error_code="expired", updated_at=now))

    def list_turns(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        conversation_id: UUID,
        *,
        after=None,
        limit=50,
    ) -> ProjectPage[TurnRecord]:
        after, limit = self._page_input(after, limit)
        # A read-authorized request may recover metadata, including on archived projects.
        with self._scope(actor, organization_id, workspace_id, write=False) as (tx, now, _):
            self._read_conversation(tx, organization_id, workspace_id, conversation_id, write=False)
            tx.conversation(organization_id, workspace_id, conversation_id, lock=True)
            now = self._now()
            self._recover(tx, conversation_id, now)
            return self._conversation_page(
                tx.turns(conversation_id, after, limit + 1), limit, "turn_id"
            )

    def claim(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        conversation_id: UUID,
        turn_id: UUID,
        key: UUID,
        settings: GenerationSettings | None,
        research_settings: GenerationSettings | None = None,
        budget_blocked: Callable[[str], bool] | None = None,
    ) -> tuple[TurnRecord, AttemptRecord | None, tuple[LLMMessage, ...]]:
        self._uuid(turn_id)
        self._uuid(key)
        with self._scope(actor, organization_id, workspace_id, write=True) as (tx, now, _):
            self._read_conversation(tx, organization_id, workspace_id, conversation_id, write=True)
            now = self._now()
            self._require_principal(tx, actor, now, lock=True)
            self._recover(tx, conversation_id, now)
            turn = tx.turn(conversation_id, turn_id)
            if turn is None:
                raise ProjectNotFoundError("resource not found")
            if turn.intent == "opportunity_research":
                settings = research_settings
            if tx.attempt(turn_id, key) is not None or turn.status in {"SUCCEEDED", "RUNNING"}:
                return turn, None, ()
            if (
                turn.attempt_count >= MAX_ATTEMPTS
                or tx.latest_sequence(conversation_id) != turn.input_sequence
                or (
                    turn.error_code == "rate_limited"
                    and now < turn.updated_at + timedelta(seconds=30)
                )
            ):
                raise ProjectConflictError("resource conflict")
            tx.require_no_active_turn(conversation_id, except_turn_id=turn_id)
            if budget_blocked is not None and budget_blocked(turn.intent):
                # No attempt starts and no attempt counter is consumed by a local
                # preflight rejection. Historical attempts remain untouched.
                turn = replace(turn, status="FAILED", error_code="budget_exhausted", updated_at=now)
                tx.put_turn(turn)
                return turn, None, ()
            if settings is None:
                unavailable = AttemptRecord(
                    self._new_id(),
                    turn_id,
                    conversation_id,
                    key,
                    turn.attempt_count + 1,
                    actor.user_id,
                    self._new_id(),
                    "FAILED",
                    now,
                    now,
                    None,
                    RESEARCH_PROMPT if turn.intent == "opportunity_research" else PROMPT_VERSION,
                    turn.input_sequence,
                    0,
                    0,
                    0,
                    0,
                    error_code="unavailable",
                    duration_ms=0,
                )
                tx.put_attempt(unavailable)
                turn = replace(
                    turn,
                    status="FAILED",
                    error_code="unavailable",
                    updated_at=now,
                    attempt_count=unavailable.number,
                )
                tx.put_turn(turn)
                return turn, None, ()
            try:
                context = bounded_context(
                    tx.context(conversation_id, turn.input_sequence, settings.context_messages),
                    settings,
                )
                if turn.intent == "conversation" and turn.research_report_turn_id is not None:
                    selected_report = self._selected_report(
                        tx, conversation_id, turn.research_report_turn_id,
                        turn.input_sequence, turn.research_opportunity_index,
                    )
                    context = attach_focused_research(
                        context, selected_report, settings.context_characters,
                        turn.research_opportunity_index,
                    )
                elif turn.intent == "conversation":
                    context = attach_saved_research(
                        context, tx.prior_report(conversation_id, turn.input_sequence),
                        settings.context_characters,
                    )
            except ProviderFailure as error:
                if error.code != "context_limit":
                    raise
                # Like budget preflight: persist the cause within the authorized
                # transaction, without starting or consuming a provider attempt.
                turn = replace(turn, status="FAILED", error_code="context_limit", updated_at=now)
                tx.put_turn(turn)
                return turn, None, ()
            attempt = AttemptRecord(
                self._new_id(),
                turn_id,
                conversation_id,
                key,
                turn.attempt_count + 1,
                actor.user_id,
                self._new_id(),
                "RUNNING",
                now,
                now + timedelta(seconds=settings.deadline_seconds),
                settings.model,
                RESEARCH_PROMPT if turn.intent == "opportunity_research" else PROMPT_VERSION,
                turn.input_sequence,
                len(context),
                sum(len(m.content) + (len(json.dumps(m.saved_research, ensure_ascii=False))
                                     if m.saved_research else 0) for m in context),
                6000 if turn.intent == "opportunity_research" else settings.max_output_tokens,
                settings.orchestration_seconds,
                provider_audit={"saved_research": context_audit(context)}
                if context_audit(context) else None,
            )
            tx.put_attempt(attempt)
            turn = replace(
                turn,
                status="RUNNING",
                attempt_count=attempt.number,
                deadline_at=attempt.deadline_at,
                updated_at=now,
                error_code=None,
            )
            tx.put_turn(turn)
            return turn, attempt, context

    def finalize(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        conversation_id: UUID,
        attempt: AttemptRecord,
        result: LLMResult | None,
        failure: ProviderFailure | None,
        *,
        context: tuple[LLMMessage, ...] = (),
    ) -> TurnRecord:
        with self._scope(actor, organization_id, workspace_id, write=True) as (tx, now, _):
            self._read_conversation(tx, organization_id, workspace_id, conversation_id, write=True)
            now = self._now()
            self._require_principal(tx, actor, now, lock=True)
            self._recover(tx, conversation_id, now)
            turn = tx.turn(conversation_id, attempt.turn_id)
            current = tx.current_attempt(attempt.turn_id)
            if (
                turn is None
                or current is None
                or current.claim_token != attempt.claim_token
                or current.status != "RUNNING"
                or turn.status != "RUNNING"
            ):
                raise ProjectConflictError("resource conflict")
            completed_result = result
            saved = (current.provider_audit or {}).get("saved_research")
            if result is not None and turn.intent == "conversation" and saved is not None:
                # Bind publication to the context recorded at claim, even if an
                # adapter changed its in-memory copy during generation.
                result = replace(result, provider_audit=(result.provider_audit or {})
                                 | {"saved_research": saved})
                try:
                    actual_context = context_audit(context)
                except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
                    actual_context = None
                try:
                    if actual_context != saved:
                        raise ProviderFailure(
                            "invalid_output", result.request_id, audit=result.provider_audit | {
                                "grounded_answer": {
                                    "schema_version": conversation_grounded_answer.VERSION,
                                    "status": "REJECTED", "reason": "answer_context_mismatch",
                                }
                            },
                        )
                    result = conversation_grounded_answer.prepare_grounded_answer(
                        result, context[-1].saved_research,
                    )
                except ProviderFailure as error:
                    failure, result = error, None
            code = failure.code if failure else None
            if result is not None:
                self._validate_content(result.content)
                if turn.intent == "opportunity_research":
                    report = _validated_research_result(result)
                    turn = replace(
                        turn,
                        research_report=report.model_dump(mode="json"),
                        research_audit=result.research_audit,
                    )
                tx.append_assistant(turn, attempt, result.content, now)
            status = "SUCCEEDED" if result is not None else "FAILED"
            tx.put_attempt(
                replace(
                    current,
                    status=status,
                    error_code=code,
                    provider_audit=_validated_provider_audit(
                        result.provider_audit if result else failure.audit
                    ),
                    resolved_model=completed_result.model if completed_result else None,
                    provider_request_id=(
                        completed_result.request_id if completed_result else failure.request_id
                    ),
                    input_tokens=completed_result.input_tokens if completed_result else None,
                    output_tokens=completed_result.output_tokens if completed_result else None,
                    duration_ms=max(0, int((now - attempt.created_at).total_seconds() * 1000)),
                )
            )
            turn = replace(turn, status=status, error_code=code, updated_at=now)
            tx.put_turn(turn)
            return turn

    def get_report(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        conversation_id: UUID,
        turn_id: UUID,
    ) -> ResearchReport:
        with self._scope(actor, organization_id, workspace_id, write=False) as (tx, _, _):
            self._read_conversation(tx, organization_id, workspace_id, conversation_id, write=False)
            turn = tx.turn(conversation_id, turn_id)
            if turn is None or turn.research_report is None:
                raise ProjectNotFoundError("resource not found")
            return ResearchReport.model_validate(turn.research_report)


class ConversationOrchestrator:
    def __init__(
        self,
        service: ConversationTurnService,
        provider: LLMProvider | None,
        settings: GenerationSettings | None,
        research_runner: LLMProvider | None = None,
        research_settings: GenerationSettings | None = None,
        *,
        budget: GenerationBudget | None = None,
    ):
        self.service, self.provider, self.settings = service, provider, settings
        self.research_runner, self.research_settings = research_runner, research_settings
        self.budget = budget

    def budget_blocked(self, intent: str) -> bool:
        return bool(self.budget is not None and self.budget.blocked(intent))

    async def generate(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        conversation_id: UUID,
        turn_id: UUID,
        key: UUID,
    ):
        scope = (actor, organization_id, workspace_id, conversation_id)
        turn, attempt, context = await asyncio.to_thread(
            self.service.claim,
            *scope,
            turn_id,
            key,
            self.settings if self.provider is not None else None,
            self.research_settings if self.research_runner is not None else None,
            self.budget_blocked,
        )
        if attempt is None:
            return turn
        logger.info(
            "conversation_attempt_started",
            extra={
                "turn_id": str(turn_id),
                "attempt_id": str(attempt.attempt_id),
                "model": attempt.model,
                "status": "RUNNING",
            },
        )
        result, failure = None, None
        try:
            async with asyncio.timeout(attempt.timeout_seconds) as deadline:
                runner = (
                    self.research_runner if turn.intent == "opportunity_research" else self.provider
                )
                result = await runner.generate(context)
            if deadline.expired():
                # A provider must not publish a late result by swallowing cancellation.
                raise TimeoutError
            self.service._validate_content(result.content)
            _validated_provider_audit(result.provider_audit)
            if turn.intent == "opportunity_research":
                _validated_research_result(result)
        except ProviderFailure as error:
            failure = error
        except TimeoutError as error:
            # asyncio.timeout retains its cancellation as the cause. Preserve the
            # adapter's bounded metadata without suppressing unrelated cancellation.
            audit = (
                {**error.__cause__.audit, "error_code": "timeout"}
                if isinstance(error.__cause__, ProviderCancelled) else None
            )
            failure = ProviderFailure(
                "timeout", audit.get("request_id") if audit else None, audit=audit,
            )
        except Exception:
            failure = ProviderFailure("provider_error")
        saved_audit = context_audit(context)
        if saved_audit:
            if failure is not None:
                failure.audit = (failure.audit or {}) | {"saved_research": saved_audit}
            elif result is not None:
                result = replace(result, provider_audit=(result.provider_audit or {})
                                 | {"saved_research": saved_audit})
        if failure is not None:
            try:
                _validated_provider_audit(failure.audit)
            except ProviderFailure:
                failure = ProviderFailure("invalid_output")
            result = None
        final_status = "NOT_PUBLISHED"
        try:
            finalized = await asyncio.to_thread(
                self.service.finalize, *scope, attempt, result, failure, context=context,
            )
            final_status = finalized.status
            return finalized
        finally:
            logger.info(
                "conversation_attempt_finished",
                extra={
                    "turn_id": str(turn_id),
                    "attempt_id": str(attempt.attempt_id),
                    "model": attempt.model,
                    "status": final_status,
                    "duration_ms": max(
                        0, int((self.service._now() - attempt.created_at).total_seconds() * 1000)
                    ),
                    "input_tokens": result.input_tokens if result else None,
                    "output_tokens": result.output_tokens if result else None,
                    "provider_request_id": result.request_id if result else failure.request_id,
                },
            )
