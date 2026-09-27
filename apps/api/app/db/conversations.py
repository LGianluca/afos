"""SQLAlchemy conversation adapter using the existing governed Project UoW."""

from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from app.db.intake import _document, _dossier
from app.db.models.conversation_dossier_release import ConversationDossierRelease
from app.db.models.conversation_dossier_review import ConversationDossierReview
from app.db.models.conversation_evaluation import ConversationEvaluation
from app.db.models.conversation_facts import ConversationFactRevision
from app.db.models.conversations import (
    Conversation,
    ConversationMessage,
    ConversationTurn,
    ConversationTurnAttempt,
)
from app.db.models.document import Document
from app.db.models.document import DocumentStatus as DbDocumentStatus
from app.db.models.dossier import Dossier
from app.db.models.user import User
from app.db.projects import SQLAlchemyProjectTransaction
from app.db.session import acquire_session
from app.services.conversation_dossier import DossierReviewRecord
from app.services.conversation_dossier_release import ConversationDossierReleaseService, DossierReleaseRecord
from app.services.conversation_evaluation import ConversationEvaluationRecord
from app.services.conversation_facts import FactReportRecord, FactRevisionRecord
from app.services.conversation_orchestrator import (
    AttemptRecord,
    ConversationTurnService,
    TurnRecord,
)
from app.services.conversations import ConversationRecord, ConversationService, MessageRecord
from app.services.llm_provider import LLMMessage
from app.services.projects import ProjectConflictError, ProjectValidationError


def _conversation(row: Conversation) -> ConversationRecord:
    return ConversationRecord(
        **{key: getattr(row, key) for key in ConversationRecord.__dataclass_fields__}
    )


def _message(row: ConversationMessage) -> MessageRecord:
    return MessageRecord(**{key: getattr(row, key) for key in MessageRecord.__dataclass_fields__})


class SQLAlchemyConversationTransaction(SQLAlchemyProjectTransaction):
    def dossier_release_replay(self, evaluation_id, user_id, key):
        return self._record(self._scalar(select(ConversationDossierRelease).where(
            ConversationDossierRelease.evaluation_id == evaluation_id,
            ConversationDossierRelease.actor_user_id == user_id,
            ConversationDossierRelease.idempotency_key == key,
        )), DossierReleaseRecord)

    def dossier_release_for_review(self, evaluation_id, review_id):
        return self._scalar(select(ConversationDossierRelease.release_id).where(
            ConversationDossierRelease.evaluation_id == evaluation_id,
            ConversationDossierRelease.review_id == review_id,
        ))

    def dossier_release_read(self, evaluation_id, release_id):
        return self._record(self._scalar(select(ConversationDossierRelease).where(
            ConversationDossierRelease.evaluation_id == evaluation_id,
            ConversationDossierRelease.release_id == release_id,
        )), DossierReleaseRecord)

    def dossier_release_history(self, evaluation_id, after, limit):
        statement = select(ConversationDossierRelease.summary).where(
            ConversationDossierRelease.evaluation_id == evaluation_id,
        )
        if after is not None:
            cursor = self._scalar(select(ConversationDossierRelease.created_at).where(
                ConversationDossierRelease.evaluation_id == evaluation_id,
                ConversationDossierRelease.release_id == after,
            ))
            if cursor is None:
                raise ProjectValidationError("release cursor is invalid")
            statement = statement.where(tuple_(ConversationDossierRelease.created_at,
                                               ConversationDossierRelease.release_id) < tuple_(cursor, after))
        return self._scalars(statement.order_by(ConversationDossierRelease.created_at.desc(),
                                                ConversationDossierRelease.release_id.desc()).limit(limit))

    def add_dossier_release(self, record):
        self._add(ConversationDossierRelease(**asdict(record)))
        self._flush()

    def dossier_review_current(self, evaluation_id):
        return self._record(self._scalar(select(ConversationDossierReview).where(
            ConversationDossierReview.evaluation_id == evaluation_id,
        ).order_by(ConversationDossierReview.revision.desc()).limit(1)), DossierReviewRecord)

    def dossier_review_replay(self, evaluation_id, user_id, key):
        return self._record(self._scalar(select(ConversationDossierReview).where(
            ConversationDossierReview.evaluation_id == evaluation_id,
            ConversationDossierReview.actor_user_id == user_id,
            ConversationDossierReview.idempotency_key == key,
        )), DossierReviewRecord)

    def dossier_review_history(self, evaluation_id, after, limit):
        statement = select(ConversationDossierReview).where(
            ConversationDossierReview.evaluation_id == evaluation_id,
        )
        if after is not None:
            cursor = self._scalar(statement.where(ConversationDossierReview.review_id == after))
            if cursor is None:
                raise ProjectValidationError("review cursor is invalid")
            statement = statement.where(ConversationDossierReview.revision < cursor.revision)
        return tuple(self._record(row, DossierReviewRecord) for row in self._scalars(
            statement.order_by(ConversationDossierReview.revision.desc()).limit(limit)
        ))

    def add_dossier_review(self, record):
        self._add(ConversationDossierReview(**asdict(record)))
        self._flush()

    def evaluation_dossier(self, organization_id, workspace_id, project_id, dossier_id):
        row = self._scalar(select(Dossier).where(
            Dossier.organization_id == organization_id, Dossier.workspace_id == workspace_id,
            Dossier.project_id == project_id, Dossier.dossier_id == dossier_id,
        ).with_for_update(of=Dossier))
        return _dossier(row) if row else None

    def evaluation_documents(self, organization_id, workspace_id, project_id, dossier_id, limit):
        rows = self._scalars(select(Document).where(
            Document.organization_id == organization_id, Document.workspace_id == workspace_id,
            Document.project_id == project_id, Document.dossier_id == dossier_id,
            Document.status == DbDocumentStatus.AVAILABLE, Document.media_type == "application/pdf",
            Document.storage_bucket.is_not(None), Document.storage_bucket != "",
            Document.storage_key.is_not(None), Document.storage_key != "", Document.byte_size > 0,
        ).order_by(Document.document_id).limit(limit).with_for_update(of=Document))
        return tuple(_document(row) for row in rows)

    def evaluation_replay(self, conversation_id, user_id, key):
        return self._record(self._scalar(select(ConversationEvaluation).where(
            ConversationEvaluation.conversation_id == conversation_id,
            ConversationEvaluation.actor_user_id == user_id,
            ConversationEvaluation.idempotency_key == key,
        )), ConversationEvaluationRecord)

    def evaluation_read(self, conversation_id, evaluation_id):
        return self._record(self._scalar(select(ConversationEvaluation).where(
            ConversationEvaluation.conversation_id == conversation_id,
            ConversationEvaluation.evaluation_id == evaluation_id,
        )), ConversationEvaluationRecord)

    def evaluation_history(self, conversation_id, after, limit):
        statement = select(ConversationEvaluation.summary).where(
            ConversationEvaluation.conversation_id == conversation_id,
        )
        if after is not None:
            # The cursor is scoped; history reads only summaries, not private artifacts.
            created_at = self._scalar(select(ConversationEvaluation.created_at).where(
                ConversationEvaluation.conversation_id == conversation_id,
                ConversationEvaluation.evaluation_id == after,
            ))
            if created_at is None:
                raise ProjectValidationError("evaluation cursor is invalid")
            statement = statement.where(
                tuple_(ConversationEvaluation.created_at, ConversationEvaluation.evaluation_id)
                < tuple_(created_at, after)
            )
        return tuple(self._scalars(statement.order_by(
            ConversationEvaluation.created_at.desc(), ConversationEvaluation.evaluation_id.desc(),
        ).limit(limit)))

    def add_evaluation(self, record):
        self._add(ConversationEvaluation(**asdict(record)))
        self._flush()

    def fact_reports(self, conversation_id, limit):
        rows = self._scalars(select(ConversationTurn).where(
            ConversationTurn.conversation_id == conversation_id,
            ConversationTurn.intent == "opportunity_research",
            ConversationTurn.status == "SUCCEEDED", ConversationTurn.research_report.is_not(None),
        ).order_by(ConversationTurn.input_sequence.desc()).limit(limit))
        return tuple(FactReportRecord(r.turn_id, r.input_sequence, r.research_report) for r in rows)

    def fact_report(self, conversation_id, turn_id):
        row = self._scalar(select(ConversationTurn).where(
            ConversationTurn.conversation_id == conversation_id, ConversationTurn.turn_id == turn_id,
            ConversationTurn.intent == "opportunity_research",
            ConversationTurn.status == "SUCCEEDED", ConversationTurn.research_report.is_not(None),
        ))
        return FactReportRecord(row.turn_id, row.input_sequence, row.research_report) if row else None

    def fact_messages(self, conversation_id, ids):
        return tuple(_message(row) for row in self._scalars(select(ConversationMessage).where(
            ConversationMessage.conversation_id == conversation_id,
            ConversationMessage.role == "user", ConversationMessage.message_id.in_(ids),
        )))

    def fact_user_names(self, ids):
        return {row.user_id: row.display_name for row in self._scalars(
            select(User).where(User.user_id.in_(ids))
        )}

    def fact_current(self, conversation_id, field_key):
        return self._record(self._scalar(select(ConversationFactRevision).where(
            ConversationFactRevision.conversation_id == conversation_id,
            ConversationFactRevision.field_key == field_key,
        ).order_by(ConversationFactRevision.revision.desc()).limit(1)), FactRevisionRecord)

    def fact_replay(self, conversation_id, user_id, key):
        return self._record(self._scalar(select(ConversationFactRevision).where(
            ConversationFactRevision.conversation_id == conversation_id,
            ConversationFactRevision.actor_user_id == user_id,
            ConversationFactRevision.idempotency_key == key,
        )), FactRevisionRecord)

    def fact_history(self, conversation_id, field_key, after, limit):
        statement = select(ConversationFactRevision).where(
            ConversationFactRevision.conversation_id == conversation_id,
            ConversationFactRevision.field_key == field_key,
        )
        if after is not None:
            cursor = self._scalar(statement.where(ConversationFactRevision.revision_id == after))
            if cursor is None:
                raise ProjectValidationError("fact cursor is invalid")
            statement = statement.where(ConversationFactRevision.revision < cursor.revision)
        return tuple(self._record(row, FactRevisionRecord) for row in self._scalars(
            statement.order_by(ConversationFactRevision.revision.desc()).limit(limit)
        ))

    def add_fact_revision(self, record):
        self._add(ConversationFactRevision(**asdict(record)))
        self._flush()

    def prior_report(self, conversation_id, before_sequence):
        row = self._scalar(
            select(ConversationTurn)
            .where(ConversationTurn.conversation_id == conversation_id,
                   ConversationTurn.input_sequence < before_sequence,
                   ConversationTurn.status == "SUCCEEDED",
                   ConversationTurn.research_report.is_not(None))
            .order_by(ConversationTurn.input_sequence.desc()).limit(1)
        )
        return self._record(row, TurnRecord)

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
        self._add(ConversationMessage(**asdict(message)))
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

    def require_no_active_turn(self, conversation_id, except_turn_id=None):
        statement = select(ConversationTurn).where(
            ConversationTurn.conversation_id == conversation_id,
            ConversationTurn.status.in_(("PENDING", "RUNNING")),
        )
        if except_turn_id is not None:
            statement = statement.where(ConversationTurn.turn_id != except_turn_id)
        if self._scalar(statement) is not None:
            raise ProjectConflictError("resource conflict")

    @staticmethod
    def _record(row, record_type):
        return (
            None
            if row is None
            else record_type(**{key: getattr(row, key) for key in record_type.__dataclass_fields__})
        )

    def turn_for_message(self, message_id):
        return self._record(
            self._scalar(
                select(ConversationTurn).where(ConversationTurn.input_message_id == message_id)
            ),
            TurnRecord,
        )

    def turn(self, conversation_id, turn_id):
        return self._record(
            self._scalar(
                select(ConversationTurn).where(
                    ConversationTurn.conversation_id == conversation_id,
                    ConversationTurn.turn_id == turn_id,
                )
            ),
            TurnRecord,
        )

    def turns(self, conversation_id, after, limit):
        statement = select(ConversationTurn).where(
            ConversationTurn.conversation_id == conversation_id
        )
        if after is not None:
            cursor = self.turn(conversation_id, after)
            if cursor is None:
                raise ProjectValidationError("conversation cursor is invalid")
            statement = statement.where(ConversationTurn.input_sequence < cursor.input_sequence)
        return tuple(
            self._record(row, TurnRecord)
            for row in self._scalars(
                statement.order_by(ConversationTurn.input_sequence.desc()).limit(limit)
            )
        )

    def expired_turns(self, conversation_id, now):
        return tuple(
            self._record(row, TurnRecord)
            for row in self._scalars(
                select(ConversationTurn).where(
                    ConversationTurn.conversation_id == conversation_id,
                    ConversationTurn.status.in_(("PENDING", "RUNNING")),
                    ConversationTurn.deadline_at <= now,
                )
            )
        )

    def _put_record(self, model, record, field):
        row = self._scalar(select(model).where(getattr(model, field) == getattr(record, field)))
        if row is None:
            self._add(model(**asdict(record)))
        else:
            for key, value in asdict(record).items():
                setattr(row, key, value)
        self._flush()

    def put_turn(self, record):
        self._put_record(ConversationTurn, record, "turn_id")

    def attempt(self, turn_id, key):
        return self._record(
            self._scalar(
                select(ConversationTurnAttempt).where(
                    ConversationTurnAttempt.turn_id == turn_id,
                    ConversationTurnAttempt.idempotency_key == key,
                )
            ),
            AttemptRecord,
        )

    def current_attempt(self, turn_id):
        return self._record(
            self._scalar(
                select(ConversationTurnAttempt)
                .where(ConversationTurnAttempt.turn_id == turn_id)
                .order_by(ConversationTurnAttempt.number.desc())
                .limit(1)
            ),
            AttemptRecord,
        )

    def put_attempt(self, record):
        self._put_record(ConversationTurnAttempt, record, "attempt_id")

    def context(self, conversation_id, sequence, limit):
        rows = self._scalars(
            select(ConversationMessage)
            .where(
                ConversationMessage.conversation_id == conversation_id,
                ConversationMessage.sequence <= sequence,
                ConversationMessage.role.in_(("user", "assistant")),
            )
            .order_by(ConversationMessage.sequence.desc())
            .limit(limit)
        )
        return tuple(
            LLMMessage(row.role, row.content, str(row.message_id)) for row in reversed(tuple(rows))
        )

    def latest_sequence(self, conversation_id):
        row = self._scalar(
            select(Conversation).where(Conversation.conversation_id == conversation_id)
        )
        return row.next_sequence - 1

    def append_assistant(self, turn, attempt, content, now):
        row = self._scalar(
            select(Conversation)
            .where(Conversation.conversation_id == turn.conversation_id)
            .with_for_update(of=Conversation)
        )
        self._add(
            ConversationMessage(
                message_id=uuid4(),
                conversation_id=turn.conversation_id,
                sequence=row.next_sequence,
                content=content,
                role="assistant",
                created_by_user_id=None,
                created_at=now,
                idempotency_key=attempt.attempt_id,
                request_hash=sha256(content.encode()).hexdigest(),
                turn_id=turn.turn_id,
                attempt_id=attempt.attempt_id,
                producer="afos-orchestrator-v0",
            )
        )
        row.next_sequence += 1
        self._flush()


def create_conversation_service(session_factory: Callable[[], Session]) -> ConversationService:
    if not callable(session_factory):
        raise TypeError("conversation session factory is not callable")
    return ConversationTurnService(
        lambda: SQLAlchemyConversationTransaction(acquire_session(session_factory))
    )


def create_conversation_evaluation_service(session_factory, registry_provider=None):
    if not callable(session_factory):
        raise TypeError("conversation session factory is not callable")
    return ConversationDossierReleaseService(
        lambda: SQLAlchemyConversationTransaction(acquire_session(session_factory)), registry_provider,
    )
