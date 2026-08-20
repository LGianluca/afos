"""Approved SQLAlchemy user identity record for the persistence foundation."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.core.identity import normalize_email
from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.password_credential import PasswordCredential


def _password_credential_model() -> type[PasswordCredential]:
    """Resolve the peer model without making module import order significant."""
    from app.db.models.password_credential import PasswordCredential

    return PasswordCredential


class UserStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class User(Base):
    """A stable user identity; the normalized email is never the primary key."""

    __tablename__ = "users"
    __table_args__ = (
        PrimaryKeyConstraint("user_id", name="pk_users"),
        UniqueConstraint("email_normalized", name="uq_users_email_normalized"),
        CheckConstraint(
            "email_normalized = lower(email_normalized)",
            name="email_normalized_lowercase",
        ),
        CheckConstraint(
            "char_length(email_normalized) = octet_length(email_normalized)",
            name="email_normalized_ascii",
        ),
        CheckConstraint(
            "email_normalized = btrim(email_normalized)",
            name="email_normalized_trimmed",
        ),
        CheckConstraint(
            "email_normalized !~ '[[:space:]]'",
            name="email_normalized_without_whitespace",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(default=uuid4)
    email_normalized: Mapped[str] = mapped_column(String(320))
    status: Mapped[UserStatus] = mapped_column(SqlEnum(UserStatus, name="user_status"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    password_credential: Mapped[PasswordCredential | None] = relationship(
        _password_credential_model,
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        single_parent=True,
        uselist=False,
    )

    @validates("email_normalized")
    def validate_email_normalized(self, _key: str, value: object) -> str:
        """Apply the canonical identity policy to every ORM assignment."""
        return normalize_email(value)
