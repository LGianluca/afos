"""Append-only, human-authored revisions of conversation planning data."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ConversationFactRevision(Base):
    __tablename__ = "conversation_fact_revisions"
    __table_args__ = (
        UniqueConstraint("conversation_id", "field_key", "revision", name="uq_fact_revision"),
        UniqueConstraint("conversation_id", "actor_user_id", "idempotency_key",
                         name="uq_fact_revision_key"),
        ForeignKeyConstraint(
            ["conversation_id", "source_report_turn_id"],
            ["conversation_turns.conversation_id", "conversation_turns.turn_id"],
            name="fk_fact_report_scope",
        ),
        ForeignKeyConstraint(
            ["conversation_id", "source_message_id"],
            ["conversation_messages.conversation_id", "conversation_messages.message_id"],
            name="fk_fact_message_scope",
        ),
        CheckConstraint("revision > 0 AND reviewed_message_sequence >= 0", name="revision_bound"),
        CheckConstraint(
            "field_key IN ('company_name', 'activity', 'company_size', 'registered_office', "
            "'operating_site', 'investment_location', 'territory_context', "
            "'investment_description', 'expense_description', 'investment_amount', 'timing')",
            name="field_key",
        ),
        CheckConstraint(
            "(action = 'CONFIRM' AND value IS NOT NULL AND char_length(value) BETWEEN 1 AND 1600 "
            "AND octet_length(value) <= 6400) OR (action = 'REVOKE' AND value IS NULL)",
            name="action_value",
        ),
        CheckConstraint(
            "(source_report_turn_id IS NULL AND source_message_id IS NULL "
            "AND source_profile_index IS NULL) OR "
            "(action = 'CONFIRM' AND source_report_turn_id IS NOT NULL "
            "AND source_message_id IS NOT NULL AND source_profile_index IS NOT NULL "
            "AND source_profile_index BETWEEN 0 AND 11)", name="source_scope",
        ),
        CheckConstraint("request_hash ~ '^[0-9a-f]{64}$'", name="request_hash"),
        CheckConstraint("jsonb_typeof(provenance) = 'object' "
                        "AND octet_length(provenance::text) <= 24000", name="provenance_bound"),
    )
    revision_id: Mapped[UUID] = mapped_column(primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.conversation_id", ondelete="CASCADE")
    )
    field_key: Mapped[str] = mapped_column(String(40))
    revision: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(16))
    value: Mapped[str | None] = mapped_column(String(1600))
    actor_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.user_id", ondelete="RESTRICT"))
    actor_display_name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reviewed_message_sequence: Mapped[int] = mapped_column(BigInteger)
    source_report_turn_id: Mapped[UUID | None] = mapped_column()
    source_message_id: Mapped[UUID | None] = mapped_column()
    source_profile_index: Mapped[int | None] = mapped_column(Integer)
    provenance: Mapped[dict] = mapped_column(JSONB)
    idempotency_key: Mapped[UUID] = mapped_column()
    request_hash: Mapped[str] = mapped_column(String(64))
