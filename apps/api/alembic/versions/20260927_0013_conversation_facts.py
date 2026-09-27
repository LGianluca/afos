"""Human confirmation history for conversation data; no Rule Engine mapping."""

from alembic import op

revision = "20260927_0013"
down_revision = "20260927_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE conversation_fact_revisions (
            revision_id UUID CONSTRAINT pk_conversation_fact_revisions PRIMARY KEY,
            conversation_id UUID NOT NULL,
            field_key VARCHAR(40) NOT NULL,
            revision INTEGER NOT NULL,
            action VARCHAR(16) NOT NULL,
            value VARCHAR(1600),
            actor_user_id UUID NOT NULL,
            actor_display_name VARCHAR(200) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            reviewed_message_sequence BIGINT NOT NULL,
            source_report_turn_id UUID,
            source_message_id UUID,
            source_profile_index INTEGER,
            provenance JSONB NOT NULL,
            idempotency_key UUID NOT NULL,
            request_hash VARCHAR(64) NOT NULL,
            CONSTRAINT fk_conversation_fact_revisions_conversation_id_conversations
                FOREIGN KEY (conversation_id) REFERENCES conversations ON DELETE CASCADE,
            CONSTRAINT fk_conversation_fact_revisions_actor_user_id_users
                FOREIGN KEY (actor_user_id) REFERENCES users ON DELETE RESTRICT,
            CONSTRAINT uq_fact_revision UNIQUE (conversation_id, field_key, revision),
            CONSTRAINT uq_fact_revision_key UNIQUE (conversation_id, actor_user_id, idempotency_key),
            CONSTRAINT fk_fact_report_scope FOREIGN KEY (conversation_id, source_report_turn_id)
                REFERENCES conversation_turns (conversation_id, turn_id),
            CONSTRAINT fk_fact_message_scope FOREIGN KEY (conversation_id, source_message_id)
                REFERENCES conversation_messages (conversation_id, message_id),
            CONSTRAINT ck_conversation_fact_revisions_revision_bound
                CHECK (revision > 0 AND reviewed_message_sequence >= 0),
            CONSTRAINT ck_conversation_fact_revisions_field_key CHECK (field_key IN (
                'company_name', 'activity', 'company_size', 'registered_office', 'operating_site',
                'investment_location', 'territory_context', 'investment_description',
                'expense_description', 'investment_amount', 'timing')),
            CONSTRAINT ck_conversation_fact_revisions_action_value CHECK (
                (action = 'CONFIRM' AND value IS NOT NULL AND char_length(value) BETWEEN 1 AND 1600
                 AND octet_length(value) <= 6400) OR (action = 'REVOKE' AND value IS NULL)),
            CONSTRAINT ck_conversation_fact_revisions_source_scope CHECK (
                (source_report_turn_id IS NULL AND source_message_id IS NULL
                 AND source_profile_index IS NULL) OR
                (action = 'CONFIRM' AND source_report_turn_id IS NOT NULL
                 AND source_message_id IS NOT NULL AND source_profile_index IS NOT NULL
                 AND source_profile_index BETWEEN 0 AND 11)),
            CONSTRAINT ck_conversation_fact_revisions_request_hash
                CHECK (request_hash ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_conversation_fact_revisions_provenance_bound
                CHECK (jsonb_typeof(provenance) = 'object'
                       AND octet_length(provenance::text) <= 24000)
        )
    """)


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM conversation_fact_revisions) THEN
            RAISE EXCEPTION 'Cannot discard human confirmation history';
        END IF;
    END $$""")
    op.execute("DROP TABLE conversation_fact_revisions")
