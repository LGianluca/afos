"""Immutable released copies tied to one explicitly completed human review."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ConversationDossierRelease(Base):
    __tablename__ = "conversation_dossier_releases"
    __table_args__ = (
        UniqueConstraint("evaluation_id", "review_id", name="uq_dossier_release_review"),
        UniqueConstraint("evaluation_id", "actor_user_id", "idempotency_key", name="uq_dossier_release_key"),
        Index("ix_dossier_release_history", "evaluation_id", "created_at", "release_id"),
        CheckConstraint("request_hash ~ '^[0-9a-f]{64}$' AND export_sha256 ~ '^[0-9a-f]{64}$'", name="hashes"),
        CheckConstraint("jsonb_typeof(summary) = 'object' AND octet_length(summary::text) <= 80000", name="summary_bound"),
        CheckConstraint("jsonb_typeof(content) = 'object' AND octet_length(content::text) <= 6000000", name="content_bound"),
        CheckConstraint("jsonb_typeof(review) = 'object' AND octet_length(review::text) <= 80000", name="review_bound"),
        CheckConstraint("octet_length(html) > 0 AND octet_length(html) <= 6000000", name="html_bound"),
    )
    release_id: Mapped[UUID] = mapped_column(primary_key=True)
    evaluation_id: Mapped[UUID] = mapped_column(ForeignKey(
        "conversation_evaluations.evaluation_id", ondelete="CASCADE", name="fk_dossier_release_evaluation",
    ))
    review_id: Mapped[UUID] = mapped_column(ForeignKey(
        "conversation_dossier_reviews.review_id", ondelete="CASCADE", name="fk_dossier_release_review",
    ))
    actor_user_id: Mapped[UUID] = mapped_column(ForeignKey(
        "users.user_id", ondelete="RESTRICT", name="fk_dossier_release_actor",
    ))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[UUID] = mapped_column()
    request_hash: Mapped[str] = mapped_column(String(64))
    summary: Mapped[dict] = mapped_column(JSONB)
    content: Mapped[dict] = mapped_column(JSONB)
    review: Mapped[dict] = mapped_column(JSONB)
    html: Mapped[str] = mapped_column(Text)
    export_sha256: Mapped[str] = mapped_column(String(64))
