"""SQLAlchemy adapter for governed Dossier and Document metadata intake."""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import cast
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models.document import Document
from app.db.models.document import DocumentStatus as DbDocumentStatus
from app.db.models.dossier import Dossier
from app.db.models.dossier import DossierStatus as DbDossierStatus
from app.db.projects import SQLAlchemyProjectTransaction
from app.db.session import acquire_session
from app.persistence.errors import PersistenceOperationError
from app.services.document_storage import S3CompatibleDocumentStorage, S3StorageSettings
from app.services.intake import (
    DocumentRecord,
    DossierRecord,
    IntakeConflictError,
    IntakeNotFoundError,
    IntakeService,
)
from app.services.intake import (
    DocumentStatus as AppDocumentStatus,
)
from app.services.intake import (
    DossierStatus as AppDossierStatus,
)

_FAILED = "intake persistence operation failed"
_COMMIT_FAILED = "intake persistence commit failed"
_ROLLBACK_FAILED = "intake persistence rollback failed"
_CLOSE_FAILED = "intake persistence close failed"
_CONFLICTS = {
    "uq_dossiers_project_normalized_name",
    "uq_documents_dossier_normalized_name",
    "uq_documents_dossier_sha256_digest",
    "uq_documents_dossier_name_revision",
    "uq_documents_dossier_digest_revision",
}


def _constraint(error: IntegrityError) -> str | None:
    try:
        value = error.orig.diag.constraint_name
    except Exception:
        return None
    return value if type(value) is str else None


def _dossier(row: Dossier) -> DossierRecord:
    return DossierRecord(
        row.dossier_id,
        row.organization_id,
        row.workspace_id,
        row.project_id,
        row.display_name,
        row.normalized_name,
        AppDossierStatus(row.status.value),
        row.created_by_user_id,
        row.created_at,
        row.updated_at,
    )


def _document(row: Document) -> DocumentRecord:
    return DocumentRecord(
        row.document_id,
        row.organization_id,
        row.workspace_id,
        row.project_id,
        row.dossier_id,
        row.display_name,
        row.normalized_name,
        row.media_type,
        row.byte_size,
        row.sha256_digest,
        AppDocumentStatus(row.status.value),
        row.created_by_user_id,
        row.created_at,
        row.updated_at,
        row.revision,
        row.storage_bucket,
        row.storage_key,
    )


class SQLAlchemyIntakeTransaction(SQLAlchemyProjectTransaction):
    """One non-reusable, tenant-scoped Dossier/Document transaction.

    Project access helpers are intentionally inherited, but every lifecycle and
    SQLAlchemy failure is translated at the intake boundary rather than leaking
    the parent adapter's Project-specific error messages.
    """

    def commit(self) -> None:
        try:
            self._session.commit()
        except SQLAlchemyError:
            raise PersistenceOperationError(_COMMIT_FAILED) from None

    def rollback(self) -> None:
        try:
            self._session.rollback()
        except SQLAlchemyError:
            raise PersistenceOperationError(_ROLLBACK_FAILED) from None

    def close(self) -> None:
        try:
            self._session.close()
        except SQLAlchemyError:
            raise PersistenceOperationError(_CLOSE_FAILED) from None

    def _add(self, row: object) -> None:
        try:
            self._session.add(row)
        except SQLAlchemyError:
            raise PersistenceOperationError(_FAILED) from None

    def _scalar(self, statement: Select):
        try:
            return self._session.scalar(statement)
        except SQLAlchemyError:
            raise PersistenceOperationError(_FAILED) from None

    def _scalars(self, statement: Select) -> tuple:
        try:
            return tuple(self._session.scalars(statement))
        except SQLAlchemyError:
            raise PersistenceOperationError(_FAILED) from None

    def _flush(self) -> None:
        try:
            self._session.flush()
        except IntegrityError as error:
            if _constraint(error) in _CONFLICTS:
                raise IntakeConflictError("resource conflict") from None
            raise PersistenceOperationError(_FAILED) from None
        except SQLAlchemyError:
            raise PersistenceOperationError(_FAILED) from None

    def create_dossier(self, dossier: DossierRecord) -> None:
        self._add(
            Dossier(
                dossier_id=dossier.dossier_id,
                organization_id=dossier.organization_id,
                workspace_id=dossier.workspace_id,
                project_id=dossier.project_id,
                display_name=dossier.display_name,
                normalized_name=dossier.normalized_name,
                status=DbDossierStatus(dossier.status.value),
                created_by_user_id=dossier.created_by_user_id,
                created_at=dossier.created_at,
                updated_at=dossier.updated_at,
            )
        )
        self._flush()

    def list_dossiers(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        after: UUID | None,
        limit: int,
    ) -> tuple[DossierRecord, ...]:
        statement = (
            select(Dossier)
            .where(
                Dossier.organization_id == organization_id,
                Dossier.workspace_id == workspace_id,
                Dossier.project_id == project_id,
            )
            .order_by(Dossier.dossier_id)
            .limit(limit)
        )
        if after is not None:
            statement = statement.where(Dossier.dossier_id > after)
        return tuple(_dossier(row) for row in self._scalars(statement))

    def dossier(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        *,
        lock: bool,
    ) -> DossierRecord | None:
        statement = select(Dossier).where(
            Dossier.organization_id == organization_id,
            Dossier.workspace_id == workspace_id,
            Dossier.project_id == project_id,
            Dossier.dossier_id == dossier_id,
        )
        if lock:
            statement = statement.with_for_update(of=Dossier)
        row = self._scalar(statement)
        return None if row is None else _dossier(row)

    def _locked_dossier(
        self, organization_id: UUID, workspace_id: UUID, project_id: UUID, dossier_id: UUID
    ) -> Dossier:
        row = self._scalar(
            select(Dossier)
            .where(
                Dossier.organization_id == organization_id,
                Dossier.workspace_id == workspace_id,
                Dossier.project_id == project_id,
                Dossier.dossier_id == dossier_id,
            )
            .with_for_update(of=Dossier)
        )
        if row is None:
            raise IntakeNotFoundError("resource not found")
        return row

    def rename_dossier(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        display_name: str,
        normalized_name: str,
        updated_at: datetime,
    ) -> DossierRecord:
        row = self._locked_dossier(organization_id, workspace_id, project_id, dossier_id)
        if row.status is DbDossierStatus.ARCHIVED:
            raise IntakeConflictError("resource conflict")
        row.display_name, row.normalized_name, row.updated_at = (
            display_name,
            normalized_name,
            updated_at,
        )
        self._flush()
        return _dossier(row)

    def archive_dossier(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        updated_at: datetime,
    ) -> None:
        row = self._locked_dossier(organization_id, workspace_id, project_id, dossier_id)
        if row.status is DbDossierStatus.ARCHIVED:
            raise IntakeConflictError("resource conflict")
        row.status, row.updated_at = DbDossierStatus.ARCHIVED, updated_at
        self._flush()

    def document_by_digest(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        sha256_digest: str,
        *,
        lock: bool,
    ) -> DocumentRecord | None:
        statement = select(Document).where(
            Document.organization_id == organization_id,
            Document.workspace_id == workspace_id,
            Document.project_id == project_id,
            Document.dossier_id == dossier_id,
            Document.sha256_digest == sha256_digest,
        )
        if lock:
            statement = statement.with_for_update(of=Document)
        row = self._scalar(statement)
        return None if row is None else _document(row)

    def create_document(self, document: DocumentRecord) -> None:
        self._add(
            Document(
                document_id=document.document_id,
                organization_id=document.organization_id,
                workspace_id=document.workspace_id,
                project_id=document.project_id,
                dossier_id=document.dossier_id,
                display_name=document.display_name,
                normalized_name=document.normalized_name,
                media_type=document.media_type,
                byte_size=document.byte_size,
                sha256_digest=document.sha256_digest,
                status=DbDocumentStatus(document.status.value),
                created_by_user_id=document.created_by_user_id,
                created_at=document.created_at,
                updated_at=document.updated_at,
                revision=document.revision,
                storage_bucket=document.storage_bucket,
                storage_key=document.storage_key,
            )
        )
        self._flush()

    def list_documents(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        after: UUID | None,
        limit: int,
    ) -> tuple[DocumentRecord, ...]:
        statement = (
            select(Document)
            .where(
                Document.organization_id == organization_id,
                Document.workspace_id == workspace_id,
                Document.project_id == project_id,
                Document.dossier_id == dossier_id,
            )
            .order_by(Document.document_id)
            .limit(limit)
        )
        if after is not None:
            statement = statement.where(Document.document_id > after)
        return tuple(_document(row) for row in self._scalars(statement))

    def document(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        document_id: UUID,
        *,
        lock: bool,
    ) -> DocumentRecord | None:
        statement = select(Document).where(
            Document.organization_id == organization_id,
            Document.workspace_id == workspace_id,
            Document.project_id == project_id,
            Document.dossier_id == dossier_id,
            Document.document_id == document_id,
        )
        if lock:
            statement = statement.with_for_update(of=Document)
        row = self._scalar(statement)
        return None if row is None else _document(row)

    def archive_document(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        document_id: UUID,
        updated_at: datetime,
    ) -> None:
        row = self._scalar(
            select(Document)
            .where(
                Document.organization_id == organization_id,
                Document.workspace_id == workspace_id,
                Document.project_id == project_id,
                Document.dossier_id == dossier_id,
                Document.document_id == document_id,
            )
            .with_for_update(of=Document)
        )
        if row is None:
            raise IntakeNotFoundError("resource not found")
        if row.status is DbDocumentStatus.ARCHIVED:
            raise IntakeConflictError("resource conflict")
        row.status, row.updated_at = DbDocumentStatus.ARCHIVED, updated_at
        self._flush()

    def update_document(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        document_id: UUID,
        *,
        status: AppDocumentStatus,
        updated_at: datetime,
    ) -> DocumentRecord:
        row = self._scalar(
            select(Document)
            .where(
                Document.organization_id == organization_id,
                Document.workspace_id == workspace_id,
                Document.project_id == project_id,
                Document.dossier_id == dossier_id,
                Document.document_id == document_id,
            )
            .with_for_update(of=Document)
        )
        if row is None:
            raise IntakeNotFoundError("resource not found")
        row.status, row.updated_at = DbDocumentStatus(status.value), updated_at
        self._flush()
        return _document(row)

    def list_expired_uploads(self, cutoff: datetime, limit: int) -> tuple[DocumentRecord, ...]:
        statement = (
            select(Document)
            .where(
                Document.status == DbDocumentStatus.UPLOADING,
                Document.updated_at < cutoff,
            )
            .order_by(Document.updated_at, Document.document_id)
            .limit(limit)
            .with_for_update(skip_locked=True, of=Document)
        )
        return tuple(_document(row) for row in self._scalars(statement))


def create_intake_transaction_factory(
    session_factory: Callable[[], Session],
) -> Callable[[], SQLAlchemyIntakeTransaction]:
    def factory() -> SQLAlchemyIntakeTransaction:
        return SQLAlchemyIntakeTransaction(acquire_session(session_factory))

    return factory


def create_intake_service(session_factory: object) -> IntakeService:
    if not callable(session_factory):
        raise TypeError("intake session factory is not callable")
    typed = cast(Callable[[], Session], session_factory)
    storage = None
    bucket = os.environ.get("AFOS_DOCUMENT_STORAGE_BUCKET")
    endpoint = os.environ.get("AFOS_DOCUMENT_STORAGE_ENDPOINT")
    access_key = _secret_environment_value(
        "AFOS_DOCUMENT_STORAGE_ACCESS_KEY_ID", "AFOS_DOCUMENT_STORAGE_ACCESS_KEY_ID_FILE"
    )
    secret_key = _secret_environment_value(
        "AFOS_DOCUMENT_STORAGE_SECRET_ACCESS_KEY", "AFOS_DOCUMENT_STORAGE_SECRET_ACCESS_KEY_FILE"
    )
    region = os.environ.get("AFOS_DOCUMENT_STORAGE_REGION", "us-east-1")
    if endpoint and bucket and access_key and secret_key:
        try:
            storage = S3CompatibleDocumentStorage(
                S3StorageSettings(endpoint, bucket, access_key, secret_key, region)
            )
        except Exception:
            storage = None
    return IntakeService(
        create_intake_transaction_factory(typed), storage=storage, storage_bucket=bucket
    )


def _secret_environment_value(name: str, file_name: str) -> str | None:
    direct = os.environ.get(name)
    mounted = os.environ.get(file_name)
    if direct is not None and mounted is not None:
        return None
    if mounted is None:
        return direct
    try:
        return Path(mounted).read_text(encoding="utf-8").rstrip("\r\n")
    except (OSError, UnicodeError):
        return None
