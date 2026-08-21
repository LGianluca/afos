"""Transport- and adapter-neutral Project application boundary."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol, TypeVar
from uuid import UUID, uuid4

from app.application.authentication import AuthenticationRequiredError
from app.application.tenancy import (
    Actor,
    OrganizationRole,
    OrganizationStatus,
    TenancyValidationError,
    WorkspaceAccess,
    WorkspaceRole,
    WorkspaceStatus,
    normalize_workspace_name,
)
from app.persistence.unit_of_work import UnitOfWork, unit_of_work_scope

DEFAULT_PROJECT_PAGE_SIZE = 50
MAX_PROJECT_PAGE_SIZE = 100


class ProjectError(RuntimeError):
    """Base class for sanitized Project failures."""


class ProjectValidationError(ProjectError, ValueError):
    """The request does not satisfy the Project input contract."""


class ProjectAuthorizationDeniedError(ProjectError):
    """The actor knows the workspace but lacks the requested capability."""


class ProjectNotFoundError(ProjectError):
    """A resource is absent or intentionally hidden from the actor."""


class ProjectConflictError(ProjectError):
    """A uniqueness or governed-state invariant prevents the operation."""


class ProjectStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class ProjectPermission(StrEnum):
    CREATE_PROJECT = "CREATE_PROJECT"
    READ_PROJECT = "READ_PROJECT"
    UPDATE_PROJECT = "UPDATE_PROJECT"
    ARCHIVE_PROJECT = "ARCHIVE_PROJECT"


@dataclass(frozen=True, slots=True, repr=False)
class ProjectRecord:
    project_id: UUID
    organization_id: UUID
    workspace_id: UUID
    display_name: str
    normalized_name: str
    status: ProjectStatus
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime


T = TypeVar("T")


@dataclass(frozen=True, slots=True, repr=False)
class ProjectPage[T]:
    items: tuple[T, ...]
    next_cursor: UUID | None


class ProjectTransaction(UnitOfWork, Protocol):
    """Authoritative port implemented by the concrete PR57 adapter.

    A factory must return a fresh, non-reusable transaction. Mutations lock in
    global order User -> UserSession -> Organization -> Workspace -> Project.
    Lifecycle and the sole commit belong to ``unit_of_work_scope``.
    """

    def principal_is_active(
        self,
        user_id: UUID,
        session_id: UUID,
        now: datetime,
        *,
        lock: bool,
    ) -> bool: ...

    def workspace_access(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        actor_user_id: UUID,
        *,
        lock: bool,
    ) -> WorkspaceAccess | None: ...

    def create_project(self, project: ProjectRecord) -> None: ...

    def list_projects(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        after: UUID | None,
        limit: int,
    ) -> tuple[ProjectRecord, ...]: ...

    def project(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        *,
        lock: bool,
    ) -> ProjectRecord | None: ...

    def rename_project(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        display_name: str,
        normalized_name: str,
        updated_at: datetime,
    ) -> ProjectRecord: ...

    def archive_project(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        updated_at: datetime,
    ) -> None: ...


class ProjectTransactionFactory(Protocol):
    def __call__(self) -> ProjectTransaction: ...


class ProjectClock(Protocol):
    def __call__(self) -> datetime: ...


class ProjectIdFactory(Protocol):
    def __call__(self) -> UUID: ...


def utc_now() -> datetime:
    return datetime.now(UTC)


def normalize_project_name(value: object) -> tuple[str, str]:
    """Apply the authoritative Workspace-compatible NFKC name policy."""
    if type(value) is not str:
        raise ProjectValidationError("project request is invalid")
    try:
        return normalize_workspace_name(value)
    except (TenancyValidationError, UnicodeError):
        raise ProjectValidationError("project request is invalid") from None


def is_project_allowed(
    organization_role: OrganizationRole | None,
    workspace_role: WorkspaceRole | None,
    permission: ProjectPermission,
) -> bool:
    """Return the single authoritative, fail-closed Project RBAC decision."""
    if organization_role in {OrganizationRole.OWNER, OrganizationRole.ADMIN}:
        return True
    if organization_role is not OrganizationRole.MEMBER or workspace_role is None:
        return False
    if permission is ProjectPermission.READ_PROJECT:
        return workspace_role in {
            WorkspaceRole.MANAGER,
            WorkspaceRole.CONTRIBUTOR,
            WorkspaceRole.VIEWER,
        }
    if permission in {ProjectPermission.CREATE_PROJECT, ProjectPermission.UPDATE_PROJECT}:
        return workspace_role in {WorkspaceRole.MANAGER, WorkspaceRole.CONTRIBUTOR}
    if permission is ProjectPermission.ARCHIVE_PROJECT:
        return workspace_role is WorkspaceRole.MANAGER
    return False


class ProjectService:
    """Coordinate Project operations through exactly one governed UoW each."""

    def __init__(
        self,
        transaction_factory: ProjectTransactionFactory,
        *,
        clock: ProjectClock = utc_now,
        id_factory: ProjectIdFactory = uuid4,
    ) -> None:
        self._transaction_factory = transaction_factory
        self._clock = clock
        self._id_factory = id_factory

    def create_project(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        display_name: object,
    ) -> ProjectRecord:
        self._require_actor(actor)
        organization_id = self._uuid(organization_id)
        workspace_id = self._uuid(workspace_id)
        name, normalized_name = normalize_project_name(display_name)
        now = self._now()
        project = ProjectRecord(
            project_id=self._new_id(),
            organization_id=organization_id,
            workspace_id=workspace_id,
            display_name=name,
            normalized_name=normalized_name,
            status=ProjectStatus.ACTIVE,
            created_by_user_id=actor.user_id,
            created_at=now,
            updated_at=now,
        )
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=True)
            access = self._workspace_access(
                transaction, actor, organization_id, workspace_id, lock=True
            )
            self._require_permission(access, ProjectPermission.CREATE_PROJECT)
            transaction.create_project(project)
        return project

    def list_projects(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        *,
        after: UUID | None = None,
        limit: int = DEFAULT_PROJECT_PAGE_SIZE,
    ) -> ProjectPage[ProjectRecord]:
        self._require_actor(actor)
        organization_id = self._uuid(organization_id)
        workspace_id = self._uuid(workspace_id)
        after, limit = self._page_input(after, limit)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=False)
            access = self._workspace_access(
                transaction, actor, organization_id, workspace_id, lock=False
            )
            self._require_permission(access, ProjectPermission.READ_PROJECT)
            rows = transaction.list_projects(organization_id, workspace_id, after, limit + 1)
        return self._page(rows, limit)

    def get_project(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
    ) -> ProjectRecord:
        return self._read_or_mutate(
            actor,
            organization_id,
            workspace_id,
            project_id,
            ProjectPermission.READ_PROJECT,
        )

    def update_project(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        display_name: object,
    ) -> ProjectRecord:
        self._require_actor(actor)
        organization_id, workspace_id, project_id = self._scoped_ids(
            organization_id, workspace_id, project_id
        )
        name, normalized_name = normalize_project_name(display_name)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=True)
            access = self._workspace_access(
                transaction, actor, organization_id, workspace_id, lock=True
            )
            self._require_permission(access, ProjectPermission.UPDATE_PROJECT)
            project = self._project(
                transaction, organization_id, workspace_id, project_id, lock=True
            )
            self._require_active(project)
            result = transaction.rename_project(
                organization_id,
                workspace_id,
                project_id,
                name,
                normalized_name,
                now,
            )
        return result

    def archive_project(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
    ) -> None:
        self._require_actor(actor)
        organization_id, workspace_id, project_id = self._scoped_ids(
            organization_id, workspace_id, project_id
        )
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=True)
            access = self._workspace_access(
                transaction, actor, organization_id, workspace_id, lock=True
            )
            self._require_permission(access, ProjectPermission.ARCHIVE_PROJECT)
            project = self._project(
                transaction, organization_id, workspace_id, project_id, lock=True
            )
            self._require_active(project)
            transaction.archive_project(organization_id, workspace_id, project_id, now)

    def _read_or_mutate(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        permission: ProjectPermission,
    ) -> ProjectRecord:
        self._require_actor(actor)
        organization_id, workspace_id, project_id = self._scoped_ids(
            organization_id, workspace_id, project_id
        )
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=False)
            access = self._workspace_access(
                transaction, actor, organization_id, workspace_id, lock=False
            )
            self._require_permission(access, permission)
            return self._project(transaction, organization_id, workspace_id, project_id, lock=False)

    @staticmethod
    def _workspace_access(
        transaction: ProjectTransaction,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        *,
        lock: bool,
    ) -> WorkspaceAccess:
        access = transaction.workspace_access(
            organization_id, workspace_id, actor.user_id, lock=lock
        )
        if access is None or not is_project_allowed(
            access.actor_organization_role,
            access.actor_workspace_role,
            ProjectPermission.READ_PROJECT,
        ):
            raise ProjectNotFoundError("resource not found")
        if (
            access.organization_status is not OrganizationStatus.ACTIVE
            or access.workspace.status is not WorkspaceStatus.ACTIVE
        ):
            raise ProjectConflictError("resource conflict")
        return access

    @staticmethod
    def _project(
        transaction: ProjectTransaction,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        *,
        lock: bool,
    ) -> ProjectRecord:
        project = transaction.project(organization_id, workspace_id, project_id, lock=lock)
        if project is None:
            raise ProjectNotFoundError("resource not found")
        return project

    @staticmethod
    def _require_active(project: ProjectRecord) -> None:
        if project.status is not ProjectStatus.ACTIVE:
            raise ProjectConflictError("resource conflict")

    @staticmethod
    def _require_permission(access: WorkspaceAccess, permission: ProjectPermission) -> None:
        if not is_project_allowed(
            access.actor_organization_role, access.actor_workspace_role, permission
        ):
            raise ProjectAuthorizationDeniedError("authorization denied")

    @staticmethod
    def _require_actor(actor: Actor) -> None:
        if (
            type(actor) is not Actor
            or type(actor.user_id) is not UUID
            or type(actor.session_id) is not UUID
        ):
            raise AuthenticationRequiredError("authentication required")

    @staticmethod
    def _require_principal(
        transaction: ProjectTransaction,
        actor: Actor,
        now: datetime,
        *,
        lock: bool,
    ) -> None:
        if not transaction.principal_is_active(actor.user_id, actor.session_id, now, lock=lock):
            raise AuthenticationRequiredError("authentication required")

    @staticmethod
    def _uuid(value: UUID) -> UUID:
        if type(value) is not UUID:
            raise ProjectValidationError("project request is invalid")
        return value

    @classmethod
    def _scoped_ids(
        cls, organization_id: UUID, workspace_id: UUID, project_id: UUID
    ) -> tuple[UUID, UUID, UUID]:
        return cls._uuid(organization_id), cls._uuid(workspace_id), cls._uuid(project_id)

    def _now(self) -> datetime:
        value = self._clock()
        if type(value) is not datetime or value.tzinfo is None or value.utcoffset() is None:
            raise ProjectError("project clock is invalid")
        return value

    def _new_id(self) -> UUID:
        value = self._id_factory()
        if type(value) is not UUID:
            raise ProjectError("project identifier factory is invalid")
        return value

    @staticmethod
    def _page_input(after: UUID | None, limit: int) -> tuple[UUID | None, int]:
        if after is not None and type(after) is not UUID:
            raise ProjectValidationError("project request is invalid")
        if type(limit) is not int or not 1 <= limit <= MAX_PROJECT_PAGE_SIZE:
            raise ProjectValidationError("project request is invalid")
        return after, limit

    @staticmethod
    def _page(rows: tuple[ProjectRecord, ...], limit: int) -> ProjectPage[ProjectRecord]:
        items = rows[:limit]
        next_cursor = items[-1].project_id if len(rows) > limit and items else None
        return ProjectPage(items=items, next_cursor=next_cursor)


__all__ = [
    "DEFAULT_PROJECT_PAGE_SIZE",
    "MAX_PROJECT_PAGE_SIZE",
    "ProjectAuthorizationDeniedError",
    "ProjectConflictError",
    "ProjectError",
    "ProjectNotFoundError",
    "ProjectPage",
    "ProjectPermission",
    "ProjectRecord",
    "ProjectService",
    "ProjectStatus",
    "ProjectTransaction",
    "ProjectTransactionFactory",
    "ProjectValidationError",
    "is_project_allowed",
    "normalize_project_name",
]
