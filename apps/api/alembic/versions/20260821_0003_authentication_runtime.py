"""Add the AFOS authentication runtime persistence schema.

Revision ID: 20260821_0003
Revises: 20260810_0002
Create Date: 2026-08-21 00:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260821_0003"
down_revision: str | None = "20260810_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("display_name", sa.String(length=200), nullable=True))
    op.execute(
        "UPDATE users SET display_name = left(email_normalized, 200) WHERE display_name IS NULL"
    )
    op.alter_column("users", "display_name", existing_type=sa.String(length=200), nullable=False)
    op.create_check_constraint(
        op.f("ck_users_display_name_trimmed"), "users", "display_name = btrim(display_name)"
    )
    op.create_check_constraint(
        op.f("ck_users_display_name_not_empty"), "users", "char_length(display_name) > 0"
    )
    op.create_check_constraint(
        op.f("ck_users_display_name_utf8_bounded"),
        "users",
        "octet_length(display_name) <= 800",
    )
    op.create_check_constraint(
        op.f("ck_users_display_name_without_control"),
        "users",
        "display_name !~ '[[:cntrl:]]'",
    )

    op.add_column(
        "password_credentials",
        sa.Column("failed_login_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "password_credentials",
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_password_credentials_failed_login_count_bounded"),
        "password_credentials",
        "failed_login_count >= 0 AND failed_login_count <= 5",
    )

    op.create_table(
        "user_sessions",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_digest", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "token_digest ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_user_sessions_token_digest_lowercase_hex"),
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f("ck_user_sessions_expires_after_creation"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.user_id"],
            name="fk_user_sessions_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("session_id", name="pk_user_sessions"),
        sa.UniqueConstraint("token_digest", name="uq_user_sessions_token_digest"),
    )


def downgrade() -> None:
    op.drop_table("user_sessions")
    op.drop_constraint(
        op.f("ck_password_credentials_failed_login_count_bounded"),
        "password_credentials",
        type_="check",
    )
    op.drop_column("password_credentials", "locked_until")
    op.drop_column("password_credentials", "failed_login_count")
    op.drop_constraint(op.f("ck_users_display_name_without_control"), "users", type_="check")
    op.drop_constraint(op.f("ck_users_display_name_utf8_bounded"), "users", type_="check")
    op.drop_constraint(op.f("ck_users_display_name_not_empty"), "users", type_="check")
    op.drop_constraint(op.f("ck_users_display_name_trimmed"), "users", type_="check")
    op.drop_column("users", "display_name")
