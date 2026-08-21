"""Add governed Project persistence.

Revision ID: 20260821_0005
Revises: 20260821_0004
Create Date: 2026-08-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20260821_0005"
down_revision: str | Sequence[str] | None = "20260821_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


PROJECT_STATUS_ENUM = postgresql.ENUM(
    "ACTIVE",
    "ARCHIVED",
    name="project_status",
    create_type=False,
)


def upgrade() -> None:
    PROJECT_STATUS_ENUM.create(op.get_bind(), checkfirst=False)

    op.create_table(
        "projects",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("normalized_name", sa.String(length=200), nullable=False),
        sa.Column("status", PROJECT_STATUS_ENUM, nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "display_name !~ '[[:cntrl:]]'",
            name=op.f("ck_projects_display_name_without_control"),
        ),
        sa.CheckConstraint(
            "char_length(display_name) > 0",
            name=op.f("ck_projects_display_name_not_empty"),
        ),
        sa.CheckConstraint(
            "display_name = btrim(display_name)",
            name=op.f("ck_projects_display_name_trimmed"),
        ),
        sa.CheckConstraint(
            "octet_length(display_name) <= 800",
            name=op.f("ck_projects_display_name_utf8_bounded"),
        ),
        sa.CheckConstraint(
            "normalized_name !~ '[[:cntrl:]]'",
            name=op.f("ck_projects_normalized_name_without_control"),
        ),
        sa.CheckConstraint(
            "char_length(normalized_name) > 0",
            name=op.f("ck_projects_normalized_name_not_empty"),
        ),
        sa.CheckConstraint(
            "normalized_name = btrim(normalized_name)",
            name=op.f("ck_projects_normalized_name_trimmed"),
        ),
        sa.CheckConstraint(
            "octet_length(normalized_name) <= 800",
            name=op.f("ck_projects_normalized_name_utf8_bounded"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.user_id"],
            name="fk_projects_created_by_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "workspace_id"],
            ["workspaces.organization_id", "workspaces.workspace_id"],
            name="fk_projects_organization_workspace_workspaces",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "project_id",
            name="pk_projects",
        ),
        sa.UniqueConstraint(
            "workspace_id",
            "normalized_name",
            name="uq_projects_workspace_normalized_name",
        ),
    )

    op.create_index(
        "ix_projects_org_workspace_project",
        "projects",
        ["organization_id", "workspace_id", "project_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_projects_org_workspace_project",
        table_name="projects",
    )
    op.drop_table("projects")
    PROJECT_STATUS_ENUM.drop(op.get_bind(), checkfirst=False)
