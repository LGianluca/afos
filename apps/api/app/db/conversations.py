"""SQLAlchemy conversation adapter using the existing governed Project UoW."""

from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.conversations import Conversation, ConversationMessage
from app.db.projects import SQLAlchemyProjectTransaction
from app.db.session import acquire_session
from app.services.conversations import ConversationRecord, ConversationService, MessageRecord
from app.services.projects import ProjectValidationError


def _conversation(row: Conversation) -> ConversationRecord:
    return ConversationRecord(
        **{key: getattr(row, key) for key in ConversationRecord.__dataclass_fields__}
    )


def _message(row: ConversationMessage) -> MessageRecord:
    return MessageRecord(**{key: getattr(row, key) for key in MessageRecord.__dataclass_fields__})


class SQLAlchemyConversationTransaction(SQLAlchemyProjectTransaction):
    def creation(
        self, organization_id: UUID, workspace_id: UUID, user_id: UUID, key: UUID
    ) -> ConversationRecord | None:
        row = self._scalar(
            select(Conversation).where(
                Conversation.organization_id == organization_id,
                Conversation.workspace_id == workspace_id,
                Conversation.created_by_user_id == user_id,
                Conversation.idempotency_key == key,
            )
        )
        return None if row is None else _conversation(row)

    def add_conversation(self, record: ConversationRecord) -> None:
        self._add(Conversation(**asdict(record), next_sequence=1))
        self._flush()

    def conversation(
        self, organization_id: UUID, workspace_id: UUID, conversation_id: UUID, *, lock: bool
    ) -> ConversationRecord | None:
        statement = select(Conversation).where(
            Conversation.organization_id == organization_id,
            Conversation.workspace_id == workspace_id,
            Conversation.conversation_id == conversation_id,
        )
        if lock:
            statement = statement.with_for_update(of=Conversation)
        row = self._scalar(statement)
        return None if row is None else _conversation(row)

    def conversations(
        self, project_id: UUID, after: UUID | None, limit: int
    ) -> tuple[ConversationRecord, ...]:
        statement = select(Conversation).where(Conversation.project_id == project_id)
        if after is not None:
            statement = statement.where(Conversation.conversation_id > after)
        return tuple(
            _conversation(row)
            for row in self._scalars(statement.order_by(Conversation.conversation_id).limit(limit))
        )

    def sent_message(self, conversation_id: UUID, user_id: UUID, key: UUID) -> MessageRecord | None:
        row = self._scalar(
            select(ConversationMessage).where(
                ConversationMessage.conversation_id == conversation_id,
                ConversationMessage.created_by_user_id == user_id,
                ConversationMessage.idempotency_key == key,
            )
        )
        return None if row is None else _message(row)

    def append_message(
        self,
        conversation_id: UUID,
        message_id: UUID,
        user_id: UUID,
        key: UUID,
        content: str,
        request_hash: str,
        now: datetime,
    ) -> MessageRecord:
        row = self._scalar(
            select(Conversation)
            .where(Conversation.conversation_id == conversation_id)
            .with_for_update(of=Conversation)
        )
        message = MessageRecord(
            message_id, conversation_id, row.next_sequence, content, user_id, now, key, request_hash
        )
        row.next_sequence += 1
        self._add(ConversationMessage(**asdict(message), role="user"))
        self._flush()
        return message

    def messages(
        self, conversation_id: UUID, after: UUID | None, limit: int
    ) -> tuple[MessageRecord, ...]:
        statement = select(ConversationMessage).where(
            ConversationMessage.conversation_id == conversation_id
        )
        if after is not None:
            cursor = self._scalar(statement.where(ConversationMessage.message_id == after))
            if cursor is None:
                raise ProjectValidationError("conversation cursor is invalid")
            statement = statement.where(ConversationMessage.sequence > cursor.sequence)
        return tuple(
            _message(row)
            for row in self._scalars(statement.order_by(ConversationMessage.sequence).limit(limit))
        )


def create_conversation_service(session_factory: Callable[[], Session]) -> ConversationService:
    if not callable(session_factory):
        raise TypeError("conversation session factory is not callable")
    return ConversationService(
        lambda: SQLAlchemyConversationTransaction(acquire_session(session_factory))
    )
