"""Conversation storage; content is untrusted data, never an instruction."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "workspace_id", "project_id"],
            ["projects.organization_id", "projects.workspace_id", "projects.project_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "organization_id",
            "workspace_id",
            "created_by_user_id",
            "idempotency_key",
            name="uq_conversations_creation_key",
        ),
        CheckConstraint("next_sequence > 0", name="positive_sequence"),
        CheckConstraint("request_hash ~ '^[0-9a-f]{64}$'", name="request_hash"),
    )
    conversation_id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID] = mapped_column()
    workspace_id: Mapped[UUID] = mapped_column()
    project_id: Mapped[UUID] = mapped_column(index=True)
    created_by_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT")
    )
    idempotency_key: Mapped[UUID] = mapped_column()
    request_hash: Mapped[str] = mapped_column(String(64))
    next_sequence: Mapped[int] = mapped_column(BigInteger, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"
    __table_args__ = (
        UniqueConstraint("conversation_id", "sequence", name="uq_conversation_messages_sequence"),
        UniqueConstraint(
            "conversation_id",
            "created_by_user_id",
            "idempotency_key",
            name="uq_conversation_messages_send_key",
        ),
        CheckConstraint("sequence > 0", name="positive_sequence"),
        UniqueConstraint("conversation_id", "message_id", name="uq_message_scope"),
        ForeignKeyConstraint(
            ["conversation_id", "turn_id", "attempt_id"],
            [
                "conversation_turn_attempts.conversation_id",
                "conversation_turn_attempts.turn_id",
                "conversation_turn_attempts.attempt_id",
            ],
            name="fk_message_attempt_scope",
            use_alter=True,
        ),
        Index(
            "uq_assistant_turn", "turn_id", unique=True, postgresql_where=text("role = 'assistant'")
        ),
        CheckConstraint(
            "(role = 'user' AND created_by_user_id IS NOT NULL AND turn_id IS NULL "
            "AND attempt_id IS NULL AND producer IS NULL) OR "
            "(role IN ('assistant', 'tool') AND created_by_user_id IS NULL "
            "AND turn_id IS NOT NULL AND attempt_id IS NOT NULL "
            "AND producer IS NOT NULL AND producer = 'afos-orchestrator-v0')",
            name="role_provenance",
        ),
        CheckConstraint("char_length(content) BETWEEN 1 AND 8000", name="content_length"),
        CheckConstraint("octet_length(content) <= 32000", name="content_bytes"),
        CheckConstraint("request_hash ~ '^[0-9a-f]{64}$'", name="request_hash"),
    )
    message_id: Mapped[UUID] = mapped_column(primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.conversation_id", ondelete="CASCADE")
    )
    sequence: Mapped[int] = mapped_column(BigInteger)
    role: Mapped[str] = mapped_column(String(16), default="user")
    content: Mapped[str] = mapped_column(String(8000))
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT")
    )
    idempotency_key: Mapped[UUID] = mapped_column()
    request_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    turn_id: Mapped[UUID | None] = mapped_column()
    attempt_id: Mapped[UUID | None] = mapped_column()
    producer: Mapped[str | None] = mapped_column(String(64))


class ConversationTurn(Base):
    __tablename__ = "conversation_turns"
    __table_args__ = (
        ForeignKeyConstraint(
            ["conversation_id", "input_message_id"],
            ["conversation_messages.conversation_id", "conversation_messages.message_id"],
        ),
        UniqueConstraint("input_message_id", name="uq_turn_input"),
        UniqueConstraint("conversation_id", "turn_id", name="uq_turn_scope"),
        ForeignKeyConstraint(
            ["conversation_id", "research_report_turn_id"],
            ["conversation_turns.conversation_id", "conversation_turns.turn_id"],
            name="fk_turn_research_focus_scope",
        ),
        CheckConstraint(
            "(research_report_turn_id IS NULL AND research_opportunity_index IS NULL) OR "
            "(intent = 'conversation' AND research_report_turn_id IS NOT NULL "
            "AND research_report_turn_id <> turn_id AND (research_opportunity_index IS NULL "
            "OR research_opportunity_index BETWEEN 0 AND 2))",
            name="research_focus",
        ),
        Index(
            "uq_active_conversation_turn",
            "conversation_id",
            unique=True,
            postgresql_where=text("status IN ('PENDING', 'RUNNING')"),
        ),
        CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'SUCCEEDED', 'FAILED')", name="turn_status"
        ),
        CheckConstraint("attempt_count BETWEEN 0 AND 3", name="attempt_count"),
        CheckConstraint("input_sequence > 0", name="input_sequence"),
        CheckConstraint("intent IN ('conversation', 'opportunity_research')", name="turn_intent"),
        CheckConstraint(
            "research_audit IS NULL OR octet_length(research_audit::text) <= 65536",
            name="research_audit_bound",
        ),
        CheckConstraint(
            "research_report IS NULL OR (intent = 'opportunity_research' AND "
            "status = 'SUCCEEDED' AND octet_length(research_report::text) <= 150000)",
            name="research_report_bound",
        ),
    )
    turn_id: Mapped[UUID] = mapped_column(primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.conversation_id", ondelete="CASCADE")
    )
    input_message_id: Mapped[UUID] = mapped_column()
    input_sequence: Mapped[int] = mapped_column(BigInteger)
    requested_by_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"))
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempt_count: Mapped[int] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(40))
    intent: Mapped[str] = mapped_column(String(32), server_default="conversation")
    research_report: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    research_audit: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    research_report_turn_id: Mapped[UUID | None] = mapped_column()
    research_opportunity_index: Mapped[int | None] = mapped_column(Integer)


class ConversationTurnAttempt(Base):
    __tablename__ = "conversation_turn_attempts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["conversation_id", "turn_id"],
            ["conversation_turns.conversation_id", "conversation_turns.turn_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("conversation_id", "turn_id", "attempt_id", name="uq_attempt_scope"),
        UniqueConstraint("turn_id", "idempotency_key", name="uq_attempt_key"),
        UniqueConstraint("turn_id", "number", name="uq_attempt_number"),
        UniqueConstraint("claim_token", name="uq_attempt_claim"),
        CheckConstraint("status IN ('RUNNING', 'SUCCEEDED', 'FAILED')", name="attempt_status"),
        CheckConstraint("number BETWEEN 1 AND 3", name="attempt_number"),
        CheckConstraint(
            "provider_audit IS NULL OR (jsonb_typeof(provider_audit) = 'object' AND "
            "octet_length(provider_audit::text) <= 65536)", name="provider_audit_bound",
        ),
    )
    attempt_id: Mapped[UUID] = mapped_column(primary_key=True)
    turn_id: Mapped[UUID] = mapped_column()
    conversation_id: Mapped[UUID] = mapped_column()
    idempotency_key: Mapped[UUID] = mapped_column()
    number: Mapped[int] = mapped_column(Integer)
    requested_by_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"))
    claim_token: Mapped[UUID] = mapped_column()
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    model: Mapped[str | None] = mapped_column(String(200))
    prompt_version: Mapped[str] = mapped_column(String(64))
    context_max_sequence: Mapped[int] = mapped_column(BigInteger)
    context_messages: Mapped[int] = mapped_column(Integer)
    context_characters: Mapped[int] = mapped_column(Integer)
    max_output_tokens: Mapped[int] = mapped_column(Integer)
    timeout_seconds: Mapped[int] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(40))
    resolved_model: Mapped[str | None] = mapped_column(String(200))
    provider_request_id: Mapped[str | None] = mapped_column(String(200))
    input_tokens: Mapped[int | None] = mapped_column(BigInteger)
    output_tokens: Mapped[int | None] = mapped_column(BigInteger)
    duration_ms: Mapped[int | None] = mapped_column(BigInteger)
    provider_audit: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
