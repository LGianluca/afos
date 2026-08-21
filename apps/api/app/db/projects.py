"""SQLAlchemy adapter for the governed Project transaction port."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.application.projects import (
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectRecord,
    ProjectService,
)
from app.application.projects import (
    ProjectStatus as ApplicationProjectStatus,
)
from app.application.tenancy import WorkspaceAccess, WorkspaceRecord
from app.db.models.projects import Project
from app.db.models.projects import ProjectStatus as DatabaseProjectStatus
from app.db.models.tenancy import (
    Organization,
    OrganizationMembership,
    Workspace,
    WorkspaceMembership,
)
from app.db.models.user import User, UserStatus
from app.db.models.user_session import UserSession
from app.db.session import acquire_session
from app.persistence.errors import PersistenceOperationError

_OPERATION_FAILED = "project persistence operation failed"
_COMMIT_FAILED = "project persistence commit failed"
_ROLLBACK_FAILED = "project persistence rollback failed"
_CLOSE_FAILED = "project persistence close failed"

_NORMALIZED_NAME_CONSTRAINT = "uq_projects_workspace_normalized_name"


def _constraint_name(error: IntegrityError) -> str | None:
    try:
        name = error.orig.diag.constraint_name
    except Exception:
        return None
    return name if type(name) is str else None


def _workspace(row: Workspace) -> WorkspaceRecord:
    return WorkspaceRecord(
        workspace_id=row.workspace_id,
        organization_id=row.organization_id,
        display_name=row.display_name,
        normalized_name=row.normalized_name,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _project(row: Project) -> ProjectRecord:
    return ProjectRecord(
        project_id=row.project_id,
        organization_id=row.organization_id,
        workspace_id=row.workspace_id,
        display_name=row.display_name,
        normalized_name=row.normalized_name,
        status=ApplicationProjectStatus(row.status.value),
        created_by_user_id=row.created_by_user_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class SQLAlchemyProjectTransaction:
    """One non-reusable SQLAlchemy session implementing the Project port."""

    def __init__(self, session: Session) -> None:
        self._session = session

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

    def _flush(self) -> None:
        try:
            self._session.flush()
        except IntegrityError as error:
            if _constraint_name(error) == _NORMALIZED_NAME_CONSTRAINT:
                raise ProjectConflictError("resource conflict") from None
            raise PersistenceOperationError(_OPERATION_FAILED) from None
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None

    def _add(self, row: object) -> None:
        try:
            self._session.add(row)
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None

    def _scalar(self, statement: Select):
        try:
            return self._session.scalar(statement)
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None

    def _scalars(self, statement: Select) -> tuple:
        try:
            return tuple(self._session.scalars(statement))
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None

    def principal_is_active(
        self,
        user_id: UUID,
        session_id: UUID,
        now: datetime,
        *,
        lock: bool,
    ) -> bool:
        user_statement = select(User).where(User.user_id == user_id)
        session_statement = select(UserSession).where(
            UserSession.session_id == session_id,
            UserSession.user_id == user_id,
        )

        if lock:
            user_statement = user_statement.with_for_update(of=User)
            session_statement = session_statement.with_for_update(of=UserSession)

        user = self._scalar(user_statement)
        user_session = self._scalar(session_statement)

        return (
            user is not None
            and user.status is UserStatus.ACTIVE
            and user_session is not None
            and user_session.revoked_at is None
            and user_session.expires_at > now
        )

    def workspace_access(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        actor_user_id: UUID,
        *,
        lock: bool = False,
    ) -> WorkspaceAccess | None:
        if lock:
            organization = self._scalar(
                select(Organization)
                .where(Organization.organization_id == organization_id)
                .with_for_update(of=Organization)
            )
            organization_membership = self._scalar(
                select(OrganizationMembership)
                .where(
                    OrganizationMembership.organization_id == organization_id,
                    OrganizationMembership.user_id == actor_user_id,
                )
                .with_for_update(of=OrganizationMembership)
            )
            workspace = self._scalar(
                select(Workspace)
                .where(
                    Workspace.organization_id == organization_id,
                    Workspace.workspace_id == workspace_id,
                )
                .with_for_update(of=Workspace)
            )
            workspace_membership = self._scalar(
                select(WorkspaceMembership)
                .where(
                    WorkspaceMembership.organization_id == organization_id,
                    WorkspaceMembership.workspace_id == workspace_id,
                    WorkspaceMembership.user_id == actor_user_id,
                )
                .with_for_update(of=WorkspaceMembership)
            )

            if (
                organization is None
                or organization_membership is None
                or workspace is None
            ):
                return None

            return WorkspaceAccess(
                workspace=_workspace(workspace),
                organization_status=organization.status,
                actor_organization_role=organization_membership.role,
                actor_workspace_role=(
                    None
                    if workspace_membership is None
                    else workspace_membership.role
                ),
            )

        statement = (
            select(
                Workspace,
                Organization.status,
                OrganizationMembership.role,
                WorkspaceMembership.role,
            )
            .join(
                Organization,
                Organization.organization_id == Workspace.organization_id,
            )
            .join(
                OrganizationMembership,
                OrganizationMembership.organization_id
                == Workspace.organization_id,
            )
            .outerjoin(
                WorkspaceMembership,
                (
                    WorkspaceMembership.organization_id
                    == Workspace.organization_id
                )
                & (
                    WorkspaceMembership.workspace_id
                    == Workspace.workspace_id
                )
                & (WorkspaceMembership.user_id == actor_user_id),
            )
            .where(
                Workspace.organization_id == organization_id,
                Workspace.workspace_id == workspace_id,
                OrganizationMembership.user_id == actor_user_id,
            )
        )

        try:
            row = self._session.execute(statement).one_or_none()
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None

        if row is None:
            return None

        return WorkspaceAccess(
            workspace=_workspace(row[0]),
            organization_status=row[1],
            actor_organization_role=row[2],
            actor_workspace_role=row[3],
        )

    def create_project(self, project: ProjectRecord) -> None:
        self._add(
            Project(
                project_id=project.project_id,
                organization_id=project.organization_id,
                workspace_id=project.workspace_id,
                display_name=project.display_name,
                normalized_name=project.normalized_name,
                status=DatabaseProjectStatus(project.status.value),
                created_by_user_id=project.created_by_user_id,
                created_at=project.created_at,
                updated_at=project.updated_at,
            )
        )
        self._flush()

    def list_projects(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        after: UUID | None,
        limit: int,
    ) -> tuple[ProjectRecord, ...]:
        statement = (
            select(Project)
            .where(
                Project.organization_id == organization_id,
                Project.workspace_id == workspace_id,
            )
            .order_by(Project.project_id)
            .limit(limit)
        )

        if after is not None:
            statement = statement.where(Project.project_id > after)

        return tuple(_project(row) for row in self._scalars(statement))

    def project(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        *,
        lock: bool = False,
    ) -> ProjectRecord | None:
        statement = select(Project).where(
            Project.organization_id == organization_id,
            Project.workspace_id == workspace_id,
            Project.project_id == project_id,
        )

        if lock:
            statement = statement.with_for_update(of=Project)

        row = self._scalar(statement)
        return None if row is None else _project(row)

    def rename_project(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        display_name: str,
        normalized_name: str,
        updated_at: datetime,
    ) -> ProjectRecord:
        row = self._locked_project(
            organization_id,
            workspace_id,
            project_id,
        )

        if row.status is DatabaseProjectStatus.ARCHIVED:
            raise ProjectConflictError("resource conflict")

        row.display_name = display_name
        row.normalized_name = normalized_name
        row.updated_at = updated_at
        self._flush()

        return _project(row)

    def archive_project(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        updated_at: datetime,
    ) -> None:
        row = self._locked_project(
            organization_id,
            workspace_id,
            project_id,
        )

        if row.status is DatabaseProjectStatus.ARCHIVED:
            raise ProjectConflictError("resource conflict")

        row.status = DatabaseProjectStatus.ARCHIVED
        row.updated_at = updated_at
        self._flush()

    def _locked_project(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
    ) -> Project:
        row = self._scalar(
            select(Project)
            .where(
                Project.organization_id == organization_id,
                Project.workspace_id == workspace_id,
                Project.project_id == project_id,
            )
            .with_for_update(of=Project)
        )

        if row is None:
            raise ProjectNotFoundError("resource not found")

        return row


def create_project_transaction_factory(
    session_factory: Callable[[], Session],
) -> Callable[[], SQLAlchemyProjectTransaction]:
    """Acquire a fresh PR51-governed session for every Project transaction."""

    def factory() -> SQLAlchemyProjectTransaction:
        return SQLAlchemyProjectTransaction(acquire_session(session_factory))

    return factory


def create_project_service(session_factory: object) -> ProjectService:
    """Build the per-application Project service from the shared session factory."""
    if not callable(session_factory):
        raise TypeError("project session factory is not callable")
    typed_session_factory = cast(Callable[[], Session], session_factory)
    return ProjectService(
        create_project_transaction_factory(typed_session_factory)
    )

