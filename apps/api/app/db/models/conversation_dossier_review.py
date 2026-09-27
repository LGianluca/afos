"""Append-only human reviews of a saved conversation dossier projection."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ConversationDossierReview(Base):
    __tablename__ = "conversation_dossier_reviews"
    __table_args__ = (
        UniqueConstraint("evaluation_id", "revision", name="uq_conversation_dossier_review_revision"),
        UniqueConstraint("evaluation_id", "actor_user_id", "idempotency_key",
                         name="uq_conversation_dossier_review_key"),
        CheckConstraint("revision > 0", name="revision_positive"),
        CheckConstraint("decision IN ('REVIEWED', 'CHANGES_REQUESTED')", name="decision_allowed"),
        CheckConstraint("human_confirmed = true", name="human_confirmed"),
        CheckConstraint("length(btrim(notes)) > 0 AND char_length(notes) <= 2000 "
                        "AND octet_length(notes) <= 8000", name="notes_bound"),
        CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$' AND request_hash ~ '^[0-9a-f]{64}$'",
                        name="hashes"),
    )
    review_id: Mapped[UUID] = mapped_column(primary_key=True)
    evaluation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversation_evaluations.evaluation_id", ondelete="CASCADE",
                   name="fk_dossier_review_evaluation")
    )
    revision: Mapped[int] = mapped_column(Integer)
    content_sha256: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(20))
    notes: Mapped[str] = mapped_column(Text)
    human_confirmed: Mapped[bool] = mapped_column(Boolean)
    actor_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT", name="fk_dossier_review_actor")
    )
    actor_display_name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[UUID] = mapped_column()
    request_hash: Mapped[str] = mapped_column(String(64))
