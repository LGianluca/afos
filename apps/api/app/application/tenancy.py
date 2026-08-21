"""Transport- and adapter-neutral organization, workspace, and RBAC boundary."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol, TypeVar
from uuid import UUID, uuid4

from app.application.authentication import AuthenticationRequiredError
from app.persistence.unit_of_work import UnitOfWork, unit_of_work_scope

MAX_TENANCY_NAME_CHARACTERS = 200
MAX_TENANCY_NAME_UTF8_BYTES = 800
MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 50


class TenancyError(RuntimeError):
    """Base class for sanitized tenancy failures."""


class TenancyValidationError(TenancyError, ValueError):
    """The request does not satisfy the tenancy input contract."""


class AuthorizationDeniedError(TenancyError):
    """The actor knows the resource but lacks the required capability."""


class ResourceNotFoundError(TenancyError):
    """A resource is absent or intentionally hidden from the actor."""


class ResourceConflictError(TenancyError):
    """A uniqueness or governed-state invariant prevents the operation."""


class OrganizationStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class WorkspaceStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class OrganizationRole(StrEnum):
    OWNER = "OWNER"
    ADMIN = "ADMIN"
    MEMBER = "MEMBER"


class WorkspaceRole(StrEnum):
    MANAGER = "MANAGER"
    CONTRIBUTOR = "CONTRIBUTOR"
    VIEWER = "VIEWER"


class TenancyPermission(StrEnum):
    READ_ORGANIZATION = "READ_ORGANIZATION"
    READ_ORGANIZATION_MEMBERS = "READ_ORGANIZATION_MEMBERS"
    MANAGE_ORGANIZATION_MEMBERS = "MANAGE_ORGANIZATION_MEMBERS"
    CREATE_WORKSPACE = "CREATE_WORKSPACE"
    READ_WORKSPACE = "READ_WORKSPACE"
    MANAGE_WORKSPACE_MEMBERS = "MANAGE_WORKSPACE_MEMBERS"


@dataclass(frozen=True, slots=True)
class Actor:
    user_id: UUID
    session_id: UUID


@dataclass(frozen=True, slots=True)
class OrganizationRecord:
    organization_id: UUID
    display_name: str
    status: OrganizationStatus
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class OrganizationMembershipRecord:
    organization_id: UUID
    user_id: UUID
    role: OrganizationRole
    created_at: datetime


@dataclass(frozen=True, slots=True)
class WorkspaceRecord:
    workspace_id: UUID
    organization_id: UUID
    display_name: str
    normalized_name: str
    status: WorkspaceStatus
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class WorkspaceMembershipRecord:
    organization_id: UUID
    workspace_id: UUID
    user_id: UUID
    role: WorkspaceRole
    created_at: datetime


@dataclass(frozen=True, slots=True)
class OrganizationAccess:
    organization: OrganizationRecord
    actor_role: OrganizationRole


@dataclass(frozen=True, slots=True)
class WorkspaceAccess:
    workspace: WorkspaceRecord
    organization_status: OrganizationStatus
    actor_organization_role: OrganizationRole
    actor_workspace_role: WorkspaceRole | None


T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Page[T]:
    items: tuple[T, ...]
    next_cursor: UUID | None


class TenancyTransaction(UnitOfWork, Protocol):
    def principal_is_active(
        self,
        user_id: UUID,
        session_id: UUID,
        now: datetime,
        *,
        lock: bool,
    ) -> bool: ...

    def create_organization_with_owner(
        self, organization: OrganizationRecord, owner: OrganizationMembershipRecord
    ) -> None: ...

    def list_organizations(
        self, actor_user_id: UUID, after: UUID | None, limit: int
    ) -> tuple[OrganizationRecord, ...]: ...

    def organization_access(
        self, organization_id: UUID, actor_user_id: UUID, *, lock: bool = False
    ) -> OrganizationAccess | None: ...

    def list_organization_members(
        self, organization_id: UUID, after: UUID | None, limit: int
    ) -> tuple[OrganizationMembershipRecord, ...]: ...

    def organization_membership(
        self, organization_id: UUID, user_id: UUID, *, lock: bool = False
    ) -> OrganizationMembershipRecord | None: ...

    def active_user_exists(self, user_id: UUID) -> bool: ...

    def add_organization_member(self, membership: OrganizationMembershipRecord) -> None: ...

    def change_organization_role(
        self, organization_id: UUID, user_id: UUID, role: OrganizationRole
    ) -> OrganizationMembershipRecord: ...

    def remove_organization_member(self, organization_id: UUID, user_id: UUID) -> None: ...

    def create_workspace(self, workspace: WorkspaceRecord) -> None: ...

    def list_workspaces(
        self,
        organization_id: UUID,
        actor_user_id: UUID,
        actor_role: OrganizationRole,
        after: UUID | None,
        limit: int,
    ) -> tuple[WorkspaceRecord, ...]: ...

    def workspace_access(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        actor_user_id: UUID,
        *,
        lock: bool = False,
    ) -> WorkspaceAccess | None: ...

    def list_workspace_members(
        self, organization_id: UUID, workspace_id: UUID, after: UUID | None, limit: int
    ) -> tuple[WorkspaceMembershipRecord, ...]: ...

    def put_workspace_member(
        self, membership: WorkspaceMembershipRecord
    ) -> WorkspaceMembershipRecord: ...

    def remove_workspace_member(
        self, organization_id: UUID, workspace_id: UUID, user_id: UUID
    ) -> None: ...


class TenancyTransactionFactory(Protocol):
    def __call__(self) -> TenancyTransaction: ...


class Clock(Protocol):
    def __call__(self) -> datetime: ...


class IdFactory(Protocol):
    def __call__(self) -> UUID: ...


def utc_now() -> datetime:
    return datetime.now(UTC)


def normalize_tenancy_display_name(value: object) -> str:
    """NFKC-normalize, trim, and deterministically collapse Unicode whitespace."""
    if type(value) is not str:
        raise TenancyValidationError("tenancy request is invalid")
    normalized = unicodedata.normalize("NFKC", value)
    if any(unicodedata.category(character) == "Cc" for character in normalized):
        raise TenancyValidationError("tenancy request is invalid")
    normalized = " ".join(normalized.split())
    if (
        not normalized
        or len(normalized) > MAX_TENANCY_NAME_CHARACTERS
        or len(normalized.encode("utf-8")) > MAX_TENANCY_NAME_UTF8_BYTES
    ):
        raise TenancyValidationError("tenancy request is invalid")
    return normalized


def normalize_workspace_name(value: object) -> tuple[str, str]:
    display_name = normalize_tenancy_display_name(value)
    normalized_name = display_name.casefold()
    if (
        len(normalized_name) > MAX_TENANCY_NAME_CHARACTERS
        or len(normalized_name.encode("utf-8")) > MAX_TENANCY_NAME_UTF8_BYTES
    ):
        raise TenancyValidationError("tenancy request is invalid")
    return display_name, normalized_name


def is_allowed(
    organization_role: OrganizationRole | None,
    workspace_role: WorkspaceRole | None,
    permission: TenancyPermission,
) -> bool:
    """Return the authoritative fail-closed RBAC decision."""
    if organization_role is None:
        return False
    if permission in {
        TenancyPermission.READ_ORGANIZATION,
        TenancyPermission.READ_ORGANIZATION_MEMBERS,
    }:
        return True
    if permission in {
        TenancyPermission.MANAGE_ORGANIZATION_MEMBERS,
        TenancyPermission.CREATE_WORKSPACE,
    }:
        return organization_role in {OrganizationRole.OWNER, OrganizationRole.ADMIN}
    if permission is TenancyPermission.READ_WORKSPACE:
        return organization_role in {OrganizationRole.OWNER, OrganizationRole.ADMIN} or (
            workspace_role is not None
        )
    if permission is TenancyPermission.MANAGE_WORKSPACE_MEMBERS:
        return organization_role in {OrganizationRole.OWNER, OrganizationRole.ADMIN} or (
            workspace_role is WorkspaceRole.MANAGER
        )
    return False


def _can_manage_organization_member(
    actor_role: OrganizationRole,
    target_role: OrganizationRole | None,
    requested_role: OrganizationRole | None,
) -> bool:
    if actor_role is OrganizationRole.OWNER:
        return True
    return (
        actor_role is OrganizationRole.ADMIN
        and (target_role is None or target_role is OrganizationRole.MEMBER)
        and (requested_role is None or requested_role is OrganizationRole.MEMBER)
    )


class TenancyService:
    """Coordinate tenant-scoped operations through one governed transaction each."""

    def __init__(
        self,
        transaction_factory: TenancyTransactionFactory,
        *,
        clock: Clock = utc_now,
        id_factory: IdFactory = uuid4,
    ) -> None:
        self._transaction_factory = transaction_factory
        self._clock = clock
        self._id_factory = id_factory

    def create_organization(self, actor: Actor, display_name: object) -> OrganizationRecord:
        self._require_actor_binding(actor)
        name = normalize_tenancy_display_name(display_name)
        now = self._now()
        organization = OrganizationRecord(
            organization_id=self._new_id(),
            display_name=name,
            status=OrganizationStatus.ACTIVE,
            created_at=now,
            updated_at=now,
        )
        owner = OrganizationMembershipRecord(
            organization_id=organization.organization_id,
            user_id=actor.user_id,
            role=OrganizationRole.OWNER,
            created_at=now,
        )
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=True)
            transaction.create_organization_with_owner(organization, owner)
        return organization

    def list_organizations(
        self, actor: Actor, *, after: UUID | None = None, limit: int = DEFAULT_PAGE_SIZE
    ) -> Page[OrganizationRecord]:
        self._require_actor_binding(actor)
        after, limit = self._page_input(after, limit)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=False)
            rows = transaction.list_organizations(actor.user_id, after, limit + 1)
        return self._page(rows, limit, lambda item: item.organization_id)

    def get_organization(self, actor: Actor, organization_id: UUID) -> OrganizationRecord:
        self._require_actor_binding(actor)
        organization_id = self._uuid(organization_id)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=False)
            access = self._organization_access_in(transaction, actor, organization_id)
            return access.organization

    def list_organization_members(
        self,
        actor: Actor,
        organization_id: UUID,
        *,
        after: UUID | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> Page[OrganizationMembershipRecord]:
        self._require_actor_binding(actor)
        organization_id = self._uuid(organization_id)
        after, limit = self._page_input(after, limit)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=False)
            access = self._organization_access_in(transaction, actor, organization_id)
            self._require_permission(
                access.actor_role, None, TenancyPermission.READ_ORGANIZATION_MEMBERS
            )
            rows = transaction.list_organization_members(organization_id, after, limit + 1)
        return self._page(rows, limit, lambda item: item.user_id)

    def add_organization_member(
        self,
        actor: Actor,
        organization_id: UUID,
        user_id: UUID,
        role: OrganizationRole,
    ) -> OrganizationMembershipRecord:
        self._require_actor_binding(actor)
        organization_id = self._uuid(organization_id)
        user_id = self._uuid(user_id)
        role = self._organization_role(role)
        now = self._now()
        membership = OrganizationMembershipRecord(organization_id, user_id, role, now)
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=True)
            access = self._organization_access_in(transaction, actor, organization_id, lock=True)
            self._require_permission(
                access.actor_role, None, TenancyPermission.MANAGE_ORGANIZATION_MEMBERS
            )
            if not _can_manage_organization_member(access.actor_role, None, role):
                raise AuthorizationDeniedError("authorization denied")
            if not transaction.active_user_exists(user_id):
                raise ResourceNotFoundError("resource not found")
            transaction.add_organization_member(membership)
        return membership

    def change_organization_role(
        self,
        actor: Actor,
        organization_id: UUID,
        user_id: UUID,
        role: OrganizationRole,
    ) -> OrganizationMembershipRecord:
        self._require_actor_binding(actor)
        organization_id = self._uuid(organization_id)
        user_id = self._uuid(user_id)
        role = self._organization_role(role)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=True)
            access = self._organization_access_in(transaction, actor, organization_id, lock=True)
            self._require_permission(
                access.actor_role, None, TenancyPermission.MANAGE_ORGANIZATION_MEMBERS
            )
            target = transaction.organization_membership(organization_id, user_id)
            if target is None:
                raise ResourceNotFoundError("resource not found")
            if not _can_manage_organization_member(access.actor_role, target.role, role):
                raise AuthorizationDeniedError("authorization denied")
            if target.role is role:
                if role in {OrganizationRole.OWNER, OrganizationRole.ADMIN}:
                    return transaction.change_organization_role(organization_id, user_id, role)
                return target
            return transaction.change_organization_role(organization_id, user_id, role)

    def remove_organization_member(
        self, actor: Actor, organization_id: UUID, user_id: UUID
    ) -> None:
        self._require_actor_binding(actor)
        organization_id = self._uuid(organization_id)
        user_id = self._uuid(user_id)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=True)
            access = self._organization_access_in(transaction, actor, organization_id, lock=True)
            self._require_permission(
                access.actor_role, None, TenancyPermission.MANAGE_ORGANIZATION_MEMBERS
            )
            target = transaction.organization_membership(organization_id, user_id)
            if target is None:
                raise ResourceNotFoundError("resource not found")
            if not _can_manage_organization_member(access.actor_role, target.role, None):
                raise AuthorizationDeniedError("authorization denied")
            transaction.remove_organization_member(organization_id, user_id)

    def create_workspace(
        self, actor: Actor, organization_id: UUID, display_name: object
    ) -> WorkspaceRecord:
        self._require_actor_binding(actor)
        organization_id = self._uuid(organization_id)
        name, normalized_name = normalize_workspace_name(display_name)
        now = self._now()
        workspace = WorkspaceRecord(
            workspace_id=self._new_id(),
            organization_id=organization_id,
            display_name=name,
            normalized_name=normalized_name,
            status=WorkspaceStatus.ACTIVE,
            created_at=now,
            updated_at=now,
        )
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=True)
            access = self._organization_access_in(transaction, actor, organization_id, lock=True)
            self._require_permission(access.actor_role, None, TenancyPermission.CREATE_WORKSPACE)
            transaction.create_workspace(workspace)
        return workspace

    def list_workspaces(
        self,
        actor: Actor,
        organization_id: UUID,
        *,
        after: UUID | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> Page[WorkspaceRecord]:
        self._require_actor_binding(actor)
        organization_id = self._uuid(organization_id)
        after, limit = self._page_input(after, limit)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=False)
            access = self._organization_access_in(transaction, actor, organization_id)
            rows = transaction.list_workspaces(
                organization_id, actor.user_id, access.actor_role, after, limit + 1
            )
        return self._page(rows, limit, lambda item: item.workspace_id)

    def get_workspace(
        self, actor: Actor, organization_id: UUID, workspace_id: UUID
    ) -> WorkspaceRecord:
        self._require_actor_binding(actor)
        organization_id = self._uuid(organization_id)
        workspace_id = self._uuid(workspace_id)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=False)
            return self._workspace_access_in(
                transaction, actor, organization_id, workspace_id
            ).workspace

    def list_workspace_members(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        *,
        after: UUID | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> Page[WorkspaceMembershipRecord]:
        self._require_actor_binding(actor)
        organization_id = self._uuid(organization_id)
        workspace_id = self._uuid(workspace_id)
        after, limit = self._page_input(after, limit)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=False)
            access = self._workspace_access_in(transaction, actor, organization_id, workspace_id)
            self._require_permission(
                access.actor_organization_role,
                access.actor_workspace_role,
                TenancyPermission.READ_WORKSPACE,
            )
            rows = transaction.list_workspace_members(
                organization_id, workspace_id, after, limit + 1
            )
        return self._page(rows, limit, lambda item: item.user_id)

    def put_workspace_member(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        user_id: UUID,
        role: WorkspaceRole,
    ) -> WorkspaceMembershipRecord:
        self._require_actor_binding(actor)
        organization_id = self._uuid(organization_id)
        workspace_id = self._uuid(workspace_id)
        user_id = self._uuid(user_id)
        role = self._workspace_role(role)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=True)
            organization = self._organization_access_in(
                transaction, actor, organization_id, lock=True
            )
            target = transaction.organization_membership(organization_id, user_id, lock=True)
            access = self._workspace_access_in(
                transaction, actor, organization_id, workspace_id, lock=True
            )
            self._require_permission(
                access.actor_organization_role,
                access.actor_workspace_role,
                TenancyPermission.MANAGE_WORKSPACE_MEMBERS,
            )
            if target is None:
                raise ResourceNotFoundError("resource not found")
            if target.role in {OrganizationRole.OWNER, OrganizationRole.ADMIN}:
                raise ResourceConflictError("resource conflict")
            if organization.actor_role is not access.actor_organization_role:
                raise ResourceConflictError("resource conflict")
            membership = WorkspaceMembershipRecord(
                organization_id, workspace_id, user_id, role, now
            )
            return transaction.put_workspace_member(membership)

    def remove_workspace_member(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        user_id: UUID,
    ) -> None:
        self._require_actor_binding(actor)
        organization_id = self._uuid(organization_id)
        workspace_id = self._uuid(workspace_id)
        user_id = self._uuid(user_id)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as transaction:
            self._require_principal(transaction, actor, now, lock=True)
            access = self._workspace_access_in(
                transaction, actor, organization_id, workspace_id, lock=True
            )
            self._require_permission(
                access.actor_organization_role,
                access.actor_workspace_role,
                TenancyPermission.MANAGE_WORKSPACE_MEMBERS,
            )
            transaction.remove_workspace_member(organization_id, workspace_id, user_id)

    @staticmethod
    def _organization_access_in(
        transaction: TenancyTransaction,
        actor: Actor,
        organization_id: UUID,
        *,
        lock: bool = False,
    ) -> OrganizationAccess:
        access = transaction.organization_access(organization_id, actor.user_id, lock=lock)
        if access is None:
            raise ResourceNotFoundError("resource not found")
        if access.organization.status is not OrganizationStatus.ACTIVE:
            raise ResourceConflictError("resource conflict")
        return access

    @staticmethod
    def _workspace_access_in(
        transaction: TenancyTransaction,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        *,
        lock: bool = False,
    ) -> WorkspaceAccess:
        access = transaction.workspace_access(
            organization_id, workspace_id, actor.user_id, lock=lock
        )
        if access is None or not is_allowed(
            access.actor_organization_role,
            access.actor_workspace_role,
            TenancyPermission.READ_WORKSPACE,
        ):
            raise ResourceNotFoundError("resource not found")
        if access.organization_status is not OrganizationStatus.ACTIVE:
            raise ResourceConflictError("resource conflict")
        if access.workspace.status is not WorkspaceStatus.ACTIVE:
            raise ResourceConflictError("resource conflict")
        return access

    @staticmethod
    def _require_actor_binding(actor: Actor) -> None:
        if (
            type(actor) is not Actor
            or type(actor.user_id) is not UUID
            or type(actor.session_id) is not UUID
        ):
            raise AuthenticationRequiredError("authentication required")

    @staticmethod
    def _require_principal(
        transaction: TenancyTransaction,
        actor: Actor,
        now: datetime,
        *,
        lock: bool,
    ) -> None:
        if not transaction.principal_is_active(actor.user_id, actor.session_id, now, lock=lock):
            raise AuthenticationRequiredError("authentication required")

    @staticmethod
    def _require_permission(
        organization_role: OrganizationRole | None,
        workspace_role: WorkspaceRole | None,
        permission: TenancyPermission,
    ) -> None:
        if not is_allowed(organization_role, workspace_role, permission):
            raise AuthorizationDeniedError("authorization denied")

    @staticmethod
    def _uuid(value: UUID) -> UUID:
        if type(value) is not UUID:
            raise TenancyValidationError("tenancy request is invalid")
        return value

    @staticmethod
    def _organization_role(value: OrganizationRole) -> OrganizationRole:
        if type(value) is not OrganizationRole:
            raise TenancyValidationError("tenancy request is invalid")
        return value

    @staticmethod
    def _workspace_role(value: WorkspaceRole) -> WorkspaceRole:
        if type(value) is not WorkspaceRole:
            raise TenancyValidationError("tenancy request is invalid")
        return value

    def _now(self) -> datetime:
        value = self._clock()
        if type(value) is not datetime or value.tzinfo is None or value.utcoffset() is None:
            raise TenancyError("tenancy clock is invalid")
        return value

    def _new_id(self) -> UUID:
        value = self._id_factory()
        if type(value) is not UUID:
            raise TenancyError("tenancy identifier factory is invalid")
        return value

    @staticmethod
    def _page_input(after: UUID | None, limit: int) -> tuple[UUID | None, int]:
        if after is not None and type(after) is not UUID:
            raise TenancyValidationError("tenancy request is invalid")
        if type(limit) is not int or not 1 <= limit <= MAX_PAGE_SIZE:
            raise TenancyValidationError("tenancy request is invalid")
        return after, limit

    @staticmethod
    def _page(rows: tuple[T, ...], limit: int, key) -> Page[T]:
        items = rows[:limit]
        next_cursor = key(items[-1]) if len(rows) > limit and items else None
        return Page(items=items, next_cursor=next_cursor)


__all__ = [
    "Actor",
    "AuthorizationDeniedError",
    "DEFAULT_PAGE_SIZE",
    "MAX_PAGE_SIZE",
    "OrganizationAccess",
    "OrganizationMembershipRecord",
    "OrganizationRecord",
    "OrganizationRole",
    "OrganizationStatus",
    "Page",
    "ResourceConflictError",
    "ResourceNotFoundError",
    "TenancyError",
    "TenancyPermission",
    "TenancyService",
    "TenancyTransaction",
    "TenancyTransactionFactory",
    "TenancyValidationError",
    "WorkspaceAccess",
    "WorkspaceMembershipRecord",
    "WorkspaceRecord",
    "WorkspaceRole",
    "WorkspaceStatus",
    "is_allowed",
    "normalize_tenancy_display_name",
    "normalize_workspace_name",
]
