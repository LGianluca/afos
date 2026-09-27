"""Persistent conversation boundary. No provider calls or process-local memory."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from typing import Protocol
from uuid import UUID

from app.persistence.unit_of_work import unit_of_work_scope
from app.services.projects import (
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectPage,
    ProjectPermission,
    ProjectRecord,
    ProjectService,
    ProjectStatus,
    ProjectTransaction,
    ProjectValidationError,
    normalize_project_name,
)
from app.services.tenancy import Actor


@dataclass(frozen=True, slots=True, repr=False)
class ConversationRecord:
    conversation_id: UUID
    organization_id: UUID
    workspace_id: UUID
    project_id: UUID
    created_by_user_id: UUID
    created_at: datetime
    idempotency_key: UUID
    request_hash: str


@dataclass(frozen=True, slots=True, repr=False)
class MessageRecord:
    message_id: UUID
    conversation_id: UUID
    sequence: int
    content: str
    created_by_user_id: UUID | None
    created_at: datetime
    idempotency_key: UUID
    request_hash: str
    role: str = "user"
    turn_id: UUID | None = None
    attempt_id: UUID | None = None
    producer: str | None = None


class ConversationTransaction(ProjectTransaction, Protocol):
    def require_no_active_turn(
        self, conversation_id: UUID, except_turn_id: UUID | None = None
    ) -> None: ...
    def creation(
        self, organization_id: UUID, workspace_id: UUID, user_id: UUID, key: UUID
    ) -> ConversationRecord | None: ...
    def add_conversation(self, record: ConversationRecord) -> None: ...
    def conversation(
        self, organization_id: UUID, workspace_id: UUID, conversation_id: UUID, *, lock: bool
    ) -> ConversationRecord | None: ...
    def conversations(
        self, project_id: UUID, after: UUID | None, limit: int
    ) -> tuple[ConversationRecord, ...]: ...
    def sent_message(
        self, conversation_id: UUID, user_id: UUID, key: UUID
    ) -> MessageRecord | None: ...
    def append_message(
        self,
        conversation_id: UUID,
        message_id: UUID,
        user_id: UUID,
        key: UUID,
        content: str,
        request_hash: str,
        now: datetime,
    ) -> MessageRecord: ...
    def messages(
        self, conversation_id: UUID, after: UUID | None, limit: int
    ) -> tuple[MessageRecord, ...]: ...


class ConversationService(ProjectService):
    """Reuse authoritative Project policy inside a single UoW, including auto-create.

    Future orchestration may consume the returned immutable records AFTER commit.
    It must open fresh authorized operations; no transaction crosses a provider call.
    """

    @contextmanager
    def _scope(self, actor: Actor, organization_id: UUID, workspace_id: UUID, *,
               write: bool, lock: bool = False):
        self._require_actor(actor)
        self._uuid(organization_id)
        self._uuid(workspace_id)
        now = self._now()
        # A consistent read can acquire the normal lock hierarchy without
        # promoting the caller's permission from READ_PROJECT to UPDATE_PROJECT.
        lock = write or lock
        with unit_of_work_scope(self._transaction_factory) as tx:
            self._require_principal(tx, actor, now, lock=lock)
            access = self._workspace_access(tx, actor, organization_id, workspace_id, lock=lock)
            self._require_permission(
                access,
                ProjectPermission.UPDATE_PROJECT if write else ProjectPermission.READ_PROJECT,
            )
            yield tx, now, access

    def create_conversation(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        idempotency_key: UUID,
        project_id: UUID | None = None,
    ) -> ConversationRecord:
        self._uuid(idempotency_key)
        if project_id is not None:
            self._uuid(project_id)
        fingerprint = sha256(f"conversation/v1:{project_id}".encode()).hexdigest()
        with self._scope(actor, organization_id, workspace_id, write=True) as (tx, now, access):
            # The existing User -> Session -> Organization -> Workspace locks serialize
            # same-key retries, including requests from different sessions of one user.
            previous = tx.creation(organization_id, workspace_id, actor.user_id, idempotency_key)
            if previous is not None:
                self._same_payload(previous.request_hash, fingerprint)
                self._project(tx, organization_id, workspace_id, previous.project_id, lock=True)
                return previous
            if project_id is None:
                self._require_permission(access, ProjectPermission.CREATE_PROJECT)
                project_id = self._new_id()
                name, normalized = normalize_project_name(f"Nuova conversazione {project_id}")
                tx.create_project(
                    ProjectRecord(
                        project_id,
                        organization_id,
                        workspace_id,
                        name,
                        normalized,
                        ProjectStatus.ACTIVE,
                        actor.user_id,
                        now,
                        now,
                    )
                )
            else:
                self._require_active(
                    self._project(tx, organization_id, workspace_id, project_id, lock=True)
                )
            record = ConversationRecord(
                self._new_id(),
                organization_id,
                workspace_id,
                project_id,
                actor.user_id,
                now,
                idempotency_key,
                fingerprint,
            )
            tx.add_conversation(record)
            return record

    def list_conversations(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        *,
        after: UUID | None = None,
        limit: int = 50,
    ) -> ProjectPage[ConversationRecord]:
        self._uuid(project_id)
        after, limit = self._page_input(after, limit)
        with self._scope(actor, organization_id, workspace_id, write=False) as (tx, _, _access):
            self._project(tx, organization_id, workspace_id, project_id, lock=False)
            rows = tx.conversations(project_id, after, limit + 1)
            return self._conversation_page(rows, limit, "conversation_id")

    def _read_conversation(
        self,
        tx: ConversationTransaction,
        organization_id: UUID,
        workspace_id: UUID,
        conversation_id: UUID,
        *,
        write: bool,
    ) -> ConversationRecord:
        self._uuid(conversation_id)
        # Read scoped linkage first, then obey Project -> Conversation locking order.
        record = tx.conversation(organization_id, workspace_id, conversation_id, lock=False)
        if record is None:
            raise ProjectNotFoundError("resource not found")
        project = self._project(tx, organization_id, workspace_id, record.project_id, lock=write)
        if write:
            self._require_active(project)
            record = tx.conversation(organization_id, workspace_id, conversation_id, lock=True)
            if record is None:
                raise ProjectNotFoundError("resource not found")
        return record

    def get_conversation(
        self, actor: Actor, organization_id: UUID, workspace_id: UUID, conversation_id: UUID
    ) -> ConversationRecord:
        with self._scope(actor, organization_id, workspace_id, write=False) as (tx, _, _access):
            return self._read_conversation(
                tx, organization_id, workspace_id, conversation_id, write=False
            )

    def save_user_message(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        conversation_id: UUID,
        idempotency_key: UUID,
        content: str,
    ) -> MessageRecord:
        self._uuid(idempotency_key)
        self._validate_content(content)
        fingerprint = sha256(content.encode("utf-8")).hexdigest()
        with self._scope(actor, organization_id, workspace_id, write=True) as (tx, now, _access):
            self._read_conversation(tx, organization_id, workspace_id, conversation_id, write=True)
            previous = tx.sent_message(conversation_id, actor.user_id, idempotency_key)
            if previous is not None:
                self._same_payload(previous.request_hash, fingerprint)
                return previous
            tx.require_no_active_turn(conversation_id)
            return tx.append_message(
                conversation_id,
                self._new_id(),
                actor.user_id,
                idempotency_key,
                content,
                fingerprint,
                now,
            )

    def list_messages(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        conversation_id: UUID,
        *,
        after: UUID | None = None,
        limit: int = 50,
    ) -> ProjectPage[MessageRecord]:
        after, limit = self._page_input(after, limit)
        with self._scope(actor, organization_id, workspace_id, write=False) as (tx, _, _access):
            self._read_conversation(tx, organization_id, workspace_id, conversation_id, write=False)
            return self._conversation_page(
                tx.messages(conversation_id, after, limit + 1), limit, "message_id"
            )

    @staticmethod
    def _validate_content(content: str) -> None:
        try:
            valid = (
                type(content) is str
                and 1 <= len(content) <= 8000
                and bool(content.strip())
                and "\x00" not in content
                and len(content.encode("utf-8")) <= 32000
            )
        except UnicodeError:
            valid = False
        if not valid:
            raise ProjectValidationError("conversation request is invalid")

    @staticmethod
    def _same_payload(previous: str, current: str) -> None:
        if previous != current:
            raise ProjectConflictError("resource conflict")

    @staticmethod
    def _conversation_page(rows: tuple, limit: int, id_field: str) -> ProjectPage:
        items = rows[:limit]
        return ProjectPage(items, getattr(items[-1], id_field) if len(rows) > limit else None)
