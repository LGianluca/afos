"""Approved SQLAlchemy password credential persistence record."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    PrimaryKeyConstraint,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.core.security import validate_password_hash
from app.db.base import Base
from app.db.models.user import User


class PasswordCredential(Base):
    __tablename__ = "password_credentials"
    __table_args__ = (
        PrimaryKeyConstraint("user_id", name="pk_password_credentials"),
        CheckConstraint(
            "password_hash LIKE '$argon2id$%'",
            name="password_hash_argon2id",
        ),
        CheckConstraint(
            "char_length(password_hash) = octet_length(password_hash)",
            name="password_hash_ascii",
        ),
        CheckConstraint(
            "failed_login_count >= 0 AND failed_login_count <= 5",
            name="failed_login_count_bounded",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "users.user_id",
            name="fk_password_credentials_user_id_users",
            ondelete="CASCADE",
        )
    )
    password_hash: Mapped[str] = mapped_column(String(512))
    password_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    failed_login_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    user: Mapped[User] = relationship(back_populates="password_credential")

    @validates("password_hash")
    def validate_encoded_hash(self, _key: str, value: object) -> str:
        """Reject plaintext, malformed, or resource-exhausting hashes at the ORM boundary."""
        return validate_password_hash(value)

    @validates("failed_login_count")
    def validate_failed_login_count(self, _key: str, value: object) -> int:
        if type(value) is not int or not 0 <= value <= 5:
            raise ValueError("failed login count is invalid")
        return value

    @validates("locked_until")
    def validate_locked_until(self, _key: str, value: object) -> datetime | None:
        if value is not None and (
            type(value) is not datetime or value.tzinfo is None or value.utcoffset() is None
        ):
            raise ValueError("lockout timestamp is invalid")
        return value
