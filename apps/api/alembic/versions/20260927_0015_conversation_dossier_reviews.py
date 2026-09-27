"""Persist human reviews without altering the evaluated dossier or releasing it."""

from alembic import op

revision = "20260927_0015"
down_revision = "20260927_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE conversation_dossier_reviews (
            review_id UUID CONSTRAINT pk_conversation_dossier_reviews PRIMARY KEY,
            evaluation_id UUID NOT NULL,
            revision INTEGER NOT NULL,
            content_sha256 VARCHAR(64) NOT NULL,
            decision VARCHAR(20) NOT NULL,
            notes TEXT NOT NULL,
            human_confirmed BOOLEAN NOT NULL,
            actor_user_id UUID NOT NULL,
            actor_display_name TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            idempotency_key UUID NOT NULL,
            request_hash VARCHAR(64) NOT NULL,
            CONSTRAINT fk_dossier_review_evaluation
                FOREIGN KEY (evaluation_id) REFERENCES conversation_evaluations ON DELETE CASCADE,
            CONSTRAINT fk_dossier_review_actor
                FOREIGN KEY (actor_user_id) REFERENCES users ON DELETE RESTRICT,
            CONSTRAINT uq_conversation_dossier_review_revision UNIQUE (evaluation_id, revision),
            CONSTRAINT uq_conversation_dossier_review_key
                UNIQUE (evaluation_id, actor_user_id, idempotency_key),
            CONSTRAINT ck_conversation_dossier_reviews_revision_positive CHECK (revision > 0),
            CONSTRAINT ck_conversation_dossier_reviews_decision_allowed
                CHECK (decision IN ('REVIEWED', 'CHANGES_REQUESTED')),
            CONSTRAINT ck_conversation_dossier_reviews_human_confirmed CHECK (human_confirmed = true),
            CONSTRAINT ck_conversation_dossier_reviews_notes_bound
                CHECK (length(btrim(notes)) > 0 AND char_length(notes) <= 2000
                    AND octet_length(notes) <= 8000),
            CONSTRAINT ck_conversation_dossier_reviews_hashes
                CHECK (content_sha256 ~ '^[0-9a-f]{64}$' AND request_hash ~ '^[0-9a-f]{64}$')
        )
    """)


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM conversation_dossier_reviews) THEN
            RAISE EXCEPTION 'Cannot discard human dossier review history';
        END IF;
    END $$""")
    op.execute("DROP TABLE conversation_dossier_reviews")
