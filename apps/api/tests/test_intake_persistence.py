from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from alembic.config import Config
from sqlalchemy import delete, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from app.application.intake import (
    DocumentRecord,
    DocumentStatus,
    DossierRecord,
    DossierStatus,
    IntakeConflictError,
)
from app.application.projects import ProjectStatus
from app.application.tenancy import OrganizationStatus, WorkspaceStatus
from app.db.base import Base
from app.db.intake import SQLAlchemyIntakeTransaction
from app.db.models.document import Document
from app.db.models.dossier import Dossier
from app.db.models.projects import Project
from app.db.models.projects import ProjectStatus as DatabaseProjectStatus
from app.db.models.tenancy import Organization, Workspace
from app.db.models.user import User, UserStatus
from app.db.session import create_engine_from_url, create_session_factory
from app.persistence.errors import PersistenceOperationError

NOW = datetime(2026, 8, 21, 18, 0, tzinfo=UTC)
ORG = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
WORKSPACE = UUID("bbbbbbbb-bbbb-4bbb-8bb2-bbbbbbbbbbbb")
PROJECT_ID = UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
DOSSIER_ID = UUID("dddddddd-dddd-4ddd-8ddd-dddddddddddd")
DOCUMENT_ID = UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee")
USER = UUID("11111111-1111-4111-8111-111111111111")
API_ROOT = Path(__file__).parents[1]
ALEMBIC_CONFIG = API_ROOT / "alembic.ini"


def _dossier() -> DossierRecord:
    return DossierRecord(
        DOSSIER_ID,
        ORG,
        WORKSPACE,
        PROJECT_ID,
        "Dossier",
        "dossier",
        DossierStatus.ACTIVE,
        USER,
        NOW,
        NOW,
    )


def _document() -> DocumentRecord:
    return DocumentRecord(
        DOCUMENT_ID,
        ORG,
        WORKSPACE,
        PROJECT_ID,
        DOSSIER_ID,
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


def test_intake_metadata_has_tenant_safe_constraints_and_no_binary_column() -> None:
    dossiers = Base.metadata.tables["dossiers"]
    documents = Base.metadata.tables["documents"]
    dossier_constraints = {str(item.name) for item in dossiers.constraints}
    document_constraints = {str(item.name) for item in documents.constraints}

    assert "fk_dossiers_organization_workspace_project_projects" in dossier_constraints
    assert "fk_documents_scope_dossiers" in document_constraints
    assert "uq_documents_dossier_sha256_digest" in document_constraints
    column_names = set(documents.columns.keys())
    assert {"media_type", "byte_size", "sha256_digest"} <= column_names
    assert not {"content", "payload", "blob", "body"} & column_names


@pytest.mark.parametrize(
    ("constraint", "expected"),
    [
        ("uq_documents_dossier_sha256_digest", IntakeConflictError),
        ("private_constraint", PersistenceOperationError),
    ],
)
def test_named_intake_collisions_are_sanitized(
    constraint: str,
    expected: type[Exception],
) -> None:
    session = MagicMock(spec=Session)
    original = SimpleNamespace(diag=SimpleNamespace(constraint_name=constraint))
    session.flush.side_effect = IntegrityError("private database marker", {}, original)
    transaction = SQLAlchemyIntakeTransaction(session)

    with pytest.raises(expected) as captured:
        transaction.create_document(_document())

    assert "private" not in repr(captured.value)


def test_locked_dossier_lookup_is_fully_tenant_scoped() -> None:
    session = MagicMock(spec=Session)
    session.scalar.return_value = None

    assert (
        SQLAlchemyIntakeTransaction(session).dossier(
            ORG,
            WORKSPACE,
            PROJECT_ID,
            DOSSIER_ID,
            lock=True,
        )
        is None
    )

    statement = session.scalar.call_args.args[0]
    sql = " ".join(str(statement.compile(dialect=postgresql.dialect())).split())
    assert "dossiers.organization_id" in sql
    assert "dossiers.workspace_id" in sql
    assert "dossiers.project_id" in sql
    assert "dossiers.dossier_id" in sql
    assert sql.endswith("FOR UPDATE OF dossiers")


def _database_url() -> str:
    value = os.environ.get("AFOS_TEST_DATABASE_URL")
    if value is None:
        pytest.skip("AFOS_TEST_DATABASE_URL is not configured for this test runtime")
    return value


def test_real_postgresql_intake_round_trip_lifecycle_and_workspace_cascade(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = _database_url()
    monkeypatch.setenv("AFOS_DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine_from_url(database_url)
    session_factory = create_session_factory(engine)

    try:
        with session_factory() as seed:
            seed.add_all(
                [
                    User(
                        user_id=USER,
                        email_normalized="intake-owner@example.com",
                        display_name="Intake Owner",
                        status=UserStatus.ACTIVE,
                        created_at=NOW,
                        updated_at=NOW,
                    ),
                    Organization(
                        organization_id=ORG,
                        display_name="Organization",
                        status=OrganizationStatus.ACTIVE,
                        created_at=NOW,
                        updated_at=NOW,
                    ),
                ]
            )
            seed.flush()
            seed.add(
                Workspace(
                    workspace_id=WORKSPACE,
                    organization_id=ORG,
                    display_name="Workspace",
                    normalized_name="workspace",
                    status=WorkspaceStatus.ACTIVE,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            seed.flush()
            seed.add(
                Project(
                    project_id=PROJECT_ID,
                    organization_id=ORG,
                    workspace_id=WORKSPACE,
                    display_name="Project",
                    normalized_name="project",
                    status=DatabaseProjectStatus(ProjectStatus.ACTIVE.value),
                    created_by_user_id=USER,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            seed.commit()

        create = SQLAlchemyIntakeTransaction(session_factory())
        create.create_dossier(_dossier())
        create.create_document(_document())
        create.commit()
        create.close()

        mutate = SQLAlchemyIntakeTransaction(session_factory())
        assert mutate.dossier(ORG, WORKSPACE, PROJECT_ID, DOSSIER_ID, lock=False)
        assert mutate.document(
            ORG,
            WORKSPACE,
            PROJECT_ID,
            DOSSIER_ID,
            DOCUMENT_ID,
            lock=False,
        )
        mutate.archive_document(
            ORG,
            WORKSPACE,
            PROJECT_ID,
            DOSSIER_ID,
            DOCUMENT_ID,
            NOW,
        )
        mutate.archive_dossier(ORG, WORKSPACE, PROJECT_ID, DOSSIER_ID, NOW)
        mutate.commit()
        mutate.close()

        with session_factory() as verification:
            assert verification.scalar(select(Document)).status.value == "ARCHIVED"
            assert verification.scalar(select(Dossier)).status.value == "ARCHIVED"
            verification.execute(delete(Workspace).where(Workspace.workspace_id == WORKSPACE))
            verification.commit()

        with session_factory() as verification:
            assert verification.scalar(select(Dossier)) is None
            assert verification.scalar(select(Document)) is None
    finally:
        engine.dispose()
