"""Explicit human release and immutable HTML copies bound to the current review."""

from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal, Protocol
from uuid import UUID

from pydantic import Field, model_validator

from app.persistence.errors import PersistenceUnavailableError
from app.services.conversation_dossier import (
    ConversationDossierService,
    DossierTransaction,
    _content,
    _public_review,
)
from app.services.conversation_dossier_export import render_dossier_export
from app.services.conversation_evaluation import HASH_PATTERN, _digest, _json
from app.services.conversation_facts import FactModel
from app.services.opportunity_research import validate_jsonb_text
from app.services.projects import (
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectPermission,
    ProjectStatus,
    ProjectValidationError,
    is_project_allowed,
)


class ReleaseConversationDossierRequest(FactModel):
    idempotency_key: UUID
    review_id: UUID
    content_sha256: str = Field(pattern=HASH_PATTERN)
    notes: str = Field(min_length=1, max_length=2000)
    human_confirmed: Literal[True]

    @model_validator(mode="before")
    @classmethod
    def explicit_release(cls, value):
        if isinstance(value, dict) and value.get("human_confirmed") is not True:
            raise ValueError("explicit human release required")
        return value

    @model_validator(mode="after")
    def bounded_notes(self):
        validate_jsonb_text(self.notes)
        if not self.notes.strip() or len(self.notes.encode()) > 8000:
            raise ValueError("invalid release notes")
        return self


class ConversationDossierRelease(FactModel):
    release_id: UUID
    evaluation_id: UUID
    review_id: UUID
    review_revision: int
    content_sha256: str
    export_sha256: str
    filename: str
    notes: str
    human_confirmed: Literal[True]
    actor_user_id: UUID
    actor_display_name: str
    created_at: datetime


class ConversationDossierReleaseItem(ConversationDossierRelease):
    download_available: bool


class ConversationDossierReleases(FactModel):
    items: list[ConversationDossierReleaseItem]
    next_cursor: UUID | None
    review_id: UUID | None
    content_sha256: str
    can_release: bool


class ConversationDossierFile(FactModel):
    filename: str
    media_type: Literal["text/html;charset=utf-8"]
    content: str
    export_sha256: str


@dataclass(frozen=True, slots=True, repr=False)
class DossierReleaseRecord:
    release_id: UUID
    evaluation_id: UUID
    review_id: UUID
    actor_user_id: UUID
    created_at: datetime
    idempotency_key: UUID
    request_hash: str
    summary: dict
    content: dict
    review: dict
    html: str
    export_sha256: str


class ReleaseTransaction(DossierTransaction, Protocol):
    def dossier_release_replay(self, evaluation_id, user_id, key): ...
    def dossier_release_for_review(self, evaluation_id, review_id): ...
    def dossier_release_read(self, evaluation_id, release_id): ...
    def dossier_release_history(self, evaluation_id, after, limit): ...
    def add_dossier_release(self, record: DossierReleaseRecord) -> None: ...


def _saved_summary(value) -> ConversationDossierRelease:
    try:
        return ConversationDossierRelease.model_validate_json(_json(value))
    except (ValueError, TypeError):
        raise PersistenceUnavailableError("saved release unavailable") from None


def _summary(record) -> ConversationDossierRelease:
    result = _saved_summary(record.summary)
    if (result.release_id != record.release_id or result.evaluation_id != record.evaluation_id
            or result.review_id != record.review_id or result.actor_user_id != record.actor_user_id
            or result.created_at != record.created_at or result.export_sha256 != record.export_sha256
            or result.filename != f"AFOS-dossier-{record.release_id}.html"):
        raise PersistenceUnavailableError("saved release unavailable")
    return result


class ConversationDossierReleaseService(ConversationDossierService):
    def release_dossier(self, actor, organization_id, workspace_id, conversation_id, evaluation_id,
                        request: ReleaseConversationDossierRequest):
        self._uuid(evaluation_id)
        request = ReleaseConversationDossierRequest.model_validate(request.model_dump())
        fingerprint = _digest(request.model_dump(mode="json"))
        with self._scope(actor, organization_id, workspace_id, write=True) as (tx, _, _):
            conversation = self._read_conversation(tx, organization_id, workspace_id, conversation_id, write=True)
            now = self._now().astimezone(UTC)
            self._require_principal(tx, actor, now, lock=True)
            evaluation = self._evaluation_record(tx, conversation_id, evaluation_id)
            previous = tx.dossier_release_replay(evaluation_id, actor.user_id, request.idempotency_key)
            if previous is not None:
                self._same_payload(previous.request_hash, fingerprint)
                return _summary(previous)
            content = _content(evaluation, conversation)
            review = tx.dossier_review_current(evaluation_id)
            if (review is None or review.review_id != request.review_id or review.decision != "REVIEWED"
                    or review.content_sha256 != request.content_sha256
                    or request.content_sha256 != _digest(content.model_dump(mode="json"))
                    or tx.dossier_release_for_review(evaluation_id, review.review_id) is not None):
                raise ProjectConflictError("resource conflict")
            public_review = _public_review(review)
            release_id = self._new_id()
            actor_name = tx.fact_user_names({actor.user_id})[actor.user_id]
            html = render_dossier_export(content, public_review, release_id=release_id,
                                          released_at=now, released_by=actor_name, notes=request.notes.strip())
            if len(html.encode()) > 6_000_000:
                raise ProjectValidationError("export too large")
            export_hash = sha256(html.encode()).hexdigest()
            result = ConversationDossierRelease(
                release_id=release_id, evaluation_id=evaluation_id, review_id=review.review_id,
                review_revision=review.revision, content_sha256=request.content_sha256,
                export_sha256=export_hash, filename=f"AFOS-dossier-{release_id}.html",
                notes=request.notes.strip(), human_confirmed=True, actor_user_id=actor.user_id,
                actor_display_name=actor_name, created_at=now,
            )
            tx.add_dossier_release(DossierReleaseRecord(
                release_id, evaluation_id, review.review_id, actor.user_id, now,
                request.idempotency_key, fingerprint, result.model_dump(mode="json"),
                content.model_dump(mode="json"), public_review.model_dump(mode="json"), html, export_hash,
            ))
            return result

    def list_dossier_releases(self, actor, organization_id, workspace_id, conversation_id,
                              evaluation_id, *, after=None, limit=20):
        self._uuid(evaluation_id)
        after, limit = self._page_input(after, limit)
        with self._scope(actor, organization_id, workspace_id, write=False) as (tx, _, access):
            conversation = self._read_conversation(tx, organization_id, workspace_id, conversation_id, write=False)
            evaluation = self._evaluation_record(tx, conversation_id, evaluation_id)
            fingerprint = _digest(_content(evaluation, conversation).model_dump(mode="json"))
            review = tx.dossier_review_current(evaluation_id)
            project = self._project(tx, organization_id, workspace_id, conversation.project_id, lock=False)
            ready = (project.status == ProjectStatus.ACTIVE and review is not None
                     and review.decision == "REVIEWED" and review.content_sha256 == fingerprint)
            rows = tx.dossier_release_history(evaluation_id, after, limit + 1)
            items = []
            for row in rows[:limit]:
                item = _saved_summary(row)
                if (item.evaluation_id != evaluation_id
                        or item.filename != f"AFOS-dossier-{item.release_id}.html"):
                    raise PersistenceUnavailableError("saved release history unavailable")
                items.append(ConversationDossierReleaseItem(
                    **item.model_dump(), download_available=bool(ready and item.review_id == review.review_id
                                                                 and item.content_sha256 == fingerprint),
                ))
            return ConversationDossierReleases(
                items=items, next_cursor=items[-1].release_id if len(rows) > limit else None,
                review_id=review.review_id if review else None, content_sha256=fingerprint,
                can_release=bool(ready and is_project_allowed(
                    access.actor_organization_role, access.actor_workspace_role, ProjectPermission.UPDATE_PROJECT,
                ) and tx.dossier_release_for_review(evaluation_id, review.review_id) is None),
            )

    def dossier_release_file(self, actor, organization_id, workspace_id, conversation_id,
                             evaluation_id, release_id):
        self._uuid(evaluation_id)
        self._uuid(release_id)
        with self._scope(actor, organization_id, workspace_id, write=False, lock=True) as (tx, _, _):
            # Serialize authorization and review/archive changes in the standard lock
            # order, while retaining READ_PROJECT permission for file downloads.
            conversation = self._read_conversation(tx, organization_id, workspace_id, conversation_id, write=True)
            self._require_principal(tx, actor, self._now(), lock=True)
            evaluation = self._evaluation_record(tx, conversation_id, evaluation_id)
            record = tx.dossier_release_read(evaluation_id, release_id)
            if record is None:
                raise ProjectNotFoundError("resource not found")
            result = _summary(record)
            review = tx.dossier_review_current(evaluation_id)
            content = _content(evaluation, conversation).model_dump(mode="json")
            if (review is None or review.review_id != result.review_id or review.decision != "REVIEWED"
                    or review.content_sha256 != result.content_sha256
                    or _digest(content) != result.content_sha256):
                raise ProjectConflictError("resource conflict")
            if (result.review_revision != review.revision
                    or record.content != content or record.review != _public_review(review).model_dump(mode="json")
                    or sha256(record.html.encode()).hexdigest() != result.export_sha256):
                raise PersistenceUnavailableError("saved export unavailable")
            return ConversationDossierFile(filename=result.filename, media_type="text/html;charset=utf-8",
                                            content=record.html, export_sha256=result.export_sha256)
