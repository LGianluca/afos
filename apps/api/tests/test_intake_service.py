from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

import pytest

from app.services.document_storage import StoredObject, UploadInstruction
from app.services.intake import (
    DocumentRecord,
    DocumentStatus,
    DossierRecord,
    DossierStatus,
    IntakeConflictError,
    IntakeService,
)
from app.services.projects import ProjectRecord, ProjectStatus
from app.services.tenancy import (
    Actor,
    OrganizationRole,
    OrganizationStatus,
    WorkspaceRecord,
    WorkspaceStatus,
)

NOW = datetime(2026, 8, 21, 18, 0, tzinfo=UTC)
ORG = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
WORKSPACE = UUID("bbbbbbbb-bbbb-4bbb-8bb2-bbbbbbbbbbbb")
PROJECT = UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
DOSSIER = UUID("dddddddd-dddd-4ddd-8ddd-dddddddddddd")
DOCUMENT = UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee")
USER = UUID("11111111-1111-4111-8111-111111111111")
SESSION = UUID("22222222-2222-4222-8222-222222222222")
ACTOR = Actor(USER, SESSION)


def _workspace_access():
    return SimpleNamespace(
        workspace=WorkspaceRecord(
            workspace_id=WORKSPACE,
            organization_id=ORG,
            display_name="Workspace",
            normalized_name="workspace",
            status=WorkspaceStatus.ACTIVE,
            created_at=NOW,
            updated_at=NOW,
        ),
        organization_status=OrganizationStatus.ACTIVE,
        actor_organization_role=OrganizationRole.OWNER,
        actor_workspace_role=None,
    )


def _project() -> ProjectRecord:
    return ProjectRecord(
        PROJECT,
        ORG,
        WORKSPACE,
        "Project",
        "project",
        ProjectStatus.ACTIVE,
        USER,
        NOW,
        NOW,
    )


def _dossier(status: DossierStatus = DossierStatus.ACTIVE) -> DossierRecord:
    return DossierRecord(
        DOSSIER,
        ORG,
        WORKSPACE,
        PROJECT,
        "Dossier",
        "dossier",
        status,
        USER,
        NOW,
        NOW,
    )


def _document() -> DocumentRecord:
    return DocumentRecord(
        DOCUMENT,
        ORG,
        WORKSPACE,
        PROJECT,
        DOSSIER,
        "Documento.pdf",
        "documento.pdf",
        "application/pdf",
        1024,
        "a" * 64,
        DocumentStatus.AVAILABLE,
        USER,
        NOW,
        NOW,
    )


def _transaction() -> MagicMock:
    transaction = MagicMock()
    transaction.principal_is_active.return_value = True
    transaction.workspace_access.return_value = _workspace_access()
    transaction.project.return_value = _project()
    transaction.dossier.return_value = _dossier()
    return transaction


def test_create_dossier_uses_one_governed_unit_of_work() -> None:
    transaction = _transaction()
    service = IntakeService(
        lambda: transaction,
        clock=lambda: NOW,
        id_factory=lambda: DOSSIER,
    )

    result = service.create_dossier(ACTOR, ORG, WORKSPACE, PROJECT, "  Dossier  ")

    assert result == _dossier()
    transaction.principal_is_active.assert_called_once_with(USER, SESSION, NOW, lock=True)
    transaction.workspace_access.assert_called_once_with(ORG, WORKSPACE, USER, lock=True)
    transaction.project.assert_called_once_with(ORG, WORKSPACE, PROJECT, lock=True)
    transaction.create_dossier.assert_called_once_with(result)
    transaction.commit.assert_called_once_with()
    transaction.rollback.assert_not_called()
    transaction.close.assert_called_once_with()


def test_document_registration_is_idempotent_by_dossier_checksum() -> None:
    transaction = _transaction()
    existing = _document()
    transaction.document_by_digest.return_value = existing
    service = IntakeService(
        lambda: transaction,
        clock=lambda: NOW,
        id_factory=lambda: DOCUMENT,
    )

    result = service.register_document(
        ACTOR,
        ORG,
        WORKSPACE,
        PROJECT,
        DOSSIER,
        "Documento.pdf",
        "application/pdf",
        1024,
        "a" * 64,
    )

    assert result is existing
    transaction.document_by_digest.assert_called_once_with(
        ORG,
        WORKSPACE,
        PROJECT,
        DOSSIER,
        "a" * 64,
        lock=True,
    )
    transaction.create_document.assert_not_called()
    transaction.commit.assert_called_once_with()
    transaction.close.assert_called_once_with()


def test_archived_dossier_rejects_document_intake_and_rolls_back() -> None:
    transaction = _transaction()
    transaction.dossier.return_value = _dossier(DossierStatus.ARCHIVED)
    service = IntakeService(lambda: transaction, clock=lambda: NOW)

    with pytest.raises(IntakeConflictError, match="^resource conflict$"):
        service.register_document(
            ACTOR,
            ORG,
            WORKSPACE,
            PROJECT,
            DOSSIER,
            "Documento.pdf",
            "application/pdf",
            1024,
            "a" * 64,
        )

    transaction.create_document.assert_not_called()
    transaction.commit.assert_not_called()
    transaction.rollback.assert_called_once_with()
    transaction.close.assert_called_once_with()


def test_document_upload_initialization_persists_uploading_row_and_signed_headers() -> None:
    transaction = _transaction()
    transaction.document_by_digest.return_value = None
    storage = MagicMock()
    storage.upload_instruction.return_value = UploadInstruction(
        "https://storage.invalid/upload",
        "PUT",
        {"x-amz-meta-sha256": "a" * 64},
        NOW + timedelta(minutes=10),
    )
    service = IntakeService(
        lambda: transaction,
        clock=lambda: NOW,
        id_factory=lambda: DOCUMENT,
        storage=storage,
        storage_bucket="afos-documents",
    )

    result = service.initiate_document_upload(
        ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER, "Documento.pdf", "application/pdf", 1024, "a" * 64
    )

    assert result.document.status is DocumentStatus.UPLOADING
    assert result.document.storage_bucket == "afos-documents"
    assert result.document.storage_key.endswith(f"/{DOCUMENT}/revision-1")
    storage.upload_instruction.assert_called_once_with(
        bucket="afos-documents",
        key=result.document.storage_key,
        media_type="application/pdf",
        byte_size=1024,
        sha256_digest="a" * 64,
        expires_at=NOW + timedelta(minutes=10),
    )
    transaction.create_document.assert_called_once_with(result.document)


def test_document_upload_completion_requires_exact_object_metadata() -> None:
    transaction = _transaction()
    uploading = replace(
        _document(),
        status=DocumentStatus.UPLOADING,
        storage_bucket="afos-documents",
        storage_key="documents/test/revision-1",
    )
    transaction.document.return_value = uploading
    storage = MagicMock()
    storage.inspect.return_value = StoredObject(1024, "application/pdf", "a" * 64)
    completed = replace(uploading, status=DocumentStatus.AVAILABLE)
    transaction.update_document.return_value = completed
    service = IntakeService(lambda: transaction, clock=lambda: NOW, storage=storage)

    result = service.complete_document_upload(
        ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER, DOCUMENT
    )

    assert result.status is DocumentStatus.AVAILABLE
    storage.inspect.assert_called_once_with(
        bucket="afos-documents", key="documents/test/revision-1"
    )
    transaction.update_document.assert_called_once_with(
        ORG, WORKSPACE, PROJECT, DOSSIER, DOCUMENT,
        status=DocumentStatus.AVAILABLE, updated_at=NOW,
    )


def test_document_download_rejects_quarantined_object() -> None:
    transaction = _transaction()
    transaction.document.return_value = replace(
        _document(),
        status=DocumentStatus.QUARANTINED,
        storage_bucket="afos-documents",
        storage_key="documents/test/revision-1",
    )
    storage = MagicMock()
    service = IntakeService(lambda: transaction, clock=lambda: NOW, storage=storage)

    with pytest.raises(IntakeConflictError, match="^resource conflict$"):
        service.download_document(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER, DOCUMENT)

    storage.download_url.assert_not_called()


def test_expired_upload_cleanup_deletes_object_before_failing_row() -> None:
    transaction = _transaction()
    expired = replace(
        _document(),
        status=DocumentStatus.UPLOADING,
        storage_bucket="afos-documents",
        storage_key="documents/test/revision-1",
    )
    transaction.list_expired_uploads.return_value = (expired,)
    storage = MagicMock()
    service = IntakeService(lambda: transaction, clock=lambda: NOW, storage=storage)

    assert service.cleanup_expired_uploads() == 1

    storage.delete.assert_called_once_with(
        bucket="afos-documents", key="documents/test/revision-1"
    )
    transaction.update_document.assert_called_once_with(
        ORG, WORKSPACE, PROJECT, DOSSIER, DOCUMENT,
        status=DocumentStatus.FAILED, updated_at=NOW,
    )
