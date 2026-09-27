"""Persist internal evaluation snapshots from explicitly mapped conversation facts."""

from alembic import op

revision = "20260927_0014"
down_revision = "20260927_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE conversation_evaluations (
            evaluation_id UUID CONSTRAINT pk_conversation_evaluations PRIMARY KEY,
            conversation_id UUID NOT NULL,
            actor_user_id UUID NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            idempotency_key UUID NOT NULL,
            request_hash VARCHAR(64) NOT NULL,
            summary JSONB NOT NULL,
            detail JSONB NOT NULL,
            artifact JSONB NOT NULL,
            artifact_sha256 VARCHAR(64) NOT NULL,
            CONSTRAINT fk_conversation_evaluations_conversation_id_conversations
                FOREIGN KEY (conversation_id) REFERENCES conversations ON DELETE CASCADE,
            CONSTRAINT fk_conversation_evaluations_actor_user_id_users
                FOREIGN KEY (actor_user_id) REFERENCES users ON DELETE RESTRICT,
            CONSTRAINT uq_conversation_evaluation_key
                UNIQUE (conversation_id, actor_user_id, idempotency_key),
            CONSTRAINT ck_conversation_evaluations_hashes
                CHECK (request_hash ~ '^[0-9a-f]{64}$' AND artifact_sha256 ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_conversation_evaluations_summary_bound
                CHECK (jsonb_typeof(summary) = 'object' AND octet_length(summary::text) <= 262144),
            CONSTRAINT ck_conversation_evaluations_detail_bound
                CHECK (jsonb_typeof(detail) = 'object' AND octet_length(detail::text) <= 4000000),
            CONSTRAINT ck_conversation_evaluations_artifact_bound
                CHECK (jsonb_typeof(artifact) = 'object' AND octet_length(artifact::text) <= 16000000)
        )
    """)
    op.execute("""CREATE INDEX ix_conversation_evaluation_history
        ON conversation_evaluations (conversation_id, created_at, evaluation_id)""")


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM conversation_evaluations) THEN
            RAISE EXCEPTION 'Cannot discard conversation evaluation history';
        END IF;
    END $$""")
    op.execute("DROP TABLE conversation_evaluations")
