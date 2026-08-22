"""Add the AFOS user and password persistence foundation.

Revision ID: 20260810_0002
Revises: 20260810_0001
Create Date: 2026-08-10 00:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260810_0002"
down_revision: str | None = "20260810_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    user_status = sa.Enum("ACTIVE", "DISABLED", name="user_status")
    op.create_table(
        "users",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("email_normalized", sa.String(length=320), nullable=False),
        sa.Column("status", user_status, nullable=False),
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
        sa.PrimaryKeyConstraint("user_id", name="pk_users"),
        sa.UniqueConstraint("email_normalized", name="uq_users_email_normalized"),
        sa.CheckConstraint(
            "email_normalized = lower(email_normalized)",
            name=op.f("ck_users_email_normalized_lowercase"),
        ),
        sa.CheckConstraint(
            "char_length(email_normalized) = octet_length(email_normalized)",
            name=op.f("ck_users_email_normalized_ascii"),
        ),
        sa.CheckConstraint(
            "email_normalized = btrim(email_normalized)",
            name=op.f("ck_users_email_normalized_trimmed"),
        ),
        sa.CheckConstraint(
            "email_normalized !~ '[[:space:]]'",
            name=op.f("ck_users_email_normalized_without_whitespace"),
        ),
    )
    op.create_table(
        "password_credentials",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column(
            "password_changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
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
            "password_hash LIKE '$argon2id$%'",
            name=op.f("ck_password_credentials_password_hash_argon2id"),
        ),
        sa.CheckConstraint(
            "char_length(password_hash) = octet_length(password_hash)",
            name=op.f("ck_password_credentials_password_hash_ascii"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.user_id"],
            name="fk_password_credentials_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name="pk_password_credentials"),
    )


def downgrade() -> None:
    op.drop_table("password_credentials")
    op.drop_table("users")
    sa.Enum(name="user_status").drop(op.get_bind(), checkfirst=True)
