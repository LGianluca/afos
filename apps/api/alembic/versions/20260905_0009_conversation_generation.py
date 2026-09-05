"""Conversation generation turns and server provenance. Refuse lossy downgrade."""

from alembic import op

revision = "20260905_0009"
down_revision = "20260905_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE conversation_messages DROP CONSTRAINT ck_conversation_messages_user_role_only
    """)
    op.execute("""
        ALTER TABLE conversation_messages ALTER COLUMN created_by_user_id DROP NOT NULL
    """)
    op.execute("""
        ALTER TABLE conversation_messages ADD COLUMN turn_id UUID, ADD COLUMN attempt_id
            UUID, ADD COLUMN producer VARCHAR(64)
    """)
    op.execute("""
        ALTER TABLE conversation_messages ADD CONSTRAINT uq_message_scope UNIQUE
            (conversation_id, message_id)
    """)
    op.execute("""
        CREATE TABLE conversation_turns (
            turn_id UUID NOT NULL,
            conversation_id UUID NOT NULL,
            input_message_id UUID NOT NULL,
            input_sequence BIGINT NOT NULL,
            requested_by_user_id UUID NOT NULL,
            status VARCHAR(16) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            deadline_at TIMESTAMP WITH TIME ZONE NOT NULL,
            attempt_count INTEGER NOT NULL,
            error_code VARCHAR(40),
            CONSTRAINT pk_conversation_turns PRIMARY KEY (turn_id),
        CONSTRAINT fk_conversation_turns_conversation_id_conversation_messages FOREIGN
            KEY(conversation_id, input_message_id) REFERENCES conversation_messages
            (conversation_id, message_id),
            CONSTRAINT uq_turn_input UNIQUE (input_message_id),
            CONSTRAINT uq_turn_scope UNIQUE (conversation_id, turn_id),
        CONSTRAINT ck_conversation_turns_turn_status CHECK (status IN ('PENDING', 'RUNNING',
            'SUCCEEDED', 'FAILED')),
            CONSTRAINT ck_conversation_turns_attempt_count CHECK (attempt_count BETWEEN 0 AND 3),
            CONSTRAINT ck_conversation_turns_input_sequence CHECK (input_sequence > 0),
        CONSTRAINT fk_conversation_turns_conversation_id_conversations FOREIGN
            KEY(conversation_id) REFERENCES conversations (conversation_id) ON DELETE
            CASCADE,
        CONSTRAINT fk_conversation_turns_requested_by_user_id_users FOREIGN
            KEY(requested_by_user_id) REFERENCES users (user_id)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_active_conversation_turn ON conversation_turns
            (conversation_id) WHERE status IN ('PENDING', 'RUNNING')
    """)
    op.execute("""
        CREATE TABLE conversation_turn_attempts (
            attempt_id UUID NOT NULL,
            turn_id UUID NOT NULL,
            conversation_id UUID NOT NULL,
            idempotency_key UUID NOT NULL,
            number INTEGER NOT NULL,
            requested_by_user_id UUID NOT NULL,
            claim_token UUID NOT NULL,
            status VARCHAR(16) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            deadline_at TIMESTAMP WITH TIME ZONE NOT NULL,
            model VARCHAR(200),
            prompt_version VARCHAR(64) NOT NULL,
            context_max_sequence BIGINT NOT NULL,
            context_messages INTEGER NOT NULL,
            context_characters INTEGER NOT NULL,
            max_output_tokens INTEGER NOT NULL,
            timeout_seconds INTEGER NOT NULL,
            error_code VARCHAR(40),
            resolved_model VARCHAR(200),
            provider_request_id VARCHAR(200),
            input_tokens BIGINT,
            output_tokens BIGINT,
            duration_ms BIGINT,
            CONSTRAINT pk_conversation_turn_attempts PRIMARY KEY (attempt_id),
        CONSTRAINT fk_conversation_turn_attempts_conversation_id_conversat_971e FOREIGN
            KEY(conversation_id, turn_id) REFERENCES conversation_turns (conversation_id,
            turn_id) ON DELETE CASCADE,
            CONSTRAINT uq_attempt_scope UNIQUE (conversation_id, turn_id, attempt_id),
            CONSTRAINT uq_attempt_key UNIQUE (turn_id, idempotency_key),
            CONSTRAINT uq_attempt_number UNIQUE (turn_id, number),
            CONSTRAINT uq_attempt_claim UNIQUE (claim_token),
        CONSTRAINT ck_conversation_turn_attempts_attempt_status CHECK (status IN ('RUNNING',
            'SUCCEEDED', 'FAILED')),
            CONSTRAINT ck_conversation_turn_attempts_attempt_number CHECK (number BETWEEN 1 AND 3),
        CONSTRAINT fk_conversation_turn_attempts_requested_by_user_id_users FOREIGN
            KEY(requested_by_user_id) REFERENCES users (user_id)
        )
    """)
    op.execute("""
        ALTER TABLE conversation_messages ADD CONSTRAINT
            ck_conversation_messages_role_provenance CHECK ((role = 'user' AND
            created_by_user_id IS NOT NULL AND turn_id IS NULL AND attempt_id IS NULL AND
            producer IS NULL) OR (role IN ('assistant', 'tool') AND created_by_user_id IS
            NULL AND turn_id IS NOT NULL AND attempt_id IS NOT NULL AND producer IS NOT NULL
            AND producer = 'afos-orchestrator-v0'))
    """)
    op.execute("""
        ALTER TABLE conversation_messages ADD CONSTRAINT fk_message_attempt_scope FOREIGN
            KEY(conversation_id, turn_id, attempt_id) REFERENCES conversation_turn_attempts
            (conversation_id, turn_id, attempt_id)
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_assistant_turn ON conversation_messages (turn_id) WHERE role
            = 'assistant'
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM conversation_turns)
               OR EXISTS (SELECT 1 FROM conversation_messages WHERE role <> 'user') THEN
                RAISE EXCEPTION 'Conversation generation data prevents lossless downgrade';
            END IF;
        END $$
    """)
    op.drop_constraint("fk_message_attempt_scope", "conversation_messages", type_="foreignkey")
    op.drop_constraint(
        op.f("ck_conversation_messages_role_provenance"), "conversation_messages", type_="check"
    )
    op.drop_index("uq_assistant_turn", table_name="conversation_messages")
    op.drop_table("conversation_turn_attempts")
    op.drop_table("conversation_turns")
    op.drop_constraint("uq_message_scope", "conversation_messages", type_="unique")
    for column in ("turn_id", "attempt_id", "producer"):
        op.drop_column("conversation_messages", column)
    op.execute("ALTER TABLE conversation_messages ALTER COLUMN created_by_user_id SET NOT NULL")
    op.create_check_constraint("user_role_only", "conversation_messages", "role = 'user'")
