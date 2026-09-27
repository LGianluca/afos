"""Version-owned conversation DTOs; clients can only submit user content."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.models.pre_eligibility import ApplicationModel


class CreateConversationRequest(ApplicationModel):
    idempotency_key: UUID
    project_id: UUID | None = None


class SaveUserMessageRequest(ApplicationModel):
    idempotency_key: UUID
    content: str = Field(min_length=1, max_length=8000)


class CreateTurnRequest(SaveUserMessageRequest):
    intent: Literal["conversation", "opportunity_research"] = "conversation"
    research_report_turn_id: UUID | None = None
    research_opportunity_index: int | None = Field(default=None, strict=True, ge=0, le=2)


class ConversationRead(ApplicationModel):
    conversation_id: UUID
    organization_id: UUID
    workspace_id: UUID
    project_id: UUID
    created_by_user_id: UUID
    created_at: datetime


class MessageRead(ApplicationModel):
    message_id: UUID
    conversation_id: UUID
    sequence: int = Field(ge=1)
    role: Literal["user", "assistant", "tool"] = "user"
    content: str = Field(min_length=1, max_length=8000)
    created_by_user_id: UUID | None
    created_at: datetime


class ConversationList(ApplicationModel):
    items: tuple[ConversationRead, ...]
    next_cursor: UUID | None = None


class MessageList(ApplicationModel):
    items: tuple[MessageRead, ...]
    next_cursor: UUID | None = None


class AttemptRequest(ApplicationModel):
    idempotency_key: UUID


class TurnRead(ApplicationModel):
    intent: Literal["conversation", "opportunity_research"] = "conversation"
    report_available: bool = False
    research_report_turn_id: UUID | None = None
    research_opportunity_index: int | None = Field(default=None, ge=0, le=2)
    turn_id: UUID
    conversation_id: UUID
    input_message_id: UUID
    input_sequence: int
    status: Literal["PENDING", "RUNNING", "SUCCEEDED", "FAILED"]
    created_at: datetime
    updated_at: datetime
    deadline_at: datetime
    attempt_count: int
    error_code: (
        Literal[
            "expired",
            "unavailable",
            "timeout",
            "rate_limited",
            "provider_error",
            "invalid_output",
            "incomplete_output",
            "context_limit",
            "budget_exhausted",
        ]
        | None
    ) = None


class TurnList(ApplicationModel):
    items: tuple[TurnRead, ...]
    next_cursor: UUID | None = None
    generation_available: bool
    research_available: bool = False
    generation_blocked_by_budget: bool = False
    research_blocked_by_budget: bool = False
