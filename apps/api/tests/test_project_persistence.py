from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.application.projects import (
    ProjectConflictError,
    ProjectRecord,
    ProjectStatus,
)
from app.application.tenancy import (
    OrganizationRole,
    OrganizationStatus,
    WorkspaceStatus,
)
from app.db.base import Base
from app.db.models.projects import Project
from app.db.models.tenancy import (
    Organization,
    OrganizationMembership,
    Workspace,
)
from app.db.models.user import User, UserStatus
from app.db.projects import SQLAlchemyProjectTransaction
from app.db.session import create_engine_from_url, create_session_factory
from app.persistence.errors import PersistenceOperationError

NOW = datetime(2026, 8, 21, 16, 0, tzinfo=UTC)
ORG = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
WORKSPACE = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
USER = UUID("11111111-1111-4111-8111-111111111111")
PROJECT = UUID("cccccccc-cccc-4ccc-8ccc-ccccccccccc1")
PROJECT_TWO = UUID("cccccccc-cccc-4ccc-8ccc-ccccccccccc2")
API_ROOT = Path(__file__).parents[1]
ALEMBIC_CONFIG = API_ROOT / "alembic.ini"


def _record(
    project_id: UUID = PROJECT,
    *,
    display_name: str = "Alpha",
    normalized_name: str = "alpha",
) -> ProjectRecord:
    return ProjectRecord(
        project_id=project_id,
        organization_id=ORG,
        workspace_id=WORKSPACE,
        display_name=display_name,
        normalized_name=normalized_name,
        status=ProjectStatus.ACTIVE,
        created_by_user_id=USER,
        created_at=NOW,
        updated_at=NOW,
    )


def test_project_metadata_exposes_governed_integrity() -> None:
    table = Base.metadata.tables["projects"]
    names = {str(constraint.name) for constraint in table.constraints}
    assert {
        "pk_projects",
        "fk_projects_created_by_user_id_users",
        "fk_projects_organization_workspace_workspaces",
        "uq_projects_workspace_normalized_name",
    } <= names
    assert {index.name for index in table.indexes} == {
        "ix_projects_org_workspace_project"
    }


@pytest.mark.parametrize(
    ("constraint", "expected"),
    [
        ("uq_projects_workspace_normalized_name", ProjectConflictError),
        ("private_unexpected_constraint", PersistenceOperationError),
    ],
)
def test_integrity_failures_are_mapped_without_database_leakage(
    constraint: str,
    expected: type[Exception],
) -> None:
    session = MagicMock(spec=Session)
    original = SimpleNamespace(diag=SimpleNamespace(constraint_name=constraint))
    session.flush.side_effect = IntegrityError("sensitive marker", {}, original)
    transaction = SQLAlchemyProjectTransaction(session)

    with pytest.raises(expected) as captured:
        transaction.create_project(_record())

    assert session.flush.call_count == 1
    assert "sensitive" not in repr(captured.value)


def test_locked_project_lookup_is_tenant_scoped() -> None:
    session = MagicMock(spec=Session)
    session.scalar.return_value = None
    transaction = SQLAlchemyProjectTransaction(session)

    assert transaction.project(ORG, WORKSPACE, PROJECT, lock=True) is None

    statement = session.scalar.call_args.args[0]
    sql = " ".join(str(statement.compile(dialect=postgresql.dialect())).split())
    assert "projects.organization_id" in sql
    assert "projects.workspace_id" in sql
    assert "projects.project_id" in sql
    assert sql.endswith("FOR UPDATE OF projects")


def _database_url() -> str:
    value = os.environ.get("AFOS_TEST_DATABASE_URL")
    if value is None:
        pytest.skip("AFOS_TEST_DATABASE_URL is not configured for this test runtime")
    return value


def test_real_postgresql_project_round_trip_conflict_and_workspace_cascade(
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
                        email_normalized="project-owner@example.com",
                        display_name="Project Owner",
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
                OrganizationMembership(
                    organization_id=ORG,
                    user_id=USER,
                    role=OrganizationRole.OWNER,
                    created_at=NOW,
                )
            )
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
            seed.commit()

        create = SQLAlchemyProjectTransaction(session_factory())
        create.create_project(_record())
        create.commit()
        create.close()

        duplicate = SQLAlchemyProjectTransaction(session_factory())
        with pytest.raises(ProjectConflictError):
            duplicate.create_project(
                _record(PROJECT_TWO, display_name="ALPHA", normalized_name="alpha")
            )
        duplicate.rollback()
        duplicate.close()

        mutate = SQLAlchemyProjectTransaction(session_factory())
        listed = mutate.list_projects(ORG, WORKSPACE, None, 10)
        assert [item.project_id for item in listed] == [PROJECT]
        renamed = mutate.rename_project(
            ORG, WORKSPACE, PROJECT, "Renamed", "renamed", NOW
        )
        assert renamed.normalized_name == "renamed"
        mutate.archive_project(ORG, WORKSPACE, PROJECT, NOW)
        mutate.commit()
        mutate.close()

        with session_factory() as verification:
            persisted = verification.scalar(select(Project))
            assert persisted is not None
            assert persisted.status.value == "ARCHIVED"
            verification.execute(
                delete(Workspace).where(Workspace.workspace_id == WORKSPACE)
            )
            verification.commit()

        with session_factory() as verification:
            assert verification.scalar(select(Project)) is None
    finally:
        engine.dispose()
