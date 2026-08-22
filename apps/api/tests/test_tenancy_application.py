from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest

from app.application.authentication import AuthenticationRequiredError
from app.application.tenancy import (
    Actor,
    AuthorizationDeniedError,
    OrganizationAccess,
    OrganizationMembershipRecord,
    OrganizationRecord,
    OrganizationRole,
    OrganizationStatus,
    ResourceConflictError,
    ResourceNotFoundError,
    TenancyPermission,
    TenancyService,
    TenancyValidationError,
    WorkspaceAccess,
    WorkspaceMembershipRecord,
    WorkspaceRecord,
    WorkspaceRole,
    WorkspaceStatus,
    is_allowed,
    normalize_tenancy_display_name,
    normalize_workspace_name,
)

NOW = datetime(2026, 8, 21, 10, 0, tzinfo=UTC)
OWNER = UUID("11111111-1111-4111-8111-111111111111")
ADMIN = UUID("22222222-2222-4222-8222-222222222222")
MEMBER = UUID("33333333-3333-4333-8333-333333333333")
OUTSIDER = UUID("44444444-4444-4444-8444-444444444444")
ORG = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
WORKSPACE = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
SESSION = UUID("55555555-5555-4555-8555-555555555555")


def _actor(user_id: UUID = OWNER, session_id: UUID = SESSION) -> Actor:
    return Actor(user_id, session_id)


def _organization(
    organization_id: UUID = ORG,
    status: OrganizationStatus = OrganizationStatus.ACTIVE,
) -> OrganizationRecord:
    return OrganizationRecord(organization_id, "Example", status, NOW, NOW)


def _workspace(
    workspace_id: UUID = WORKSPACE,
    organization_id: UUID = ORG,
    status: WorkspaceStatus = WorkspaceStatus.ACTIVE,
) -> WorkspaceRecord:
    return WorkspaceRecord(
        workspace_id,
        organization_id,
        "Workspace",
        "workspace",
        status,
        NOW,
        NOW,
    )


class FakeTransaction:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.organizations: dict[UUID, OrganizationRecord] = {}
        self.organization_members: dict[tuple[UUID, UUID], OrganizationMembershipRecord] = {}
        self.workspaces: dict[tuple[UUID, UUID], WorkspaceRecord] = {}
        self.workspace_members: dict[tuple[UUID, UUID, UUID], WorkspaceMembershipRecord] = {}
        self.active_users = {OWNER, ADMIN, MEMBER, OUTSIDER}
        self.commit_error: BaseException | None = None
        self.principal_active = True
        self.principal_locks: list[bool] = []

    def principal_is_active(self, user_id, session_id, now, *, lock):
        assert type(user_id) is UUID
        assert type(session_id) is UUID
        assert now == NOW
        self.principal_locks.append(lock)
        return self.principal_active

    def commit(self) -> None:
        self.calls.append("commit")
        if self.commit_error is not None:
            raise self.commit_error

    def rollback(self) -> None:
        self.calls.append("rollback")

    def close(self) -> None:
        self.calls.append("close")

    def create_organization_with_owner(self, organization, owner) -> None:
        self.calls.append("create-organization-with-owner")
        self.organizations[organization.organization_id] = organization
        self.organization_members[(owner.organization_id, owner.user_id)] = owner

    def list_organizations(self, actor_user_id, after, limit):
        values = sorted(
            (
                organization
                for organization in self.organizations.values()
                if (organization.organization_id, actor_user_id) in self.organization_members
                and (after is None or organization.organization_id > after)
            ),
            key=lambda value: value.organization_id,
        )
        return tuple(values[:limit])

    def organization_access(self, organization_id, actor_user_id, *, lock=False):
        self.calls.append("organization-access-lock" if lock else "organization-access")
        organization = self.organizations.get(organization_id)
        membership = self.organization_members.get((organization_id, actor_user_id))
        if organization is None or membership is None:
            return None
        return OrganizationAccess(organization, membership.role)

    def list_organization_members(self, organization_id, after, limit):
        rows = sorted(
            (
                row
                for (org_id, _), row in self.organization_members.items()
                if org_id == organization_id and (after is None or row.user_id > after)
            ),
            key=lambda row: row.user_id,
        )
        return tuple(rows[:limit])

    def organization_membership(self, organization_id, user_id, *, lock=False):
        return self.organization_members.get((organization_id, user_id))

    def active_user_exists(self, user_id):
        return user_id in self.active_users

    def add_organization_member(self, membership) -> None:
        key = (membership.organization_id, membership.user_id)
        if key in self.organization_members:
            raise ResourceConflictError("resource conflict")
        self.organization_members[key] = membership

    def change_organization_role(self, organization_id, user_id, role):
        key = (organization_id, user_id)
        target = self.organization_members[key]
        owners = [
            row
            for (org_id, _), row in self.organization_members.items()
            if org_id == organization_id and row.role is OrganizationRole.OWNER
        ]
        if target.role is OrganizationRole.OWNER and role is not OrganizationRole.OWNER:
            if len(owners) == 1:
                raise ResourceConflictError("resource conflict")
        changed = OrganizationMembershipRecord(organization_id, user_id, role, target.created_at)
        self.organization_members[key] = changed
        if role in {OrganizationRole.OWNER, OrganizationRole.ADMIN}:
            self.workspace_members = {
                assignment_key: assignment
                for assignment_key, assignment in self.workspace_members.items()
                if not (assignment_key[0] == organization_id and assignment_key[2] == user_id)
            }
        return changed

    def remove_organization_member(self, organization_id, user_id) -> None:
        target = self.organization_members[(organization_id, user_id)]
        owners = [
            row
            for (org_id, _), row in self.organization_members.items()
            if org_id == organization_id and row.role is OrganizationRole.OWNER
        ]
        if target.role is OrganizationRole.OWNER and len(owners) == 1:
            raise ResourceConflictError("resource conflict")
        del self.organization_members[(organization_id, user_id)]
        self.workspace_members = {
            key: value
            for key, value in self.workspace_members.items()
            if not (key[0] == organization_id and key[2] == user_id)
        }

    def create_workspace(self, workspace) -> None:
        if any(
            row.organization_id == workspace.organization_id
            and row.normalized_name == workspace.normalized_name
            for row in self.workspaces.values()
        ):
            raise ResourceConflictError("resource conflict")
        self.workspaces[(workspace.organization_id, workspace.workspace_id)] = workspace

    def list_workspaces(self, organization_id, actor_user_id, actor_role, after, limit):
        rows = [
            row
            for (org_id, workspace_id), row in self.workspaces.items()
            if org_id == organization_id
            and (after is None or workspace_id > after)
            and (
                actor_role is not OrganizationRole.MEMBER
                or (organization_id, workspace_id, actor_user_id) in self.workspace_members
            )
        ]
        return tuple(sorted(rows, key=lambda row: row.workspace_id)[:limit])

    def workspace_access(self, organization_id, workspace_id, actor_user_id, *, lock=False):
        self.calls.append("workspace-access-lock" if lock else "workspace-access")
        organization_membership = self.organization_members.get((organization_id, actor_user_id))
        workspace = self.workspaces.get((organization_id, workspace_id))
        if organization_membership is None or workspace is None:
            return None
        assignment = self.workspace_members.get((organization_id, workspace_id, actor_user_id))
        return WorkspaceAccess(
            workspace,
            self.organizations[organization_id].status,
            organization_membership.role,
            None if assignment is None else assignment.role,
        )

    def list_workspace_members(self, organization_id, workspace_id, after, limit):
        rows = sorted(
            (
                row
                for (org_id, ws_id, _), row in self.workspace_members.items()
                if org_id == organization_id
                and ws_id == workspace_id
                and (after is None or row.user_id > after)
            ),
            key=lambda row: row.user_id,
        )
        return tuple(rows[:limit])

    def put_workspace_member(self, membership):
        key = (membership.organization_id, membership.workspace_id, membership.user_id)
        current = self.workspace_members.get(key)
        if current is not None:
            membership = WorkspaceMembershipRecord(
                membership.organization_id,
                membership.workspace_id,
                membership.user_id,
                membership.role,
                current.created_at,
            )
        self.workspace_members[key] = membership
        return membership

    def remove_workspace_member(self, organization_id, workspace_id, user_id) -> None:
        key = (organization_id, workspace_id, user_id)
        if key not in self.workspace_members:
            raise ResourceNotFoundError("resource not found")
        del self.workspace_members[key]


def _service(transaction: FakeTransaction, *identifiers: UUID) -> TenancyService:
    values = iter(identifiers or (ORG, WORKSPACE))
    return TenancyService(
        lambda: transaction,
        clock=lambda: NOW,
        id_factory=lambda: next(values),
    )


@pytest.mark.parametrize(
    ("organization_role", "workspace_role", "permission", "allowed"),
    [
        (OrganizationRole.OWNER, None, TenancyPermission.MANAGE_ORGANIZATION_MEMBERS, True),
        (OrganizationRole.ADMIN, None, TenancyPermission.CREATE_WORKSPACE, True),
        (OrganizationRole.MEMBER, None, TenancyPermission.CREATE_WORKSPACE, False),
        (OrganizationRole.MEMBER, WorkspaceRole.MANAGER, TenancyPermission.READ_WORKSPACE, True),
        (
            OrganizationRole.MEMBER,
            WorkspaceRole.MANAGER,
            TenancyPermission.MANAGE_WORKSPACE_MEMBERS,
            True,
        ),
        (
            OrganizationRole.MEMBER,
            WorkspaceRole.CONTRIBUTOR,
            TenancyPermission.MANAGE_WORKSPACE_MEMBERS,
            False,
        ),
        (
            OrganizationRole.MEMBER,
            WorkspaceRole.VIEWER,
            TenancyPermission.MANAGE_WORKSPACE_MEMBERS,
            False,
        ),
        (None, WorkspaceRole.MANAGER, TenancyPermission.READ_WORKSPACE, False),
    ],
)
def test_authoritative_rbac_matrix(organization_role, workspace_role, permission, allowed) -> None:
    assert is_allowed(organization_role, workspace_role, permission) is allowed


def test_complete_rbac_cartesian_matrix_is_fail_closed() -> None:
    for organization_role in (None, *OrganizationRole):
        for workspace_role in (None, *WorkspaceRole):
            for permission in TenancyPermission:
                if organization_role is None:
                    expected = False
                elif permission in {
                    TenancyPermission.READ_ORGANIZATION,
                    TenancyPermission.READ_ORGANIZATION_MEMBERS,
                }:
                    expected = True
                elif permission in {
                    TenancyPermission.MANAGE_ORGANIZATION_MEMBERS,
                    TenancyPermission.CREATE_WORKSPACE,
                }:
                    expected = organization_role in {
                        OrganizationRole.OWNER,
                        OrganizationRole.ADMIN,
                    }
                elif permission is TenancyPermission.READ_WORKSPACE:
                    expected = organization_role in {
                        OrganizationRole.OWNER,
                        OrganizationRole.ADMIN,
                    } or workspace_role in set(WorkspaceRole)
                else:
                    expected = (
                        organization_role
                        in {
                            OrganizationRole.OWNER,
                            OrganizationRole.ADMIN,
                        }
                        or workspace_role is WorkspaceRole.MANAGER
                    )
                assert is_allowed(organization_role, workspace_role, permission) is expected


def test_name_normalization_is_deterministic_and_strict() -> None:
    assert normalize_tenancy_display_name("  Acme\u00a0 S.p.A.  ") == "Acme S.p.A."
    assert normalize_workspace_name("  Dati STRASSE  ") == (
        "Dati STRASSE",
        "dati strasse",
    )
    for value in (None, "", " \t ", "bad\x00name", "x" * 201):
        with pytest.raises(TenancyValidationError):
            normalize_tenancy_display_name(value)


def test_name_normalization_complete_explicit_unicode_matrix() -> None:
    class HostileString(str):
        def split(self, *args, **kwargs):  # pragma: no cover - must never execute
            raise AssertionError("hostile override executed")

    assert normalize_tenancy_display_name("x") == "x"
    assert normalize_tenancy_display_name("x" * 200) == "x" * 200
    assert normalize_tenancy_display_name("\U0001f600" * 200) == "\U0001f600" * 200
    assert normalize_tenancy_display_name("Cafe\u0301") == "Caf\u00e9"
    assert normalize_tenancy_display_name("\uff21\uff26\uff2f\uff33") == "AFOS"
    assert normalize_tenancy_display_name("A\u2003\u00a0B") == "A B"
    assert normalize_workspace_name("Stra\u00dfe") == ("Stra\u00dfe", "strasse")
    assert normalize_workspace_name("Cafe\u0301") == ("Caf\u00e9", "caf\u00e9")
    for value in (
        "x" * 201,
        "\U0001f600" * 201,
        "\t",
        "\n",
        "\x00",
        "bad\x1fname",
        HostileString("valid"),
        1,
        True,
        object(),
    ):
        with pytest.raises(TenancyValidationError):
            normalize_tenancy_display_name(value)


def test_workspace_normalization_equivalence_and_tenant_scoped_uniqueness() -> None:
    transaction = FakeTransaction()
    transaction.organizations[ORG] = _organization()
    transaction.organizations[UUID(int=98)] = _organization(UUID(int=98))
    transaction.organization_members[(ORG, OWNER)] = OrganizationMembershipRecord(
        ORG, OWNER, OrganizationRole.OWNER, NOW
    )
    transaction.organization_members[(UUID(int=98), OWNER)] = OrganizationMembershipRecord(
        UUID(int=98), OWNER, OrganizationRole.OWNER, NOW
    )
    first = _service(transaction, UUID(int=10)).create_workspace(_actor(), ORG, "\uff21FOS")
    assert first.display_name == "AFOS" and first.normalized_name == "afos"
    with pytest.raises(ResourceConflictError):
        _service(transaction, UUID(int=11)).create_workspace(_actor(), ORG, "afos")
    other = _service(transaction, UUID(int=12)).create_workspace(_actor(), UUID(int=98), "AFOS")
    assert other.normalized_name == "afos"


def test_create_organization_and_owner_are_atomic_and_actor_scoped() -> None:
    transaction = FakeTransaction()
    organization = _service(transaction, ORG).create_organization(_actor(), "  Example  ")
    assert transaction.organizations[ORG] == organization
    assert transaction.organization_members[(ORG, OWNER)].role is OrganizationRole.OWNER
    assert transaction.calls == ["create-organization-with-owner", "commit", "close"]
    assert _service(transaction).list_organizations(_actor()).items == (organization,)
    assert _service(transaction).list_organizations(_actor(OUTSIDER)).items == ()


def test_cross_tenant_and_missing_organization_are_indistinguishable() -> None:
    transaction = FakeTransaction()
    transaction.organizations[ORG] = _organization()
    transaction.organization_members[(ORG, OWNER)] = OrganizationMembershipRecord(
        ORG, OWNER, OrganizationRole.OWNER, NOW
    )
    service = _service(transaction)
    for actor, organization_id in ((_actor(OUTSIDER), ORG), (_actor(), UUID(int=99))):
        with pytest.raises(ResourceNotFoundError, match="^resource not found$"):
            service.get_organization(actor, organization_id)


def test_organization_role_transitions_and_last_owner_invariant() -> None:
    transaction = FakeTransaction()
    transaction.organizations[ORG] = _organization()
    transaction.organization_members[(ORG, OWNER)] = OrganizationMembershipRecord(
        ORG, OWNER, OrganizationRole.OWNER, NOW
    )
    service = _service(transaction)
    member = service.add_organization_member(_actor(), ORG, MEMBER, OrganizationRole.MEMBER)
    assert member.role is OrganizationRole.MEMBER
    admin = service.add_organization_member(_actor(), ORG, ADMIN, OrganizationRole.ADMIN)
    assert admin.role is OrganizationRole.ADMIN
    with pytest.raises(ResourceConflictError):
        service.add_organization_member(_actor(), ORG, MEMBER, OrganizationRole.MEMBER)
    with pytest.raises(AuthorizationDeniedError):
        service.change_organization_role(_actor(ADMIN), ORG, MEMBER, OrganizationRole.ADMIN)
    with pytest.raises(AuthorizationDeniedError):
        service.remove_organization_member(_actor(ADMIN), ORG, ADMIN)
    with pytest.raises(ResourceConflictError):
        service.change_organization_role(_actor(), ORG, OWNER, OrganizationRole.ADMIN)
    promoted = service.change_organization_role(_actor(), ORG, MEMBER, OrganizationRole.OWNER)
    assert promoted.role is OrganizationRole.OWNER
    service.remove_organization_member(_actor(), ORG, OWNER)
    assert (ORG, OWNER) not in transaction.organization_members


def test_workspace_visibility_and_membership_policy() -> None:
    transaction = FakeTransaction()
    transaction.organizations[ORG] = _organization()
    for user_id, role in (
        (OWNER, OrganizationRole.OWNER),
        (ADMIN, OrganizationRole.ADMIN),
        (MEMBER, OrganizationRole.MEMBER),
    ):
        transaction.organization_members[(ORG, user_id)] = OrganizationMembershipRecord(
            ORG, user_id, role, NOW
        )
    service = _service(transaction, WORKSPACE)
    workspace = service.create_workspace(_actor(), ORG, "  Workspace  ")
    with pytest.raises(AuthorizationDeniedError):
        _service(transaction).create_workspace(_actor(MEMBER), ORG, "Other")
    assert _service(transaction).list_workspaces(_actor(), ORG).items == (workspace,)
    assert _service(transaction).list_workspaces(_actor(MEMBER), ORG).items == ()
    assignment = _service(transaction).put_workspace_member(
        _actor(), ORG, WORKSPACE, MEMBER, WorkspaceRole.MANAGER
    )
    assert assignment.role is WorkspaceRole.MANAGER
    assert _service(transaction).list_workspaces(_actor(MEMBER), ORG).items == (workspace,)
    updated = _service(transaction).put_workspace_member(
        _actor(MEMBER), ORG, WORKSPACE, MEMBER, WorkspaceRole.VIEWER
    )
    assert updated.role is WorkspaceRole.VIEWER
    with pytest.raises(AuthorizationDeniedError):
        _service(transaction).put_workspace_member(
            _actor(MEMBER), ORG, WORKSPACE, MEMBER, WorkspaceRole.MANAGER
        )
    with pytest.raises(ResourceNotFoundError):
        _service(transaction).put_workspace_member(
            _actor(), ORG, WORKSPACE, OUTSIDER, WorkspaceRole.VIEWER
        )


@pytest.mark.parametrize(
    ("organization_status", "workspace_status"),
    [
        (OrganizationStatus.DISABLED, WorkspaceStatus.ACTIVE),
        (OrganizationStatus.DISABLED, WorkspaceStatus.DISABLED),
        (OrganizationStatus.ACTIVE, WorkspaceStatus.DISABLED),
    ],
)
def test_parent_and_workspace_status_fail_closed_for_every_direct_workspace_operation(
    organization_status: OrganizationStatus,
    workspace_status: WorkspaceStatus,
) -> None:
    transaction = FakeTransaction()
    transaction.organizations[ORG] = _organization(status=organization_status)
    transaction.organization_members[(ORG, OWNER)] = OrganizationMembershipRecord(
        ORG, OWNER, OrganizationRole.OWNER, NOW
    )
    transaction.organization_members[(ORG, MEMBER)] = OrganizationMembershipRecord(
        ORG, MEMBER, OrganizationRole.MEMBER, NOW
    )
    transaction.workspaces[(ORG, WORKSPACE)] = _workspace(status=workspace_status)
    transaction.workspace_members[(ORG, WORKSPACE, MEMBER)] = WorkspaceMembershipRecord(
        ORG, WORKSPACE, MEMBER, WorkspaceRole.VIEWER, NOW
    )
    service = _service(transaction)
    before = dict(transaction.workspace_members)
    operations = (
        lambda: service.get_workspace(_actor(), ORG, WORKSPACE),
        lambda: service.list_workspace_members(_actor(), ORG, WORKSPACE),
        lambda: service.put_workspace_member(
            _actor(), ORG, WORKSPACE, MEMBER, WorkspaceRole.MANAGER
        ),
        lambda: service.remove_workspace_member(_actor(), ORG, WORKSPACE, MEMBER),
    )
    for operation in operations:
        with pytest.raises(ResourceConflictError):
            operation()
        assert transaction.workspace_members == before


def test_disabled_parent_blocks_create_and_list_but_lists_expose_disabled_records() -> None:
    transaction = FakeTransaction()
    transaction.organizations[ORG] = _organization(status=OrganizationStatus.DISABLED)
    transaction.organization_members[(ORG, OWNER)] = OrganizationMembershipRecord(
        ORG, OWNER, OrganizationRole.OWNER, NOW
    )
    transaction.workspaces[(ORG, WORKSPACE)] = _workspace(status=WorkspaceStatus.DISABLED)
    service = _service(transaction, UUID(int=88))
    assert service.list_organizations(_actor()).items[0].status is OrganizationStatus.DISABLED
    with pytest.raises(ResourceConflictError):
        service.create_workspace(_actor(), ORG, "Blocked")
    with pytest.raises(ResourceConflictError):
        service.list_workspaces(_actor(), ORG)
    transaction.organizations[ORG] = _organization()
    assert service.list_workspaces(_actor(), ORG).items[0].status is WorkspaceStatus.DISABLED


def test_non_member_cannot_observe_disabled_parent_or_workspace_status() -> None:
    transaction = FakeTransaction()
    transaction.organizations[ORG] = _organization(status=OrganizationStatus.DISABLED)
    transaction.workspaces[(ORG, WORKSPACE)] = _workspace(status=WorkspaceStatus.DISABLED)
    service = _service(transaction)
    for operation in (
        lambda: service.create_workspace(_actor(OUTSIDER), ORG, "Hidden"),
        lambda: service.list_workspaces(_actor(OUTSIDER), ORG),
        lambda: service.get_workspace(_actor(OUTSIDER), ORG, WORKSPACE),
        lambda: service.list_workspace_members(_actor(OUTSIDER), ORG, WORKSPACE),
        lambda: service.put_workspace_member(
            _actor(OUTSIDER), ORG, WORKSPACE, MEMBER, WorkspaceRole.VIEWER
        ),
        lambda: service.remove_workspace_member(_actor(OUTSIDER), ORG, WORKSPACE, MEMBER),
    ):
        with pytest.raises(ResourceNotFoundError, match="^resource not found$"):
            operation()


@pytest.mark.parametrize("existing", [False, True])
def test_organization_missing_and_hidden_share_policy_and_never_mutate(existing: bool) -> None:
    transaction = FakeTransaction()
    if existing:
        transaction.organizations[ORG] = _organization(status=OrganizationStatus.DISABLED)
        transaction.organization_members[(ORG, OWNER)] = OrganizationMembershipRecord(
            ORG, OWNER, OrganizationRole.OWNER, NOW
        )
    service = _service(transaction)
    operations = (
        lambda: service.get_organization(_actor(OUTSIDER), ORG),
        lambda: service.list_organization_members(_actor(OUTSIDER), ORG),
        lambda: service.add_organization_member(
            _actor(OUTSIDER), ORG, MEMBER, OrganizationRole.MEMBER
        ),
        lambda: service.change_organization_role(
            _actor(OUTSIDER), ORG, OWNER, OrganizationRole.MEMBER
        ),
        lambda: service.remove_organization_member(_actor(OUTSIDER), ORG, OWNER),
    )
    original_members = dict(transaction.organization_members)
    for operation in operations:
        with pytest.raises(ResourceNotFoundError, match="^resource not found$"):
            operation()
    assert transaction.organization_members == original_members


def test_elevated_roles_never_keep_or_receive_explicit_workspace_assignments() -> None:
    transaction = FakeTransaction()
    transaction.organizations[ORG] = _organization()
    for user_id, role in (
        (OWNER, OrganizationRole.OWNER),
        (ADMIN, OrganizationRole.ADMIN),
        (MEMBER, OrganizationRole.MEMBER),
    ):
        transaction.organization_members[(ORG, user_id)] = OrganizationMembershipRecord(
            ORG, user_id, role, NOW
        )
    transaction.workspaces[(ORG, WORKSPACE)] = _workspace()
    transaction.workspace_members[(ORG, WORKSPACE, MEMBER)] = WorkspaceMembershipRecord(
        ORG, WORKSPACE, MEMBER, WorkspaceRole.MANAGER, NOW
    )
    service = _service(transaction)
    for elevated in (ADMIN, OWNER):
        with pytest.raises(ResourceConflictError):
            service.put_workspace_member(_actor(), ORG, WORKSPACE, elevated, WorkspaceRole.VIEWER)
    service.change_organization_role(_actor(), ORG, MEMBER, OrganizationRole.ADMIN)
    assert (ORG, WORKSPACE, MEMBER) not in transaction.workspace_members
    service.change_organization_role(_actor(), ORG, MEMBER, OrganizationRole.MEMBER)
    with pytest.raises(ResourceNotFoundError):
        service.get_workspace(_actor(MEMBER), ORG, WORKSPACE)


def test_keyset_pagination_scans_three_pages_without_duplicates_or_omissions() -> None:
    transaction = FakeTransaction()
    expected = tuple(_organization(UUID(int=value)) for value in range(1, 8))
    for organization in expected:
        transaction.organizations[organization.organization_id] = organization
        transaction.organization_members[(organization.organization_id, OWNER)] = (
            OrganizationMembershipRecord(
                organization.organization_id, OWNER, OrganizationRole.OWNER, NOW
            )
        )
    service = _service(transaction)
    cursor = None
    collected: list[OrganizationRecord] = []
    while True:
        page = service.list_organizations(_actor(), after=cursor, limit=3)
        collected.extend(page.items)
        cursor = page.next_cursor
        if cursor is None:
            break
    assert tuple(collected) == expected
    assert len({item.organization_id for item in collected}) == len(expected)
    assert service.list_organizations(_actor(), after=UUID(int=99), limit=1).items == ()


@pytest.mark.parametrize(
    ("item_count", "limit", "expected_sizes"),
    [
        (0, 1, (0,)),
        (2, 3, (2,)),
        (3, 3, (3,)),
        (4, 3, (3, 1)),
        (3, 1, (1, 1, 1)),
        (100, 100, (100,)),
    ],
)
def test_keyset_pagination_boundaries_have_canonical_final_cursor(
    item_count: int,
    limit: int,
    expected_sizes: tuple[int, ...],
) -> None:
    transaction = FakeTransaction()
    expected = tuple(_organization(UUID(int=value)) for value in range(1, item_count + 1))
    for organization in expected:
        transaction.organizations[organization.organization_id] = organization
        transaction.organization_members[(organization.organization_id, OWNER)] = (
            OrganizationMembershipRecord(
                organization.organization_id, OWNER, OrganizationRole.OWNER, NOW
            )
        )
    service = _service(transaction)
    cursor = None
    pages: list[tuple[OrganizationRecord, ...]] = []
    while True:
        page = service.list_organizations(_actor(), after=cursor, limit=limit)
        pages.append(page.items)
        if page.next_cursor is None:
            break
        assert page.next_cursor == page.items[-1].organization_id
        cursor = page.next_cursor
    assert tuple(len(page) for page in pages) == expected_sizes
    assert tuple(item for page in pages for item in page) == expected


def test_workspace_pagination_distinguishes_implicit_and_assigned_access_without_duplicates() -> (
    None
):
    transaction = FakeTransaction()
    transaction.organizations[ORG] = _organization()
    transaction.organization_members[(ORG, OWNER)] = OrganizationMembershipRecord(
        ORG, OWNER, OrganizationRole.OWNER, NOW
    )
    transaction.organization_members[(ORG, MEMBER)] = OrganizationMembershipRecord(
        ORG, MEMBER, OrganizationRole.MEMBER, NOW
    )
    expected = tuple(_workspace(UUID(int=value)) for value in range(1, 5))
    for workspace in expected:
        transaction.workspaces[(ORG, workspace.workspace_id)] = workspace
    for workspace in expected[::2]:
        transaction.workspace_members[(ORG, workspace.workspace_id, MEMBER)] = (
            WorkspaceMembershipRecord(
                ORG, workspace.workspace_id, MEMBER, WorkspaceRole.VIEWER, NOW
            )
        )
    service = _service(transaction)
    assert service.list_workspaces(_actor(), ORG, limit=100).items == expected
    assert service.list_workspaces(_actor(MEMBER), ORG, limit=100).items == expected[::2]


def test_disabled_actor_and_invalid_page_fail_closed_without_transaction() -> None:
    transaction = FakeTransaction()
    service = _service(transaction)
    transaction.principal_active = False
    with pytest.raises(AuthenticationRequiredError):
        service.list_organizations(_actor())
    assert transaction.calls == ["rollback", "close"]
    transaction.calls.clear()
    transaction.principal_active = True
    with pytest.raises(AuthenticationRequiredError):
        service.list_organizations(Actor(OWNER, "invalid"))  # type: ignore[arg-type]
    with pytest.raises(TenancyValidationError):
        service.list_organizations(_actor(), limit=101)
    assert transaction.calls == []


def test_no_record_is_returned_before_commit_and_primary_error_is_preserved() -> None:
    transaction = FakeTransaction()
    marker = RuntimeError("commit marker")
    transaction.commit_error = marker
    with pytest.raises(RuntimeError) as captured:
        _service(transaction, ORG).create_organization(_actor(), "Example")
    assert captured.value is marker
    assert transaction.calls == [
        "create-organization-with-owner",
        "commit",
        "rollback",
        "close",
    ]
