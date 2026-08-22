"""SQLAlchemy adapter for the governed tenancy transaction port."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.application.tenancy import (
    OrganizationAccess,
    OrganizationMembershipRecord,
    OrganizationRecord,
    OrganizationRole,
    ResourceConflictError,
    ResourceNotFoundError,
    WorkspaceAccess,
    WorkspaceMembershipRecord,
    WorkspaceRecord,
)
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

_OPERATION_FAILED = "tenancy persistence operation failed"
_COMMIT_FAILED = "tenancy persistence commit failed"
_ROLLBACK_FAILED = "tenancy persistence rollback failed"
_CLOSE_FAILED = "tenancy persistence close failed"
_CONFLICT_CONSTRAINTS = frozenset(
    {
        "pk_organization_memberships",
        "pk_workspace_memberships",
        "uq_workspaces_organization_normalized_name",
    }
)


def _constraint_name(error: IntegrityError) -> str | None:
    try:
        name = error.orig.diag.constraint_name
    except Exception:
        return None
    return name if type(name) is str else None


def _organization(row: Organization) -> OrganizationRecord:
    return OrganizationRecord(
        organization_id=row.organization_id,
        display_name=row.display_name,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _organization_membership(row: OrganizationMembership) -> OrganizationMembershipRecord:
    return OrganizationMembershipRecord(
        organization_id=row.organization_id,
        user_id=row.user_id,
        role=row.role,
        created_at=row.created_at,
    )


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


def _workspace_membership(row: WorkspaceMembership) -> WorkspaceMembershipRecord:
    return WorkspaceMembershipRecord(
        organization_id=row.organization_id,
        workspace_id=row.workspace_id,
        user_id=row.user_id,
        role=row.role,
        created_at=row.created_at,
    )


class SQLAlchemyTenancyTransaction:
    """One non-reusable SQLAlchemy session implementing the tenancy port."""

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
            if _constraint_name(error) in _CONFLICT_CONSTRAINTS:
                raise ResourceConflictError("resource conflict") from None
            raise PersistenceOperationError(_OPERATION_FAILED) from None
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None

    def _add(self, row: object) -> None:
        try:
            self._session.add(row)
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None

    def _delete(self, row: object) -> None:
        try:
            self._session.delete(row)
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None

    def _scalars(self, statement: Select) -> tuple:
        try:
            return tuple(self._session.scalars(statement))
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None

    def _scalar(self, statement: Select):
        try:
            return self._session.scalar(statement)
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

    def create_organization_with_owner(
        self, organization: OrganizationRecord, owner: OrganizationMembershipRecord
    ) -> None:
        self._add(
            Organization(
                organization_id=organization.organization_id,
                display_name=organization.display_name,
                status=organization.status,
                created_at=organization.created_at,
                updated_at=organization.updated_at,
            )
        )
        self._add(
            OrganizationMembership(
                organization_id=owner.organization_id,
                user_id=owner.user_id,
                role=owner.role,
                created_at=owner.created_at,
            )
        )
        self._flush()

    def list_organizations(
        self, actor_user_id: UUID, after: UUID | None, limit: int
    ) -> tuple[OrganizationRecord, ...]:
        statement = (
            select(Organization)
            .join(
                OrganizationMembership,
                OrganizationMembership.organization_id == Organization.organization_id,
            )
            .where(OrganizationMembership.user_id == actor_user_id)
            .order_by(Organization.organization_id)
            .limit(limit)
        )
        if after is not None:
            statement = statement.where(Organization.organization_id > after)
        return tuple(_organization(row) for row in self._scalars(statement))

    def organization_access(
        self, organization_id: UUID, actor_user_id: UUID, *, lock: bool = False
    ) -> OrganizationAccess | None:
        if lock:
            organization = self._scalar(
                select(Organization)
                .where(Organization.organization_id == organization_id)
                .with_for_update(of=Organization)
            )
            membership = self._scalar(
                select(OrganizationMembership)
                .where(
                    OrganizationMembership.organization_id == organization_id,
                    OrganizationMembership.user_id == actor_user_id,
                )
                .with_for_update(of=OrganizationMembership)
            )
            if organization is None or membership is None:
                return None
            return OrganizationAccess(_organization(organization), membership.role)
        statement = (
            select(Organization, OrganizationMembership.role)
            .join(
                OrganizationMembership,
                OrganizationMembership.organization_id == Organization.organization_id,
            )
            .where(
                Organization.organization_id == organization_id,
                OrganizationMembership.user_id == actor_user_id,
            )
        )
        try:
            row = self._session.execute(statement).one_or_none()
        except SQLAlchemyError:
            raise PersistenceOperationError(_OPERATION_FAILED) from None
        return None if row is None else OrganizationAccess(_organization(row[0]), row[1])

    def list_organization_members(
        self, organization_id: UUID, after: UUID | None, limit: int
    ) -> tuple[OrganizationMembershipRecord, ...]:
        statement = (
            select(OrganizationMembership)
            .where(OrganizationMembership.organization_id == organization_id)
            .order_by(OrganizationMembership.user_id)
            .limit(limit)
        )
        if after is not None:
            statement = statement.where(OrganizationMembership.user_id > after)
        return tuple(_organization_membership(row) for row in self._scalars(statement))

    def organization_membership(
        self, organization_id: UUID, user_id: UUID, *, lock: bool = False
    ) -> OrganizationMembershipRecord | None:
        statement = select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
        )
        if lock:
            statement = statement.with_for_update(of=OrganizationMembership)
        row = self._scalar(statement)
        return None if row is None else _organization_membership(row)

    def active_user_exists(self, user_id: UUID) -> bool:
        return (
            self._scalar(
                select(User.user_id).where(
                    User.user_id == user_id,
                    User.status == UserStatus.ACTIVE,
                )
            )
            is not None
        )

    def add_organization_member(self, membership: OrganizationMembershipRecord) -> None:
        self._add(
            OrganizationMembership(
                organization_id=membership.organization_id,
                user_id=membership.user_id,
                role=membership.role,
                created_at=membership.created_at,
            )
        )
        self._flush()

    def _locked_organization_memberships(
        self, organization_id: UUID
    ) -> tuple[OrganizationMembership, ...]:
        return self._scalars(
            select(OrganizationMembership)
            .where(OrganizationMembership.organization_id == organization_id)
            .order_by(OrganizationMembership.user_id)
            .with_for_update(of=OrganizationMembership)
        )

    def change_organization_role(
        self, organization_id: UUID, user_id: UUID, role: OrganizationRole
    ) -> OrganizationMembershipRecord:
        memberships = self._locked_organization_memberships(organization_id)
        target = next((row for row in memberships if row.user_id == user_id), None)
        if target is None:
            raise ResourceNotFoundError("resource not found")
        if (
            target.role is OrganizationRole.OWNER
            and role is not OrganizationRole.OWNER
            and sum(row.role is OrganizationRole.OWNER for row in memberships) == 1
        ):
            raise ResourceConflictError("resource conflict")
        if role in {OrganizationRole.OWNER, OrganizationRole.ADMIN}:
            self._remove_workspace_assignments(organization_id, user_id)
        target.role = role
        self._flush()
        return _organization_membership(target)

    def _remove_workspace_assignments(self, organization_id: UUID, user_id: UUID) -> None:
        self._scalars(
            select(Workspace)
            .join(
                WorkspaceMembership,
                (WorkspaceMembership.organization_id == Workspace.organization_id)
                & (WorkspaceMembership.workspace_id == Workspace.workspace_id),
            )
            .where(
                Workspace.organization_id == organization_id,
                WorkspaceMembership.user_id == user_id,
            )
            .order_by(Workspace.workspace_id)
            .with_for_update(of=Workspace)
        )
        assignments = self._scalars(
            select(WorkspaceMembership)
            .where(
                WorkspaceMembership.organization_id == organization_id,
                WorkspaceMembership.user_id == user_id,
            )
            .order_by(WorkspaceMembership.workspace_id)
            .with_for_update(of=WorkspaceMembership)
        )
        for assignment in assignments:
            self._delete(assignment)

    def remove_organization_member(self, organization_id: UUID, user_id: UUID) -> None:
        memberships = self._locked_organization_memberships(organization_id)
        target = next((row for row in memberships if row.user_id == user_id), None)
        if target is None:
            raise ResourceNotFoundError("resource not found")
        if (
            target.role is OrganizationRole.OWNER
            and sum(row.role is OrganizationRole.OWNER for row in memberships) == 1
        ):
            raise ResourceConflictError("resource conflict")
        self._delete(target)
        self._flush()

    def create_workspace(self, workspace: WorkspaceRecord) -> None:
        self._add(
            Workspace(
                workspace_id=workspace.workspace_id,
                organization_id=workspace.organization_id,
                display_name=workspace.display_name,
                normalized_name=workspace.normalized_name,
                status=workspace.status,
                created_at=workspace.created_at,
                updated_at=workspace.updated_at,
            )
        )
        self._flush()

    def list_workspaces(
        self,
        organization_id: UUID,
        actor_user_id: UUID,
        actor_role: OrganizationRole,
        after: UUID | None,
        limit: int,
    ) -> tuple[WorkspaceRecord, ...]:
        statement = select(Workspace).where(Workspace.organization_id == organization_id)
        if actor_role is OrganizationRole.MEMBER:
            statement = statement.join(
                WorkspaceMembership,
                (WorkspaceMembership.organization_id == Workspace.organization_id)
                & (WorkspaceMembership.workspace_id == Workspace.workspace_id),
            ).where(WorkspaceMembership.user_id == actor_user_id)
        if after is not None:
            statement = statement.where(Workspace.workspace_id > after)
        statement = statement.order_by(Workspace.workspace_id).limit(limit)
        return tuple(_workspace(row) for row in self._scalars(statement))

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
            if organization is None or organization_membership is None or workspace is None:
                return None
            return WorkspaceAccess(
                workspace=_workspace(workspace),
                organization_status=organization.status,
                actor_organization_role=organization_membership.role,
                actor_workspace_role=(
                    None if workspace_membership is None else workspace_membership.role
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
                OrganizationMembership.organization_id == Workspace.organization_id,
            )
            .outerjoin(
                WorkspaceMembership,
                (WorkspaceMembership.organization_id == Workspace.organization_id)
                & (WorkspaceMembership.workspace_id == Workspace.workspace_id)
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

    def list_workspace_members(
        self, organization_id: UUID, workspace_id: UUID, after: UUID | None, limit: int
    ) -> tuple[WorkspaceMembershipRecord, ...]:
        statement = (
            select(WorkspaceMembership)
            .where(
                WorkspaceMembership.organization_id == organization_id,
                WorkspaceMembership.workspace_id == workspace_id,
            )
            .order_by(WorkspaceMembership.user_id)
            .limit(limit)
        )
        if after is not None:
            statement = statement.where(WorkspaceMembership.user_id > after)
        return tuple(_workspace_membership(row) for row in self._scalars(statement))

    def put_workspace_member(
        self, membership: WorkspaceMembershipRecord
    ) -> WorkspaceMembershipRecord:
        row = self._scalar(
            select(WorkspaceMembership)
            .where(
                WorkspaceMembership.organization_id == membership.organization_id,
                WorkspaceMembership.workspace_id == membership.workspace_id,
                WorkspaceMembership.user_id == membership.user_id,
            )
            .with_for_update(of=WorkspaceMembership)
        )
        if row is None:
            row = WorkspaceMembership(
                organization_id=membership.organization_id,
                workspace_id=membership.workspace_id,
                user_id=membership.user_id,
                role=membership.role,
                created_at=membership.created_at,
            )
            self._add(row)
        else:
            row.role = membership.role
        self._flush()
        return _workspace_membership(row)

    def remove_workspace_member(
        self, organization_id: UUID, workspace_id: UUID, user_id: UUID
    ) -> None:
        row = self._scalar(
            select(WorkspaceMembership)
            .where(
                WorkspaceMembership.organization_id == organization_id,
                WorkspaceMembership.workspace_id == workspace_id,
                WorkspaceMembership.user_id == user_id,
            )
            .with_for_update(of=WorkspaceMembership)
        )
        if row is None:
            raise ResourceNotFoundError("resource not found")
        self._delete(row)
        self._flush()


def create_tenancy_transaction_factory(
    session_factory: Callable[[], Session],
) -> Callable[[], SQLAlchemyTenancyTransaction]:
    """Acquire a fresh PR51-governed session for every tenancy transaction."""

    def factory() -> SQLAlchemyTenancyTransaction:
        return SQLAlchemyTenancyTransaction(acquire_session(session_factory))

    return factory


__all__ = ["SQLAlchemyTenancyTransaction", "create_tenancy_transaction_factory"]
