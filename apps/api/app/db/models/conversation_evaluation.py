"""Internal conversation evaluations and their immutable application snapshots."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ConversationEvaluation(Base):
    __tablename__ = "conversation_evaluations"
    __table_args__ = (
        UniqueConstraint("conversation_id", "actor_user_id", "idempotency_key",
                         name="uq_conversation_evaluation_key"),
        Index("ix_conversation_evaluation_history", "conversation_id", "created_at", "evaluation_id"),
        CheckConstraint("request_hash ~ '^[0-9a-f]{64}$' AND artifact_sha256 ~ '^[0-9a-f]{64}$'",
                        name="hashes"),
        CheckConstraint("jsonb_typeof(summary) = 'object' AND octet_length(summary::text) <= 262144",
                        name="summary_bound"),
        CheckConstraint("jsonb_typeof(detail) = 'object' AND octet_length(detail::text) <= 4000000",
                        name="detail_bound"),
        CheckConstraint("jsonb_typeof(artifact) = 'object' AND octet_length(artifact::text) <= 16000000",
                        name="artifact_bound"),
    )
    evaluation_id: Mapped[UUID] = mapped_column(primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.conversation_id", ondelete="CASCADE")
    )
    actor_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.user_id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[UUID] = mapped_column()
    request_hash: Mapped[str] = mapped_column(String(64))
    summary: Mapped[dict] = mapped_column(JSONB)
    detail: Mapped[dict] = mapped_column(JSONB)
    artifact: Mapped[dict] = mapped_column(JSONB)
    artifact_sha256: Mapped[str] = mapped_column(String(64))
