"""Add the governed organization, workspace, and RBAC schema.

Revision ID: 20260821_0004
Revises: 20260821_0003
Create Date: 2026-08-21 00:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260821_0004"
down_revision: str | None = "20260821_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _name_constraints(prefix: str) -> tuple[sa.CheckConstraint, ...]:
    return (
        sa.CheckConstraint(
            "display_name = btrim(display_name)",
            name=op.f(f"ck_{prefix}_display_name_trimmed"),
        ),
        sa.CheckConstraint(
            "char_length(display_name) > 0",
            name=op.f(f"ck_{prefix}_display_name_not_empty"),
        ),
        sa.CheckConstraint(
            "octet_length(display_name) <= 800",
            name=op.f(f"ck_{prefix}_display_name_utf8_bounded"),
        ),
        sa.CheckConstraint(
            "display_name !~ '[[:cntrl:]]'",
            name=op.f(f"ck_{prefix}_display_name_without_control"),
        ),
    )


def upgrade() -> None:
    organization_status = sa.Enum("ACTIVE", "DISABLED", name="organization_status")
    organization_role = sa.Enum("OWNER", "ADMIN", "MEMBER", name="organization_role")
    workspace_status = sa.Enum("ACTIVE", "DISABLED", name="workspace_status")
    workspace_role = sa.Enum("MANAGER", "CONTRIBUTOR", "VIEWER", name="workspace_role")

    op.create_table(
        "organizations",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("status", organization_status, nullable=False),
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
        *_name_constraints("organizations"),
        sa.PrimaryKeyConstraint("organization_id", name="pk_organizations"),
    )
    op.create_table(
        "organization_memberships",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", organization_role, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.organization_id"],
            name="fk_organization_memberships_organization_id_organizations",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.user_id"],
            name="fk_organization_memberships_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("organization_id", "user_id", name="pk_organization_memberships"),
    )
    op.create_table(
        "workspaces",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("normalized_name", sa.String(length=200), nullable=False),
        sa.Column("status", workspace_status, nullable=False),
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
        *_name_constraints("workspaces"),
        sa.CheckConstraint(
            "normalized_name = btrim(normalized_name)",
            name=op.f("ck_workspaces_normalized_name_trimmed"),
        ),
        sa.CheckConstraint(
            "char_length(normalized_name) > 0",
            name=op.f("ck_workspaces_normalized_name_not_empty"),
        ),
        sa.CheckConstraint(
            "octet_length(normalized_name) <= 800",
            name=op.f("ck_workspaces_normalized_name_utf8_bounded"),
        ),
        sa.CheckConstraint(
            "normalized_name !~ '[[:cntrl:]]'",
            name=op.f("ck_workspaces_normalized_name_without_control"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.organization_id"],
            name="fk_workspaces_organization_id_organizations",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("workspace_id", name="pk_workspaces"),
        sa.UniqueConstraint(
            "organization_id",
            "workspace_id",
            name="uq_workspaces_organization_id_workspace_id",
        ),
        sa.UniqueConstraint(
            "organization_id",
            "normalized_name",
            name="uq_workspaces_organization_normalized_name",
        ),
    )
    op.create_table(
        "workspace_memberships",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", workspace_role, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "workspace_id"],
            ["workspaces.organization_id", "workspaces.workspace_id"],
            name="fk_workspace_memberships_organization_workspace_workspaces",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "user_id"],
            [
                "organization_memberships.organization_id",
                "organization_memberships.user_id",
            ],
            name="fk_ws_memberships_org_user_org_memberships",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("workspace_id", "user_id", name="pk_workspace_memberships"),
    )


def downgrade() -> None:
    op.drop_table("workspace_memberships")
    op.drop_table("workspaces")
    op.drop_table("organization_memberships")
    op.drop_table("organizations")
    bind = op.get_bind()
    sa.Enum(name="workspace_role").drop(bind, checkfirst=True)
    sa.Enum(name="workspace_status").drop(bind, checkfirst=True)
    sa.Enum(name="organization_role").drop(bind, checkfirst=True)
    sa.Enum(name="organization_status").drop(bind, checkfirst=True)
