"""Bounded immutable research artifact owned by the existing tenant-scoped turn."""

from alembic import op

revision = "20260907_0010"
down_revision = "20260905_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE conversation_turns
        ADD COLUMN intent VARCHAR(32) NOT NULL DEFAULT 'conversation',
        ADD COLUMN research_report JSONB,
        ADD COLUMN research_audit JSONB,
        ADD CONSTRAINT ck_conversation_turns_research_audit_bound
            CHECK (research_audit IS NULL OR octet_length(research_audit::text) <= 65536),
        ADD CONSTRAINT ck_conversation_turns_turn_intent
            CHECK (intent IN ('conversation', 'opportunity_research')),
        ADD CONSTRAINT ck_conversation_turns_research_report_bound CHECK (
            research_report IS NULL OR (intent = 'opportunity_research' AND
            status = 'SUCCEEDED' AND octet_length(research_report::text) <= 150000))
    """)


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM conversation_turns WHERE intent = 'opportunity_research') THEN
            RAISE EXCEPTION 'Cannot discard persisted opportunity research';
        END IF;
    END $$""")
    op.execute("""ALTER TABLE conversation_turns
        DROP CONSTRAINT ck_conversation_turns_research_report_bound,
        DROP CONSTRAINT ck_conversation_turns_research_audit_bound,
        DROP CONSTRAINT ck_conversation_turns_turn_intent,
        DROP COLUMN research_audit, DROP COLUMN research_report, DROP COLUMN intent""")
