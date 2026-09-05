"""Persist conversations and user messages.

Revision ID: 20260905_0008
Revises: 20260825_0007
"""

import sqlalchemy as sa

from alembic import op

revision = "20260905_0008"
down_revision = "20260825_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.Uuid(), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("next_sequence", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("conversation_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "workspace_id", "project_id"],
            ["projects.organization_id", "projects.workspace_id", "projects.project_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.user_id"], ondelete="RESTRICT"),
        sa.UniqueConstraint(
            "organization_id",
            "workspace_id",
            "created_by_user_id",
            "idempotency_key",
            name="uq_conversations_creation_key",
        ),
        sa.CheckConstraint("next_sequence > 0", name="positive_sequence"),
        sa.CheckConstraint("request_hash ~ '^[0-9a-f]{64}$'", name="request_hash"),
    )
    op.create_index("ix_conversations_project_id", "conversations", ["project_id"])
    op.create_table(
        "conversation_messages",
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.BigInteger(), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("content", sa.String(8000), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.Uuid(), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("message_id"),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversations.conversation_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.user_id"], ondelete="RESTRICT"),
        sa.UniqueConstraint(
            "conversation_id", "sequence", name="uq_conversation_messages_sequence"
        ),
        sa.UniqueConstraint(
            "conversation_id",
            "created_by_user_id",
            "idempotency_key",
            name="uq_conversation_messages_send_key",
        ),
        sa.CheckConstraint("sequence > 0", name="positive_sequence"),
        sa.CheckConstraint("role = 'user'", name="user_role_only"),
        sa.CheckConstraint("char_length(content) BETWEEN 1 AND 8000", name="content_length"),
        sa.CheckConstraint("octet_length(content) <= 32000", name="content_bytes"),
        sa.CheckConstraint("request_hash ~ '^[0-9a-f]{64}$'", name="request_hash"),
    )


def downgrade() -> None:
    op.drop_table("conversation_messages")
    op.drop_index("ix_conversations_project_id", table_name="conversations")
    op.drop_table("conversations")
