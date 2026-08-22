"""SQLAlchemy record for governed Dossier metadata intake."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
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


class DossierStatus(StrEnum):
    ACTIVE = "ACTIVE"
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


class Dossier(Base):
    __tablename__ = "dossiers"
    __table_args__ = (
        *(CheckConstraint(sql, name=name) for sql, name in _NAME_CHECKS),
        ForeignKeyConstraint(
            ["organization_id", "workspace_id", "project_id"],
            ["projects.organization_id", "projects.workspace_id", "projects.project_id"],
            name="fk_dossiers_organization_workspace_project_projects",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.user_id"],
            name="fk_dossiers_created_by_user_id_users",
            ondelete="RESTRICT",
        ),
        PrimaryKeyConstraint("dossier_id", name="pk_dossiers"),
        UniqueConstraint(
            "organization_id",
            "workspace_id",
            "project_id",
            "dossier_id",
            name="uq_dossiers_organization_workspace_project_dossier",
        ),
        UniqueConstraint(
            "project_id",
            "normalized_name",
            name="uq_dossiers_project_normalized_name",
        ),
        Index(
            "ix_dossiers_org_workspace_project_dossier",
            "organization_id",
            "workspace_id",
            "project_id",
            "dossier_id",
        ),
    )

    dossier_id: Mapped[UUID] = mapped_column(default=uuid4)
    organization_id: Mapped[UUID]
    workspace_id: Mapped[UUID]
    project_id: Mapped[UUID]
    display_name: Mapped[str] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(200))
    status: Mapped[DossierStatus] = mapped_column(SqlEnum(DossierStatus, name="dossier_status"))
    created_by_user_id: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
