"""Approved SQLAlchemy identity and authentication models for AFOS v0."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import DateTime, String, func
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class UserStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"
    PENDING_VERIFICATION = "PENDING_VERIFICATION"


class User(Base):
    """A stable user identity; the normalized email is never the primary key."""

    __tablename__ = "users"

    user_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email_normalized: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(200))
    status: Mapped[UserStatus] = mapped_column(
        SqlEnum(UserStatus, name="user_status"), default=UserStatus.ACTIVE, server_default="ACTIVE"
    )
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    password_credential: Mapped[object | None] = relationship("PasswordCredential",
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True, uselist=False
    )
    sessions: Mapped[list[object]] = relationship("UserSession",
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    password_reset_tokens: Mapped[list[object]] = relationship("PasswordResetToken",
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
