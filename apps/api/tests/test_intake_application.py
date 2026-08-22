from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

import pytest

from app.application.intake import (
    DocumentRecord,
    DocumentStatus,
    DossierRecord,
    DossierStatus,
    IntakeConflictError,
    IntakeService,
)
from app.application.projects import ProjectRecord, ProjectStatus
from app.application.tenancy import (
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
        DocumentStatus.REGISTERED,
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
