"""Conversation storage; content is untrusted data, never an instruction."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
)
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
        CheckConstraint("role = 'user'", name="user_role_only"),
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
    created_by_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT")
    )
    idempotency_key: Mapped[UUID] = mapped_column()
    request_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
