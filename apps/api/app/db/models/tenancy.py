"""SQLAlchemy records for the governed organization/workspace tenant boundary."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy import (
    Enum as SqlEnum,
)
from sqlalchemy.orm import Mapped, mapped_column, validates

from app.application.tenancy import (
    OrganizationRole,
    OrganizationStatus,
    TenancyValidationError,
    WorkspaceRole,
    WorkspaceStatus,
    normalize_tenancy_display_name,
    normalize_workspace_name,
)
from app.db.base import Base


class Organization(Base):
    __tablename__ = "organizations"
    __table_args__ = (
        PrimaryKeyConstraint("organization_id", name="pk_organizations"),
        CheckConstraint("display_name = btrim(display_name)", name="display_name_trimmed"),
        CheckConstraint("char_length(display_name) > 0", name="display_name_not_empty"),
        CheckConstraint("octet_length(display_name) <= 800", name="display_name_utf8_bounded"),
        CheckConstraint("display_name !~ '[[:cntrl:]]'", name="display_name_without_control"),
    )

    organization_id: Mapped[UUID] = mapped_column(default=uuid4)
    display_name: Mapped[str] = mapped_column(String(200))
    status: Mapped[OrganizationStatus] = mapped_column(
        SqlEnum(OrganizationStatus, name="organization_status")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    @validates("display_name")
    def validate_display_name(self, _key: str, value: object) -> str:
        return normalize_tenancy_display_name(value)


class OrganizationMembership(Base):
    __tablename__ = "organization_memberships"
    __table_args__ = (
        PrimaryKeyConstraint("organization_id", "user_id", name="pk_organization_memberships"),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "organizations.organization_id",
            name="fk_organization_memberships_organization_id_organizations",
            ondelete="CASCADE",
        )
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "users.user_id",
            name="fk_organization_memberships_user_id_users",
            ondelete="CASCADE",
        )
    )
    role: Mapped[OrganizationRole] = mapped_column(
        SqlEnum(OrganizationRole, name="organization_role")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Workspace(Base):
    __tablename__ = "workspaces"
    __table_args__ = (
        PrimaryKeyConstraint("workspace_id", name="pk_workspaces"),
        UniqueConstraint(
            "organization_id", "workspace_id", name="uq_workspaces_organization_id_workspace_id"
        ),
        UniqueConstraint(
            "organization_id", "normalized_name", name="uq_workspaces_organization_normalized_name"
        ),
        CheckConstraint("display_name = btrim(display_name)", name="display_name_trimmed"),
        CheckConstraint("char_length(display_name) > 0", name="display_name_not_empty"),
        CheckConstraint("octet_length(display_name) <= 800", name="display_name_utf8_bounded"),
        CheckConstraint("display_name !~ '[[:cntrl:]]'", name="display_name_without_control"),
        CheckConstraint("normalized_name = btrim(normalized_name)", name="normalized_name_trimmed"),
        CheckConstraint("char_length(normalized_name) > 0", name="normalized_name_not_empty"),
        CheckConstraint(
            "octet_length(normalized_name) <= 800", name="normalized_name_utf8_bounded"
        ),
        CheckConstraint("normalized_name !~ '[[:cntrl:]]'", name="normalized_name_without_control"),
    )

    workspace_id: Mapped[UUID] = mapped_column(default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "organizations.organization_id",
            name="fk_workspaces_organization_id_organizations",
            ondelete="CASCADE",
        )
    )
    display_name: Mapped[str] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(200))
    status: Mapped[WorkspaceStatus] = mapped_column(
        SqlEnum(WorkspaceStatus, name="workspace_status")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    @validates("display_name")
    def validate_display_name(self, _key: str, value: object) -> str:
        return normalize_tenancy_display_name(value)

    @validates("normalized_name")
    def validate_normalized_name(self, _key: str, value: object) -> str:
        if type(value) is not str:
            raise TenancyValidationError("tenancy request is invalid")
        display, normalized = normalize_workspace_name(value)
        if display != value or normalized != value:
            raise TenancyValidationError("tenancy request is invalid")
        return value


class WorkspaceMembership(Base):
    __tablename__ = "workspace_memberships"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "workspace_id"],
            ["workspaces.organization_id", "workspaces.workspace_id"],
            name="fk_workspace_memberships_organization_workspace_workspaces",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "user_id"],
            [
                "organization_memberships.organization_id",
                "organization_memberships.user_id",
            ],
            name="fk_ws_memberships_org_user_org_memberships",
            ondelete="CASCADE",
        ),
        PrimaryKeyConstraint("workspace_id", "user_id", name="pk_workspace_memberships"),
    )

    organization_id: Mapped[UUID] = mapped_column()
    workspace_id: Mapped[UUID] = mapped_column()
    user_id: Mapped[UUID] = mapped_column()
    role: Mapped[WorkspaceRole] = mapped_column(SqlEnum(WorkspaceRole, name="workspace_role"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


__all__ = [
    "Organization",
    "OrganizationMembership",
    "Workspace",
    "WorkspaceMembership",
]
