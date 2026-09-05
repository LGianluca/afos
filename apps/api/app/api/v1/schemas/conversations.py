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
    role: Literal["user"] = "user"
    content: str = Field(min_length=1, max_length=8000)
    created_by_user_id: UUID
    created_at: datetime


class ConversationList(ApplicationModel):
    items: tuple[ConversationRead, ...]
    next_cursor: UUID | None = None


class MessageList(ApplicationModel):
    items: tuple[MessageRead, ...]
    next_cursor: UUID | None = None
