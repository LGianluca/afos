"""Bounded provider usage and cost metadata on the existing authorized attempt."""

from alembic import op

revision = "20260907_0011"
down_revision = "20260907_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE conversation_turn_attempts ADD COLUMN provider_audit JSONB,
        ADD CONSTRAINT ck_conversation_turn_attempts_provider_audit_bound
        CHECK (provider_audit IS NULL OR (
            jsonb_typeof(provider_audit) = 'object'
            AND octet_length(provider_audit::text) <= 65536))
    """)


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM conversation_turn_attempts WHERE provider_audit IS NOT NULL) THEN
            RAISE EXCEPTION 'Cannot discard provider audit';
        END IF;
    END $$""")
    op.execute("""ALTER TABLE conversation_turn_attempts
        DROP CONSTRAINT ck_conversation_turn_attempts_provider_audit_bound,
        DROP COLUMN provider_audit""")
