"""Three short authorized UoWs separated by a single external generation attempt."""

import asyncio
import logging
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Protocol
from uuid import UUID

from app.services.conversations import ConversationService, ConversationTransaction
from app.services.llm_provider import (
    PROMPT_VERSION,
    GenerationSettings,
    LLMMessage,
    LLMProvider,
    LLMResult,
    ProviderFailure,
    bounded_context,
)
from app.services.projects import ProjectConflictError, ProjectNotFoundError, ProjectPage
from app.services.tenancy import Actor

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3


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


class TurnTransaction(ConversationTransaction, Protocol):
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
    ) -> TurnRecord:
        self._uuid(idempotency_key)
        self._validate_content(content)
        fingerprint = sha256(content.encode()).hexdigest()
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
            )
            tx.put_turn(turn)
            return turn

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
                    PROMPT_VERSION,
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
            context = bounded_context(
                tx.context(conversation_id, turn.input_sequence, settings.context_messages),
                settings,
            )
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
                PROMPT_VERSION,
                turn.input_sequence,
                len(context),
                sum(len(m.content) for m in context),
                settings.max_output_tokens,
                settings.timeout_seconds,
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
            code = failure.code if failure else None
            if result is not None:
                self._validate_content(result.content)
                tx.append_assistant(turn, attempt, result.content, now)
            status = "SUCCEEDED" if result is not None else "FAILED"
            tx.put_attempt(
                replace(
                    current,
                    status=status,
                    error_code=code,
                    resolved_model=result.model if result else None,
                    provider_request_id=result.request_id if result else failure.request_id,
                    input_tokens=result.input_tokens if result else None,
                    output_tokens=result.output_tokens if result else None,
                    duration_ms=max(0, int((now - attempt.created_at).total_seconds() * 1000)),
                )
            )
            turn = replace(turn, status=status, error_code=code, updated_at=now)
            tx.put_turn(turn)
            return turn


class ConversationOrchestrator:
    def __init__(
        self,
        service: ConversationTurnService,
        provider: LLMProvider | None,
        settings: GenerationSettings | None,
    ):
        self.service, self.provider, self.settings = service, provider, settings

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
            async with asyncio.timeout(attempt.timeout_seconds):
                result = await self.provider.generate(context)
            self.service._validate_content(result.content)
        except ProviderFailure as error:
            failure = error
        except TimeoutError:
            failure = ProviderFailure("timeout")
        except Exception:
            failure = ProviderFailure("provider_error")
        if failure is not None:
            result = None
        final_status = "NOT_PUBLISHED"
        try:
            finalized = await asyncio.to_thread(
                self.service.finalize, *scope, attempt, result, failure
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
