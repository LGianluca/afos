"""Server-side authentication session persistence record."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.db.base import Base
from app.db.models.user import User


class UserSession(Base):
    """Persist only a digest of the opaque bearer token."""

    __tablename__ = "user_sessions"
    __table_args__ = (
        PrimaryKeyConstraint("session_id", name="pk_user_sessions"),
        UniqueConstraint("token_digest", name="uq_user_sessions_token_digest"),
        CheckConstraint("token_digest ~ '^[0-9a-f]{64}$'", name="token_digest_lowercase_hex"),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
    )

    session_id: Mapped[UUID] = mapped_column(default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "users.user_id",
            name="fk_user_sessions_user_id_users",
            ondelete="CASCADE",
        )
    )
    token_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    user: Mapped[User] = relationship(back_populates="sessions")

    @validates("token_digest")
    def validate_token_digest(self, _key: str, value: object) -> str:
        if (
            type(value) is not str
            or len(value) != 64
            or any(character not in "0123456789abcdef" for character in value)
        ):
            raise ValueError("session token digest is invalid")
        return value

    @validates("created_at", "expires_at", "revoked_at")
    def validate_timestamp(self, _key: str, value: object) -> datetime | None:
        if value is not None and (
            type(value) is not datetime or value.tzinfo is None or value.utcoffset() is None
        ):
            raise ValueError("session timestamp is invalid")
        return value
