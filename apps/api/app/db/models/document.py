"""SQLAlchemy record for governed Document metadata intake."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy import (
    Enum as SqlEnum,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DocumentStatus(StrEnum):
    UPLOADING = "UPLOADING"
    AVAILABLE = "AVAILABLE"
    QUARANTINED = "QUARANTINED"
    FAILED = "FAILED"
    ARCHIVED = "ARCHIVED"


_NAME_CHECKS = (
    ("display_name = btrim(display_name)", "display_name_trimmed"),
    ("char_length(display_name) > 0", "display_name_not_empty"),
    ("octet_length(display_name) <= 800", "display_name_utf8_bounded"),
    ("display_name !~ '[[:cntrl:]]'", "display_name_without_control"),
    ("normalized_name = btrim(normalized_name)", "normalized_name_trimmed"),
    ("char_length(normalized_name) > 0", "normalized_name_not_empty"),
    ("octet_length(normalized_name) <= 800", "normalized_name_utf8_bounded"),
    ("normalized_name !~ '[[:cntrl:]]'", "normalized_name_without_control"),
)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        *(CheckConstraint(sql, name=name) for sql, name in _NAME_CHECKS),
        CheckConstraint("media_type = lower(media_type)", name="media_type_lowercase"),
        CheckConstraint("media_type = btrim(media_type)", name="media_type_trimmed"),
        CheckConstraint(
            "media_type ~ '^[a-z0-9][a-z0-9!#$&^_.+-]*/[a-z0-9][a-z0-9!#$&^_.+-]*$'",
            name="media_type_shape",
        ),
        CheckConstraint("byte_size >= 0", name="byte_size_non_negative"),
        CheckConstraint("sha256_digest ~ '^[0-9a-f]{64}$'", name="sha256_digest_shape"),
        ForeignKeyConstraint(
            ["organization_id", "workspace_id", "project_id", "dossier_id"],
            [
                "dossiers.organization_id",
                "dossiers.workspace_id",
                "dossiers.project_id",
                "dossiers.dossier_id",
            ],
            name="fk_documents_scope_dossiers",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.user_id"],
            name="fk_documents_created_by_user_id_users",
            ondelete="RESTRICT",
        ),
        PrimaryKeyConstraint("document_id", name="pk_documents"),
        UniqueConstraint(
            "dossier_id", "normalized_name", "revision", name="uq_documents_dossier_name_revision"
        ),
        UniqueConstraint(
            "dossier_id", "sha256_digest", "revision", name="uq_documents_dossier_digest_revision"
        ),
        Index(
            "ix_documents_scope_document",
            "organization_id",
            "workspace_id",
            "project_id",
            "dossier_id",
            "document_id",
        ),
    )

    document_id: Mapped[UUID] = mapped_column(default=uuid4)
    organization_id: Mapped[UUID]
    workspace_id: Mapped[UUID]
    project_id: Mapped[UUID]
    dossier_id: Mapped[UUID]
    display_name: Mapped[str] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(200))
    media_type: Mapped[str] = mapped_column(String(255))
    byte_size: Mapped[int] = mapped_column(BigInteger)
    sha256_digest: Mapped[str] = mapped_column(String(64))
    revision: Mapped[int] = mapped_column(default=1)
    storage_bucket: Mapped[str | None] = mapped_column(String(63), nullable=True)
    storage_key: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    status: Mapped[DocumentStatus] = mapped_column(SqlEnum(DocumentStatus, name="document_status"))
    created_by_user_id: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
