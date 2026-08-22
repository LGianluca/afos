"""SQLAlchemy record for the governed Project persistence boundary."""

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
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ProjectStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "workspace_id",
            "project_id",
            name="uq_projects_organization_workspace_project",
        ),
        ForeignKeyConstraint(
            ["organization_id", "workspace_id"],
            ["workspaces.organization_id", "workspaces.workspace_id"],
            name="fk_projects_organization_workspace_workspaces",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.user_id"],
            name="fk_projects_created_by_user_id_users",
            ondelete="RESTRICT",
        ),
        PrimaryKeyConstraint(
            "project_id",
            name="pk_projects",
        ),
        UniqueConstraint(
            "workspace_id",
            "normalized_name",
            name="uq_projects_workspace_normalized_name",
        ),
        CheckConstraint(
            "display_name = btrim(display_name)",
            name="display_name_trimmed",
        ),
        CheckConstraint(
            "char_length(display_name) > 0",
            name="display_name_not_empty",
        ),
        CheckConstraint(
            "octet_length(display_name) <= 800",
            name="display_name_utf8_bounded",
        ),
        CheckConstraint(
            "display_name !~ '[[:cntrl:]]'",
            name="display_name_without_control",
        ),
        CheckConstraint(
            "normalized_name = btrim(normalized_name)",
            name="normalized_name_trimmed",
        ),
        CheckConstraint(
            "char_length(normalized_name) > 0",
            name="normalized_name_not_empty",
        ),
        CheckConstraint(
            "octet_length(normalized_name) <= 800",
            name="normalized_name_utf8_bounded",
        ),
        CheckConstraint(
            "normalized_name !~ '[[:cntrl:]]'",
            name="normalized_name_without_control",
        ),
        Index(
            "ix_projects_org_workspace_project",
            "organization_id",
            "workspace_id",
            "project_id",
        ),
    )

    project_id: Mapped[UUID] = mapped_column(default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    workspace_id: Mapped[UUID] = mapped_column()
    display_name: Mapped[str] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(200))
    status: Mapped[ProjectStatus] = mapped_column(SqlEnum(ProjectStatus, name="project_status"))
    created_by_user_id: Mapped[UUID] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
