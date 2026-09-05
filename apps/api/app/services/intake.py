"""Transport- and adapter-neutral governed Dossier and Document intake boundary."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Protocol, TypeVar
from uuid import UUID, uuid4

from app.persistence.unit_of_work import UnitOfWork, unit_of_work_scope
from app.services.authentication import AuthenticationRequiredError
from app.services.document_storage import (
    DocumentStorage,
    DocumentStorageError,
    ObjectMissingError,
    download_expiry,
    upload_expiry,
)
from app.services.projects import (
    ProjectPermission,
    ProjectRecord,
    ProjectStatus,
    ProjectValidationError,
    is_project_allowed,
    normalize_project_name,
)
from app.services.tenancy import (
    Actor,
    OrganizationStatus,
    WorkspaceAccess,
    WorkspaceStatus,
)

DEFAULT_INTAKE_PAGE_SIZE = 50
MAX_INTAKE_PAGE_SIZE = 100
MAX_DOCUMENT_BYTE_SIZE = 9_223_372_036_854_775_807
_MEDIA_TYPE = re.compile(r"^[a-z0-9][a-z0-9!#$&^_.+-]{0,126}/[a-z0-9][a-z0-9!#$&^_.+-]{0,126}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class IntakeError(RuntimeError):
    pass


class IntakeValidationError(IntakeError, ValueError):
    pass


class IntakeAuthorizationDeniedError(IntakeError):
    pass


class IntakeNotFoundError(IntakeError):
    pass


class IntakeConflictError(IntakeError):
    pass


class IntakeStorageUnavailableError(IntakeError):
    pass


class DossierStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class DocumentStatus(StrEnum):
    UPLOADING = "UPLOADING"
    AVAILABLE = "AVAILABLE"
    QUARANTINED = "QUARANTINED"
    FAILED = "FAILED"
    ARCHIVED = "ARCHIVED"


@dataclass(frozen=True, slots=True, repr=False)
class DossierRecord:
    dossier_id: UUID
    organization_id: UUID
    workspace_id: UUID
    project_id: UUID
    display_name: str
    normalized_name: str
    status: DossierStatus
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True, repr=False)
class DocumentRecord:
    document_id: UUID
    organization_id: UUID
    workspace_id: UUID
    project_id: UUID
    dossier_id: UUID
    display_name: str
    normalized_name: str
    media_type: str
    byte_size: int
    sha256_digest: str
    status: DocumentStatus
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime
    revision: int = 1
    storage_bucket: str | None = None
    storage_key: str | None = None


@dataclass(frozen=True, slots=True, repr=False)
class DocumentUploadRecord:
    document: DocumentRecord
    upload_url: str
    upload_method: str
    upload_headers: dict[str, str]
    upload_expires_at: datetime


@dataclass(frozen=True, slots=True, repr=False)
class DocumentDownloadRecord:
    document: DocumentRecord
    download_url: str
    download_expires_at: datetime


T = TypeVar("T")


@dataclass(frozen=True, slots=True, repr=False)
class IntakePage[T]:
    items: tuple[T, ...]
    next_cursor: UUID | None


class IntakeTransaction(UnitOfWork, Protocol):
    """Fresh transaction; mutation lock order ends Project -> Dossier -> Document."""

    def principal_is_active(
        self, user_id: UUID, session_id: UUID, now: datetime, *, lock: bool
    ) -> bool: ...

    def workspace_access(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        actor_user_id: UUID,
        *,
        lock: bool,
    ) -> WorkspaceAccess | None: ...

    def project(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        *,
        lock: bool,
    ) -> ProjectRecord | None: ...

    def create_dossier(self, dossier: DossierRecord) -> None: ...

    def list_dossiers(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        after: UUID | None,
        limit: int,
    ) -> tuple[DossierRecord, ...]: ...

    def dossier(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        *,
        lock: bool,
    ) -> DossierRecord | None: ...

    def rename_dossier(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        display_name: str,
        normalized_name: str,
        updated_at: datetime,
    ) -> DossierRecord: ...

    def archive_dossier(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        updated_at: datetime,
    ) -> None: ...

    def document_by_digest(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        sha256_digest: str,
        *,
        lock: bool,
    ) -> DocumentRecord | None: ...

    def create_document(self, document: DocumentRecord) -> None: ...

    def list_documents(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        after: UUID | None,
        limit: int,
    ) -> tuple[DocumentRecord, ...]: ...

    def document(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        document_id: UUID,
        *,
        lock: bool,
    ) -> DocumentRecord | None: ...

    def archive_document(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        document_id: UUID,
        updated_at: datetime,
    ) -> None: ...

    def update_document(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        document_id: UUID,
        *,
        status: DocumentStatus,
        updated_at: datetime,
    ) -> DocumentRecord: ...

    def list_expired_uploads(
        self, cutoff: datetime, limit: int
    ) -> tuple[DocumentRecord, ...]: ...


class IntakeTransactionFactory(Protocol):
    def __call__(self) -> IntakeTransaction: ...


class IntakeClock(Protocol):
    def __call__(self) -> datetime: ...


class IntakeIdFactory(Protocol):
    def __call__(self) -> UUID: ...


def utc_now() -> datetime:
    return datetime.now(UTC)


def _name(value: object) -> tuple[str, str]:
    try:
        return normalize_project_name(value)
    except ProjectValidationError:
        raise IntakeValidationError("intake request is invalid") from None


def _media_type(value: object) -> str:
    if type(value) is not str or not _MEDIA_TYPE.fullmatch(value):
        raise IntakeValidationError("intake request is invalid")
    return value


def _byte_size(value: object) -> int:
    if type(value) is not int or not 0 <= value <= MAX_DOCUMENT_BYTE_SIZE:
        raise IntakeValidationError("intake request is invalid")
    return value


def _digest(value: object) -> str:
    if type(value) is not str or not _SHA256.fullmatch(value):
        raise IntakeValidationError("intake request is invalid")
    return value


class IntakeService:
    def __init__(
        self,
        transaction_factory: IntakeTransactionFactory,
        *,
        clock: IntakeClock = utc_now,
        id_factory: IntakeIdFactory = uuid4,
        storage: DocumentStorage | None = None,
        storage_bucket: str | None = None,
    ) -> None:
        self._transaction_factory = transaction_factory
        self._clock = clock
        self._id_factory = id_factory
        self._storage = storage
        self._storage_bucket = storage_bucket

    def create_dossier(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        display_name: object,
    ) -> DossierRecord:
        ids = self._ids(organization_id, workspace_id, project_id)
        display, normalized = _name(display_name)
        now = self._now()
        row = DossierRecord(
            self._new_id(),
            *ids,
            display,
            normalized,
            DossierStatus.ACTIVE,
            self._actor(actor),
            now,
            now,
        )
        with unit_of_work_scope(self._transaction_factory) as tx:
            self._scope(
                tx, actor, *ids, now, lock=True, permission=ProjectPermission.CREATE_PROJECT
            )
            tx.create_dossier(row)
        return row

    def initiate_document_upload(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        display_name: object,
        media_type: object,
        byte_size: object,
        sha256_digest: object,
    ) -> DocumentUploadRecord:
        if self._storage is None or not self._storage_bucket:
            raise IntakeStorageUnavailableError("document storage is unavailable")
        ids = self._ids(organization_id, workspace_id, project_id, dossier_id)
        display, normalized = _name(display_name)
        media, size, digest = _media_type(media_type), _byte_size(byte_size), _digest(sha256_digest)
        now = self._now()
        document_id = self._new_id()
        key = self._storage_key(*ids, document_id)
        expires_at = upload_expiry(now)
        with unit_of_work_scope(self._transaction_factory) as tx:
            self._scope(
                tx, actor, *ids[:3], now, lock=True, permission=ProjectPermission.UPDATE_PROJECT
            )
            self._active_dossier(self._dossier(tx, *ids, lock=True))
            existing = tx.document_by_digest(*ids, digest, lock=True)
            if existing is not None and existing.status is not DocumentStatus.ARCHIVED:
                raise IntakeConflictError("resource conflict")
            row = DocumentRecord(
                document_id, *ids, display, normalized, media, size, digest,
                DocumentStatus.UPLOADING, self._actor(actor), now, now, 1,
                self._storage_bucket, key,
            )
            try:
                instruction = self._storage.upload_instruction(
                    bucket=self._storage_bucket, key=key, media_type=media,
                    byte_size=size, sha256_digest=digest, expires_at=expires_at,
                )
            except DocumentStorageError:
                raise IntakeStorageUnavailableError("document storage is unavailable") from None
            tx.create_document(row)
        return DocumentUploadRecord(
            row, instruction.url, instruction.method, instruction.headers, instruction.expires_at
        )

    def complete_document_upload(
        self, actor: Actor, organization_id: UUID, workspace_id: UUID,
        project_id: UUID, dossier_id: UUID, document_id: UUID,
    ) -> DocumentRecord:
        if self._storage is None:
            raise IntakeStorageUnavailableError("document storage is unavailable")
        ids = self._ids(organization_id, workspace_id, project_id, dossier_id, document_id)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as tx:
            self._scope(
                tx, actor, *ids[:3], now, lock=True, permission=ProjectPermission.UPDATE_PROJECT
            )
            self._dossier(tx, *ids[:4], lock=True)
            row = tx.document(*ids, lock=True)
            if row is None:
                raise IntakeNotFoundError("resource not found")
            if (
                row.status is not DocumentStatus.UPLOADING
                or not row.storage_bucket
                or not row.storage_key
            ):
                raise IntakeConflictError("resource conflict")
            try:
                stored = self._storage.inspect(bucket=row.storage_bucket, key=row.storage_key)
            except ObjectMissingError:
                return tx.update_document(*ids, status=DocumentStatus.FAILED, updated_at=now)
            except DocumentStorageError:
                raise IntakeStorageUnavailableError("document storage is unavailable") from None
            status = (
                DocumentStatus.AVAILABLE
                if stored.byte_size == row.byte_size
                and stored.media_type.lower() == row.media_type
                and stored.sha256_digest == row.sha256_digest
                else DocumentStatus.QUARANTINED
            )
            return tx.update_document(*ids, status=status, updated_at=now)

    def download_document(
        self, actor: Actor, organization_id: UUID, workspace_id: UUID,
        project_id: UUID, dossier_id: UUID, document_id: UUID,
    ) -> DocumentDownloadRecord:
        if self._storage is None:
            raise IntakeStorageUnavailableError("document storage is unavailable")
        row = self.get_document(
            actor, organization_id, workspace_id, project_id, dossier_id, document_id
        )
        if (
            row.status is not DocumentStatus.AVAILABLE
            or not row.storage_bucket
            or not row.storage_key
        ):
            raise IntakeConflictError("resource conflict")
        expires_at = download_expiry(self._now())
        try:
            url = self._storage.download_url(
                bucket=row.storage_bucket, key=row.storage_key, expires_at=expires_at
            )
        except DocumentStorageError:
            raise IntakeStorageUnavailableError("document storage is unavailable") from None
        return DocumentDownloadRecord(row, url, expires_at)

    def cleanup_expired_uploads(self, *, limit: int = 100) -> int:
        if self._storage is None:
            raise IntakeStorageUnavailableError("document storage is unavailable")
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise IntakeValidationError("intake request is invalid")
        now = self._now()
        cutoff = now - timedelta(minutes=10)
        cleaned = 0
        with unit_of_work_scope(self._transaction_factory) as tx:
            for row in tx.list_expired_uploads(cutoff, limit):
                if row.storage_bucket and row.storage_key:
                    try:
                        self._storage.delete(bucket=row.storage_bucket, key=row.storage_key)
                    except DocumentStorageError:
                        raise IntakeStorageUnavailableError(
                            "document storage is unavailable"
                        ) from None
                tx.update_document(
                    row.organization_id,
                    row.workspace_id,
                    row.project_id,
                    row.dossier_id,
                    row.document_id,
                    status=DocumentStatus.FAILED,
                    updated_at=now,
                )
                cleaned += 1
        return cleaned

    def list_dossiers(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        *,
        after: UUID | None = None,
        limit: int = DEFAULT_INTAKE_PAGE_SIZE,
    ) -> IntakePage[DossierRecord]:
        ids = self._ids(organization_id, workspace_id, project_id)
        after, limit = self._page_input(after, limit)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as tx:
            self._scope(tx, actor, *ids, now, lock=False, permission=ProjectPermission.READ_PROJECT)
            rows = tx.list_dossiers(*ids, after, limit + 1)
        return self._page(rows, limit, lambda item: item.dossier_id)

    def get_dossier(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
    ) -> DossierRecord:
        return self._dossier_operation(
            actor,
            organization_id,
            workspace_id,
            project_id,
            dossier_id,
            lock=False,
            permission=ProjectPermission.READ_PROJECT,
        )

    def rename_dossier(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        display_name: object,
    ) -> DossierRecord:
        ids = self._ids(organization_id, workspace_id, project_id, dossier_id)
        display, normalized = _name(display_name)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as tx:
            self._scope(
                tx, actor, *ids[:3], now, lock=True, permission=ProjectPermission.UPDATE_PROJECT
            )
            dossier = self._dossier(tx, *ids, lock=True)
            self._active_dossier(dossier)
            return tx.rename_dossier(*ids, display, normalized, now)

    def archive_dossier(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
    ) -> None:
        ids = self._ids(organization_id, workspace_id, project_id, dossier_id)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as tx:
            self._scope(
                tx, actor, *ids[:3], now, lock=True, permission=ProjectPermission.ARCHIVE_PROJECT
            )
            self._active_dossier(self._dossier(tx, *ids, lock=True))
            tx.archive_dossier(*ids, now)

    def register_document(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        display_name: object,
        media_type: object,
        byte_size: object,
        sha256_digest: object,
    ) -> DocumentRecord:
        ids = self._ids(organization_id, workspace_id, project_id, dossier_id)
        display, normalized = _name(display_name)
        media = _media_type(media_type)
        size = _byte_size(byte_size)
        digest = _digest(sha256_digest)
        now = self._now()
        actor_id = self._actor(actor)
        with unit_of_work_scope(self._transaction_factory) as tx:
            self._scope(
                tx, actor, *ids[:3], now, lock=True, permission=ProjectPermission.UPDATE_PROJECT
            )
            self._active_dossier(self._dossier(tx, *ids, lock=True))
            existing = tx.document_by_digest(*ids, digest, lock=True)
            if existing is not None:
                return existing
            row = DocumentRecord(
                self._new_id(),
                *ids,
                display,
                normalized,
                media,
                size,
                digest,
                # Legacy metadata registration is removed by the HTTP boundary.
                # This defensive path cannot create evidence-capable records.
                DocumentStatus.ARCHIVED,
                actor_id,
                now,
                now,
            )
            tx.create_document(row)
        return row

    def list_documents(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        *,
        after: UUID | None = None,
        limit: int = DEFAULT_INTAKE_PAGE_SIZE,
    ) -> IntakePage[DocumentRecord]:
        ids = self._ids(organization_id, workspace_id, project_id, dossier_id)
        after, limit = self._page_input(after, limit)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as tx:
            self._scope(
                tx, actor, *ids[:3], now, lock=False, permission=ProjectPermission.READ_PROJECT
            )
            self._dossier(tx, *ids, lock=False)
            rows = tx.list_documents(*ids, after, limit + 1)
        return self._page(rows, limit, lambda item: item.document_id)

    def get_document(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        document_id: UUID,
    ) -> DocumentRecord:
        ids = self._ids(organization_id, workspace_id, project_id, dossier_id, document_id)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as tx:
            self._scope(
                tx, actor, *ids[:3], now, lock=False, permission=ProjectPermission.READ_PROJECT
            )
            self._dossier(tx, *ids[:4], lock=False)
            row = tx.document(*ids, lock=False)
            if row is None:
                raise IntakeNotFoundError("resource not found")
            return row

    def archive_document(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        document_id: UUID,
    ) -> None:
        ids = self._ids(organization_id, workspace_id, project_id, dossier_id, document_id)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as tx:
            self._scope(
                tx, actor, *ids[:3], now, lock=True, permission=ProjectPermission.UPDATE_PROJECT
            )
            self._active_dossier(self._dossier(tx, *ids[:4], lock=True))
            row = tx.document(*ids, lock=True)
            if row is None:
                raise IntakeNotFoundError("resource not found")
            if row.status is not DocumentStatus.AVAILABLE:
                raise IntakeConflictError("resource conflict")
            tx.archive_document(*ids, now)

    def _dossier_operation(
        self, actor: Actor, *values: UUID, lock: bool, permission: ProjectPermission
    ) -> DossierRecord:
        ids = self._ids(*values)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as tx:
            self._scope(tx, actor, *ids[:3], now, lock=lock, permission=permission)
            return self._dossier(tx, *ids, lock=lock)

    @staticmethod
    def _scope(
        tx: IntakeTransaction,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        now: datetime,
        *,
        lock: bool,
        permission: ProjectPermission,
    ) -> None:
        actor_id = IntakeService._actor(actor)
        if not tx.principal_is_active(actor_id, actor.session_id, now, lock=lock):
            raise AuthenticationRequiredError("authentication required")
        access = tx.workspace_access(organization_id, workspace_id, actor_id, lock=lock)
        if access is None or not is_project_allowed(
            access.actor_organization_role,
            access.actor_workspace_role,
            ProjectPermission.READ_PROJECT,
        ):
            raise IntakeNotFoundError("resource not found")
        if (
            access.organization_status is not OrganizationStatus.ACTIVE
            or access.workspace.status is not WorkspaceStatus.ACTIVE
        ):
            raise IntakeConflictError("resource conflict")
        if not is_project_allowed(
            access.actor_organization_role, access.actor_workspace_role, permission
        ):
            raise IntakeAuthorizationDeniedError("authorization denied")
        project = tx.project(organization_id, workspace_id, project_id, lock=lock)
        if project is None:
            raise IntakeNotFoundError("resource not found")
        if project.status is not ProjectStatus.ACTIVE:
            raise IntakeConflictError("resource conflict")

    @staticmethod
    def _dossier(
        tx: IntakeTransaction,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        *,
        lock: bool,
    ) -> DossierRecord:
        row = tx.dossier(organization_id, workspace_id, project_id, dossier_id, lock=lock)
        if row is None:
            raise IntakeNotFoundError("resource not found")
        return row

    @staticmethod
    def _active_dossier(row: DossierRecord) -> None:
        if row.status is not DossierStatus.ACTIVE:
            raise IntakeConflictError("resource conflict")

    @staticmethod
    def _actor(actor: Actor) -> UUID:
        if (
            type(actor) is not Actor
            or type(actor.user_id) is not UUID
            or type(actor.session_id) is not UUID
        ):
            raise AuthenticationRequiredError("authentication required")
        return actor.user_id

    @staticmethod
    def _ids(*values: UUID) -> tuple[UUID, ...]:
        if not values or any(type(value) is not UUID for value in values):
            raise IntakeValidationError("intake request is invalid")
        return values

    def _now(self) -> datetime:
        value = self._clock()
        if type(value) is not datetime or value.tzinfo is None or value.utcoffset() is None:
            raise IntakeError("intake clock is invalid")
        return value

    def _new_id(self) -> UUID:
        value = self._id_factory()
        if type(value) is not UUID:
            raise IntakeError("intake identifier factory is invalid")
        return value

    @staticmethod
    def _storage_key(
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        document_id: UUID,
    ) -> str:
        return (
            f"documents/{organization_id}/{workspace_id}/{project_id}/"
            f"{dossier_id}/{document_id}/revision-1"
        )

    @staticmethod
    def _page_input(after: UUID | None, limit: int) -> tuple[UUID | None, int]:
        if after is not None and type(after) is not UUID:
            raise IntakeValidationError("intake request is invalid")
        if type(limit) is not int or not 1 <= limit <= MAX_INTAKE_PAGE_SIZE:
            raise IntakeValidationError("intake request is invalid")
        return after, limit

    @staticmethod
    def _page(rows: tuple[T, ...], limit: int, identity: Callable[[T], UUID]) -> IntakePage[T]:
        items = rows[:limit]
        return IntakePage(items, identity(items[-1]) if len(rows) > limit and items else None)


__all__ = [
    "DEFAULT_INTAKE_PAGE_SIZE",
    "MAX_INTAKE_PAGE_SIZE",
    "DossierRecord",
    "DossierStatus",
    "DocumentRecord",
    "DocumentDownloadRecord",
    "DocumentStatus",
    "DocumentUploadRecord",
    "IntakeAuthorizationDeniedError",
    "IntakeConflictError",
    "IntakeError",
    "IntakeNotFoundError",
    "IntakeStorageUnavailableError",
    "IntakePage",
    "IntakeClock",
    "IntakeIdFactory",
    "IntakeService",
    "IntakeTransaction",
    "IntakeTransactionFactory",
    "IntakeValidationError",
]
