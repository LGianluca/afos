"""dossier and document metadata intake

Revision ID: 20260821_0006
Revises: 20260821_0005
Create Date: 2026-08-21
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260821_0006"
down_revision: str | Sequence[str] | None = "20260821_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_projects_organization_workspace_project",
        "projects",
        ["organization_id", "workspace_id", "project_id"],
    )
    op.create_table(
        "dossiers",
        sa.Column("dossier_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.String(200), nullable=False),
        sa.Column("normalized_name", sa.String(200), nullable=False),
        sa.Column("status", sa.Enum("ACTIVE", "ARCHIVED", name="dossier_status"), nullable=False),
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
        *(
            sa.CheckConstraint(sql, name=f"ck_dossiers_{name}")
            for sql, name in (
                ("display_name = btrim(display_name)", "display_name_trimmed"),
                ("char_length(display_name) > 0", "display_name_not_empty"),
                ("octet_length(display_name) <= 800", "display_name_utf8_bounded"),
                ("display_name !~ '[[:cntrl:]]'", "display_name_without_control"),
                ("normalized_name = btrim(normalized_name)", "normalized_name_trimmed"),
                ("char_length(normalized_name) > 0", "normalized_name_not_empty"),
                ("octet_length(normalized_name) <= 800", "normalized_name_utf8_bounded"),
                ("normalized_name !~ '[[:cntrl:]]'", "normalized_name_without_control"),
            )
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "workspace_id", "project_id"],
            ["projects.organization_id", "projects.workspace_id", "projects.project_id"],
            name="fk_dossiers_organization_workspace_project_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.user_id"],
            name="fk_dossiers_created_by_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("dossier_id", name="pk_dossiers"),
        sa.UniqueConstraint(
            "organization_id",
            "workspace_id",
            "project_id",
            "dossier_id",
            name="uq_dossiers_organization_workspace_project_dossier",
        ),
        sa.UniqueConstraint(
            "project_id", "normalized_name", name="uq_dossiers_project_normalized_name"
        ),
    )
    op.create_index(
        "ix_dossiers_org_workspace_project_dossier",
        "dossiers",
        ["organization_id", "workspace_id", "project_id", "dossier_id"],
    )
    op.create_table(
        "documents",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("dossier_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.String(200), nullable=False),
        sa.Column("normalized_name", sa.String(200), nullable=False),
        sa.Column("media_type", sa.String(255), nullable=False),
        sa.Column("byte_size", sa.BigInteger(), nullable=False),
        sa.Column("sha256_digest", sa.String(64), nullable=False),
        sa.Column(
            "status", sa.Enum("REGISTERED", "ARCHIVED", name="document_status"), nullable=False
        ),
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
        *(
            sa.CheckConstraint(sql, name=f"ck_documents_{name}")
            for sql, name in (
                ("display_name = btrim(display_name)", "display_name_trimmed"),
                ("char_length(display_name) > 0", "display_name_not_empty"),
                ("octet_length(display_name) <= 800", "display_name_utf8_bounded"),
                ("display_name !~ '[[:cntrl:]]'", "display_name_without_control"),
                ("normalized_name = btrim(normalized_name)", "normalized_name_trimmed"),
                ("char_length(normalized_name) > 0", "normalized_name_not_empty"),
                ("octet_length(normalized_name) <= 800", "normalized_name_utf8_bounded"),
                ("normalized_name !~ '[[:cntrl:]]'", "normalized_name_without_control"),
                ("media_type = lower(media_type)", "media_type_lowercase"),
                ("media_type = btrim(media_type)", "media_type_trimmed"),
                (
                    "media_type ~ '^[a-z0-9][a-z0-9!#$&^_.+-]*/[a-z0-9][a-z0-9!#$&^_.+-]*$'",
                    "media_type_shape",
                ),
                ("byte_size >= 0", "byte_size_non_negative"),
                ("sha256_digest ~ '^[0-9a-f]{64}$'", "sha256_digest_shape"),
            )
        ),
        sa.ForeignKeyConstraint(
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
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.user_id"],
            name="fk_documents_created_by_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("document_id", name="pk_documents"),
        sa.UniqueConstraint(
            "dossier_id", "normalized_name", name="uq_documents_dossier_normalized_name"
        ),
        sa.UniqueConstraint(
            "dossier_id", "sha256_digest", name="uq_documents_dossier_sha256_digest"
        ),
    )
    op.create_index(
        "ix_documents_scope_document",
        "documents",
        ["organization_id", "workspace_id", "project_id", "dossier_id", "document_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_documents_scope_document", table_name="documents")
    op.drop_table("documents")
    sa.Enum(name="document_status").drop(op.get_bind(), checkfirst=True)
    op.drop_index("ix_dossiers_org_workspace_project_dossier", table_name="dossiers")
    op.drop_table("dossiers")
    sa.Enum(name="dossier_status").drop(op.get_bind(), checkfirst=True)
    op.drop_constraint("uq_projects_organization_workspace_project", "projects", type_="unique")
