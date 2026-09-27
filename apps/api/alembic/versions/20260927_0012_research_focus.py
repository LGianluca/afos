"""Persist the report/opportunity chosen for a conversation follow-up."""

from alembic import op

revision = "20260927_0012"
down_revision = "20260907_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE conversation_turns
        ADD COLUMN research_report_turn_id UUID,
        ADD COLUMN research_opportunity_index INTEGER,
        ADD CONSTRAINT fk_turn_research_focus_scope
            FOREIGN KEY (conversation_id, research_report_turn_id)
            REFERENCES conversation_turns (conversation_id, turn_id),
        ADD CONSTRAINT ck_conversation_turns_research_focus CHECK (
            (research_report_turn_id IS NULL AND research_opportunity_index IS NULL) OR
            (intent = 'conversation' AND research_report_turn_id IS NOT NULL
             AND research_report_turn_id <> turn_id
             AND (research_opportunity_index IS NULL OR research_opportunity_index BETWEEN 0 AND 2))
        )
    """)


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM conversation_turns WHERE research_report_turn_id IS NOT NULL) THEN
            RAISE EXCEPTION 'Cannot discard persisted research focus';
        END IF;
    END $$""")
    op.execute("""ALTER TABLE conversation_turns
        DROP CONSTRAINT fk_turn_research_focus_scope,
        DROP CONSTRAINT ck_conversation_turns_research_focus,
        DROP COLUMN research_opportunity_index,
        DROP COLUMN research_report_turn_id""")
