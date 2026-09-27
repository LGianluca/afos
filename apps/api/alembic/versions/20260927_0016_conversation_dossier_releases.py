"""Store explicit human releases and the exact exported HTML copy."""

from alembic import op

revision = "20260927_0016"
down_revision = "20260927_0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE conversation_dossier_releases (
            release_id UUID CONSTRAINT pk_conversation_dossier_releases PRIMARY KEY,
            evaluation_id UUID NOT NULL,
            review_id UUID NOT NULL,
            actor_user_id UUID NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            idempotency_key UUID NOT NULL,
            request_hash VARCHAR(64) NOT NULL,
            summary JSONB NOT NULL,
            content JSONB NOT NULL,
            review JSONB NOT NULL,
            html TEXT NOT NULL,
            export_sha256 VARCHAR(64) NOT NULL,
            CONSTRAINT fk_dossier_release_evaluation
                FOREIGN KEY (evaluation_id) REFERENCES conversation_evaluations ON DELETE CASCADE,
            CONSTRAINT fk_dossier_release_review
                FOREIGN KEY (review_id) REFERENCES conversation_dossier_reviews ON DELETE CASCADE,
            CONSTRAINT fk_dossier_release_actor
                FOREIGN KEY (actor_user_id) REFERENCES users ON DELETE RESTRICT,
            CONSTRAINT uq_dossier_release_review UNIQUE (evaluation_id, review_id),
            CONSTRAINT uq_dossier_release_key UNIQUE (evaluation_id, actor_user_id, idempotency_key),
            CONSTRAINT ck_conversation_dossier_releases_hashes
                CHECK (request_hash ~ '^[0-9a-f]{64}$' AND export_sha256 ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_conversation_dossier_releases_summary_bound
                CHECK (jsonb_typeof(summary) = 'object' AND octet_length(summary::text) <= 80000),
            CONSTRAINT ck_conversation_dossier_releases_content_bound
                CHECK (jsonb_typeof(content) = 'object' AND octet_length(content::text) <= 6000000),
            CONSTRAINT ck_conversation_dossier_releases_review_bound
                CHECK (jsonb_typeof(review) = 'object' AND octet_length(review::text) <= 80000),
            CONSTRAINT ck_conversation_dossier_releases_html_bound
                CHECK (octet_length(html) > 0 AND octet_length(html) <= 6000000)
        )
    """)
    op.execute("""CREATE INDEX ix_dossier_release_history
        ON conversation_dossier_releases (evaluation_id, created_at, release_id)""")


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM conversation_dossier_releases) THEN
            RAISE EXCEPTION 'Cannot discard released dossier copies';
        END IF;
    END $$""")
    op.execute("DROP TABLE conversation_dossier_releases")
