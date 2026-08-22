from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime
from uuid import UUID

import pytest

from app.application.authentication import AuthenticationRequiredError
from app.application.projects import (
    ProjectAuthorizationDeniedError,
    ProjectConflictError,
    ProjectError,
    ProjectNotFoundError,
    ProjectPage,
    ProjectPermission,
    ProjectRecord,
    ProjectService,
    ProjectStatus,
    ProjectValidationError,
    is_project_allowed,
    normalize_project_name,
)
from app.application.tenancy import (
    Actor,
    OrganizationRole,
    OrganizationStatus,
    WorkspaceAccess,
    WorkspaceRecord,
    WorkspaceRole,
    WorkspaceStatus,
)

USER = UUID("10000000-0000-0000-0000-000000000001")
SESSION = UUID("20000000-0000-0000-0000-000000000002")
ORG = UUID("30000000-0000-0000-0000-000000000003")
WORKSPACE = UUID("40000000-0000-0000-0000-000000000004")
PROJECT = UUID("50000000-0000-0000-0000-000000000005")
NOW = datetime(2026, 8, 21, 12, tzinfo=UTC)
ACTOR = Actor(USER, SESSION)


def _project(
    project_id: UUID = PROJECT, status: ProjectStatus = ProjectStatus.ACTIVE
) -> ProjectRecord:
    return ProjectRecord(
        project_id=project_id,
        organization_id=ORG,
        workspace_id=WORKSPACE,
        display_name="Project",
        normalized_name="project",
        status=status,
        created_by_user_id=USER,
        created_at=NOW,
        updated_at=NOW,
    )


class FakeTransaction:
    def __init__(
        self,
        *,
        organization_role: OrganizationRole = OrganizationRole.OWNER,
        workspace_role: WorkspaceRole | None = None,
        organization_status: OrganizationStatus = OrganizationStatus.ACTIVE,
        workspace_status: WorkspaceStatus = WorkspaceStatus.ACTIVE,
        principal_active: bool = True,
        visible: bool = True,
        project: ProjectRecord | None = None,
        rows: tuple[ProjectRecord, ...] = (),
        commit_error: BaseException | None = None,
        operation_error: BaseException | None = None,
    ) -> None:
        self.organization_role = organization_role
        self.workspace_role = workspace_role
        self.organization_status = organization_status
        self.workspace_status = workspace_status
        self.principal_active = principal_active
        self.visible = visible
        self.current_project = _project() if project is None else project
        self.rows = rows
        self.commit_error = commit_error
        self.operation_error = operation_error
        self.calls: list[tuple[object, ...]] = []
        self.mutations: list[str] = []

    def commit(self) -> None:
        self.calls.append(("commit",))
        if self.commit_error is not None:
            raise self.commit_error

    def rollback(self) -> None:
        self.calls.append(("rollback",))

    def close(self) -> None:
        self.calls.append(("close",))

    def principal_is_active(self, user_id, session_id, now, *, lock):
        self.calls.append(("principal", user_id, session_id, now, lock))
        return self.principal_active

    def workspace_access(
        self, organization_id, workspace_id, actor_user_id, *, lock
    ) -> WorkspaceAccess | None:
        self.calls.append(("workspace", organization_id, workspace_id, actor_user_id, lock))
        if not self.visible:
            return None
        workspace = WorkspaceRecord(
            workspace_id=workspace_id,
            organization_id=organization_id,
            display_name="Workspace",
            normalized_name="workspace",
            status=self.workspace_status,
            created_at=NOW,
            updated_at=NOW,
        )
        return WorkspaceAccess(
            workspace=workspace,
            organization_status=self.organization_status,
            actor_organization_role=self.organization_role,
            actor_workspace_role=self.workspace_role,
        )

    def create_project(self, project):
        if self.operation_error is not None:
            raise self.operation_error
        self.calls.append(("create", project))
        self.mutations.append("create")

    def list_projects(self, organization_id, workspace_id, after, limit):
        self.calls.append(("list", organization_id, workspace_id, after, limit))
        return self.rows

    def project(self, organization_id, workspace_id, project_id, *, lock):
        self.calls.append(("project", organization_id, workspace_id, project_id, lock))
        if (
            self.current_project is None
            or self.current_project.organization_id != organization_id
            or self.current_project.workspace_id != workspace_id
            or self.current_project.project_id != project_id
        ):
            return None
        return self.current_project

    def rename_project(
        self,
        organization_id,
        workspace_id,
        project_id,
        display_name,
        normalized_name,
        updated_at,
    ):
        if self.operation_error is not None:
            raise self.operation_error
        self.mutations.append("rename")
        self.current_project = replace(
            self.current_project,
            display_name=display_name,
            normalized_name=normalized_name,
            updated_at=updated_at,
        )
        return self.current_project

    def archive_project(self, organization_id, workspace_id, project_id, updated_at) -> None:
        if self.operation_error is not None:
            raise self.operation_error
        self.mutations.append("archive")
        self.current_project = replace(
            self.current_project, status=ProjectStatus.ARCHIVED, updated_at=updated_at
        )


class Factory:
    def __init__(self, transaction: FakeTransaction | None = None) -> None:
        self.transaction = FakeTransaction() if transaction is None else transaction
        self.calls = 0

    def __call__(self) -> FakeTransaction:
        self.calls += 1
        return self.transaction


class SequenceFactory:
    def __init__(self, transactions: tuple[FakeTransaction, ...]) -> None:
        self.transactions = transactions
        self.calls = 0

    def __call__(self) -> FakeTransaction:
        if self.calls >= len(self.transactions):
            raise AssertionError("unexpected transaction acquisition")
        transaction = self.transactions[self.calls]
        self.calls += 1
        return transaction


def _service(transaction: FakeTransaction, **kwargs) -> ProjectService:
    return ProjectService(
        Factory(transaction), clock=lambda: NOW, id_factory=lambda: PROJECT, **kwargs
    )


@pytest.mark.parametrize(
    ("organization_role", "workspace_role", "expected"),
    [
        (OrganizationRole.OWNER, None, (True, True, True, True)),
        (OrganizationRole.ADMIN, None, (True, True, True, True)),
        (OrganizationRole.MEMBER, WorkspaceRole.MANAGER, (True, True, True, True)),
        (OrganizationRole.MEMBER, WorkspaceRole.CONTRIBUTOR, (True, True, True, False)),
        (OrganizationRole.MEMBER, WorkspaceRole.VIEWER, (False, True, False, False)),
        (OrganizationRole.MEMBER, None, (False, False, False, False)),
        (None, None, (False, False, False, False)),
    ],
)
def test_authoritative_cartesian_rbac_matrix(organization_role, workspace_role, expected) -> None:
    permissions = tuple(ProjectPermission)
    assert (
        tuple(
            is_project_allowed(organization_role, workspace_role, permission)
            for permission in permissions
        )
        == expected
    )


def test_name_policy_is_workspace_compatible_and_governs_casefold_expansion() -> None:
    assert normalize_project_name("  Ｐroject\u2003 Name  ") == (
        "Project Name",
        "project name",
    )
    assert normalize_project_name("😀" * 200) == ("😀" * 200, "😀" * 200)
    for value in ("", "a\x00b", "a" * 201, "😀" * 201, "ß" * 101, 1, None):
        with pytest.raises(ProjectValidationError, match="project request is invalid"):
            normalize_project_name(value)

    class Hostile(str):
        pass

    with pytest.raises(ProjectValidationError):
        normalize_project_name(Hostile("Project"))


def test_project_dataclass_repr_is_sanitized_without_changing_dataclass_semantics() -> None:
    organization_id = UUID("a1000000-0000-4000-8000-000000000001")
    workspace_id = UUID("b2000000-0000-4000-8000-000000000002")
    project_id = UUID("c3000000-0000-4000-8000-000000000003")
    user_id = UUID("d4000000-0000-4000-8000-000000000004")
    cursor = UUID("e5000000-0000-4000-8000-000000000005")
    timestamp = datetime(2042, 7, 8, 9, 10, 11, tzinfo=UTC)
    record = ProjectRecord(
        project_id=project_id,
        organization_id=organization_id,
        workspace_id=workspace_id,
        display_name="Cliente Segreto - Acquisizione",
        normalized_name="cliente segreto - acquisizione",
        status=ProjectStatus.ACTIVE,
        created_by_user_id=user_id,
        created_at=timestamp,
        updated_at=timestamp,
    )
    equal_record = replace(record)
    page = ProjectPage(items=(record,), next_cursor=cursor)

    representations = (repr(record), repr(page))
    sensitive_values = (
        "Cliente Segreto - Acquisizione",
        "cliente segreto - acquisizione",
        str(organization_id),
        str(workspace_id),
        str(project_id),
        str(user_id),
        str(cursor),
        "2042",
        "display_name",
        "normalized_name",
        "organization_id",
        "workspace_id",
        "project_id",
        "created_by_user_id",
        "created_at",
        "updated_at",
        "next_cursor",
    )
    assert all(
        secret not in representation
        for representation in representations
        for secret in sensitive_values
    )
    assert record == equal_record
    assert hash(record) == hash(equal_record)
    assert ProjectPage(items=(record,), next_cursor=cursor) == page
    assert hash(ProjectPage(items=(record,), next_cursor=cursor)) == hash(page)
    assert not hasattr(record, "__dict__")
    assert not hasattr(page, "__dict__")
    with pytest.raises(FrozenInstanceError):
        record.display_name = "Changed"
    with pytest.raises(FrozenInstanceError):
        page.next_cursor = None


def test_project_errors_never_include_sensitive_record_canaries() -> None:
    canaries = ("Cliente Segreto - Acquisizione", "a1000000-0000-4000-8000-000000000001")
    errors = (
        ProjectValidationError("project request is invalid"),
        ProjectAuthorizationDeniedError("authorization denied"),
        ProjectNotFoundError("resource not found"),
        ProjectConflictError("resource conflict"),
        ProjectError("project clock is invalid"),
    )
    assert all(canary not in str(error) for error in errors for canary in canaries)


def test_create_uses_one_locked_transaction_and_returns_only_after_commit() -> None:
    transaction = FakeTransaction()
    factory = Factory(transaction)
    service = ProjectService(factory, clock=lambda: NOW, id_factory=lambda: PROJECT)
    result = service.create_project(ACTOR, ORG, WORKSPACE, "  New\u2003Project ")
    assert result.display_name == "New Project"
    assert result.normalized_name == "new project"
    assert result.created_by_user_id == USER
    assert factory.calls == 1
    assert transaction.calls[-2:] == [("commit",), ("close",)]
    assert transaction.mutations == ["create"]
    assert transaction.calls[0][-1] is True
    assert transaction.calls[1][-1] is True


def test_list_is_stable_limit_plus_one_and_includes_archived() -> None:
    ids = tuple(UUID(int=value) for value in range(10, 13))
    rows = (_project(ids[0]), _project(ids[1], ProjectStatus.ARCHIVED), _project(ids[2]))
    transaction = FakeTransaction(rows=rows)
    page = _service(transaction).list_projects(ACTOR, ORG, WORKSPACE, limit=2)
    assert tuple(item.project_id for item in page.items) == ids[:2]
    assert page.items[1].status is ProjectStatus.ARCHIVED
    assert page.next_cursor == ids[1]
    assert ("list", ORG, WORKSPACE, None, 3) in transaction.calls


@pytest.mark.parametrize(
    ("rows", "limit", "expected_ids", "expected_cursor"),
    [
        ((), 50, (), None),
        ((_project(UUID(int=10)),), 2, (UUID(int=10),), None),
        (
            (_project(UUID(int=10)), _project(UUID(int=11))),
            2,
            (UUID(int=10), UUID(int=11)),
            None,
        ),
        (
            (_project(UUID(int=10)), _project(UUID(int=11))),
            1,
            (UUID(int=10),),
            UUID(int=10),
        ),
        (
            tuple(_project(UUID(int=value)) for value in range(1, 101)),
            100,
            tuple(UUID(int=value) for value in range(1, 101)),
            None,
        ),
    ],
)
def test_pagination_empty_short_exact_and_boundary_limits(
    rows, limit, expected_ids, expected_cursor
) -> None:
    transaction = FakeTransaction(rows=rows)
    page = _service(transaction).list_projects(ACTOR, ORG, WORKSPACE, limit=limit)
    assert tuple(item.project_id for item in page.items) == expected_ids
    assert page.next_cursor == expected_cursor
    assert transaction.calls == [
        ("principal", USER, SESSION, NOW, False),
        ("workspace", ORG, WORKSPACE, USER, False),
        ("list", ORG, WORKSPACE, None, limit + 1),
        ("commit",),
        ("close",),
    ]


def test_three_consecutive_pages_have_stable_complete_order_without_duplicates() -> None:
    ids = tuple(UUID(int=value) for value in range(1, 6))
    transactions = (
        FakeTransaction(rows=tuple(_project(value) for value in ids[:3])),
        FakeTransaction(rows=tuple(_project(value) for value in ids[2:5])),
        FakeTransaction(rows=(_project(ids[4]),)),
    )
    factory = SequenceFactory(transactions)
    service = ProjectService(factory, clock=lambda: NOW)

    first = service.list_projects(ACTOR, ORG, WORKSPACE, limit=2)
    second = service.list_projects(ACTOR, ORG, WORKSPACE, after=first.next_cursor, limit=2)
    third = service.list_projects(ACTOR, ORG, WORKSPACE, after=second.next_cursor, limit=2)

    delivered = tuple(item.project_id for page in (first, second, third) for item in page.items)
    assert delivered == ids
    assert len(delivered) == len(set(delivered))
    assert (first.next_cursor, second.next_cursor, third.next_cursor) == (ids[1], ids[3], None)
    assert factory.calls == 3
    expected_afters = (None, ids[1], ids[3])
    for transaction, after in zip(transactions, expected_afters, strict=True):
        assert transaction.calls == [
            ("principal", USER, SESSION, NOW, False),
            ("workspace", ORG, WORKSPACE, USER, False),
            ("list", ORG, WORKSPACE, after, 3),
            ("commit",),
            ("close",),
        ]


def test_pagination_is_workspace_scoped_and_includes_archived_records() -> None:
    other_workspace = UUID(int=888)
    first_transaction = FakeTransaction(rows=(_project(UUID(int=11)),))
    other_rows = (
        replace(_project(UUID(int=12)), workspace_id=other_workspace),
        replace(_project(UUID(int=13), ProjectStatus.ARCHIVED), workspace_id=other_workspace),
    )
    other_transaction = FakeTransaction(rows=other_rows)

    first_page = _service(first_transaction).list_projects(ACTOR, ORG, WORKSPACE, limit=2)
    other_page = _service(other_transaction).list_projects(ACTOR, ORG, other_workspace, limit=2)

    assert tuple(item.project_id for item in first_page.items) == (UUID(int=11),)
    assert tuple(item.workspace_id for item in other_page.items) == (
        other_workspace,
        other_workspace,
    )
    assert tuple(item.status for item in other_page.items) == (
        ProjectStatus.ACTIVE,
        ProjectStatus.ARCHIVED,
    )
    assert ("list", ORG, WORKSPACE, None, 3) in first_transaction.calls
    assert ("list", ORG, other_workspace, None, 3) in other_transaction.calls


def test_read_update_and_archive_are_always_scoped_to_both_parents() -> None:
    read_transaction = FakeTransaction()
    assert _service(read_transaction).get_project(ACTOR, ORG, WORKSPACE, PROJECT) == _project()
    assert ("project", ORG, WORKSPACE, PROJECT, False) in read_transaction.calls

    update_transaction = FakeTransaction()
    updated = _service(update_transaction).update_project(ACTOR, ORG, WORKSPACE, PROJECT, "Renamed")
    assert (updated.display_name, updated.normalized_name) == ("Renamed", "renamed")
    assert update_transaction.mutations == ["rename"]
    assert ("project", ORG, WORKSPACE, PROJECT, True) in update_transaction.calls

    archive_transaction = FakeTransaction()
    assert _service(archive_transaction).archive_project(ACTOR, ORG, WORKSPACE, PROJECT) is None
    assert archive_transaction.current_project.status is ProjectStatus.ARCHIVED
    assert archive_transaction.mutations == ["archive"]


@pytest.mark.parametrize("status", [OrganizationStatus.DISABLED, WorkspaceStatus.DISABLED])
def test_disabled_parent_fails_closed_without_mutation(status) -> None:
    transaction = FakeTransaction(
        organization_status=(
            status if isinstance(status, OrganizationStatus) else OrganizationStatus.ACTIVE
        ),
        workspace_status=(
            status if isinstance(status, WorkspaceStatus) else WorkspaceStatus.ACTIVE
        ),
    )
    with pytest.raises(ProjectConflictError):
        _service(transaction).create_project(ACTOR, ORG, WORKSPACE, "Never")
    assert transaction.mutations == []
    assert transaction.calls[-2:] == [("rollback",), ("close",)]


def test_hidden_and_missing_project_have_the_same_static_failure() -> None:
    hidden = FakeTransaction(organization_role=OrganizationRole.MEMBER, workspace_role=None)
    missing = FakeTransaction(project=replace(_project(), project_id=UUID(int=999)))
    errors = []
    for transaction in (hidden, missing):
        with pytest.raises(ProjectNotFoundError) as captured:
            _service(transaction).get_project(ACTOR, ORG, WORKSPACE, PROJECT)
        errors.append((type(captured.value), str(captured.value)))
        assert transaction.mutations == []
    assert errors[0] == errors[1] == (ProjectNotFoundError, "resource not found")


def test_known_workspace_without_permission_is_forbidden() -> None:
    transaction = FakeTransaction(
        organization_role=OrganizationRole.MEMBER, workspace_role=WorkspaceRole.VIEWER
    )
    with pytest.raises(ProjectAuthorizationDeniedError, match="authorization denied"):
        _service(transaction).update_project(ACTOR, ORG, WORKSPACE, PROJECT, "Never")
    assert transaction.mutations == []


@pytest.mark.parametrize("operation", ["update", "archive"])
def test_archived_project_cannot_be_mutated(operation: str) -> None:
    transaction = FakeTransaction(project=_project(status=ProjectStatus.ARCHIVED))
    service = _service(transaction)
    with pytest.raises(ProjectConflictError):
        if operation == "update":
            service.update_project(ACTOR, ORG, WORKSPACE, PROJECT, "Never")
        else:
            service.archive_project(ACTOR, ORG, WORKSPACE, PROJECT)
    assert transaction.mutations == []


@pytest.mark.parametrize("limit", [0, 101, True, 1.0])
def test_invalid_pagination_never_acquires_a_transaction(limit) -> None:
    factory = Factory()
    service = ProjectService(factory, clock=lambda: NOW)
    with pytest.raises(ProjectValidationError):
        service.list_projects(ACTOR, ORG, WORKSPACE, limit=limit)
    assert factory.calls == 0


def test_nonexistent_canonical_cursor_is_forwarded_without_global_lookup() -> None:
    cursor = UUID(int=987)
    transaction = FakeTransaction(rows=())
    page = _service(transaction).list_projects(ACTOR, ORG, WORKSPACE, after=cursor, limit=50)
    assert page.items == () and page.next_cursor is None
    assert ("list", ORG, WORKSPACE, cursor, 51) in transaction.calls


def test_cursor_requires_an_exact_uuid_before_transaction_acquisition() -> None:
    class HostileUuid(UUID):
        pass

    for cursor in (str(PROJECT), HostileUuid(str(PROJECT))):
        factory = Factory()
        service = ProjectService(factory, clock=lambda: NOW)
        with pytest.raises(ProjectValidationError, match="project request is invalid"):
            service.list_projects(ACTOR, ORG, WORKSPACE, after=cursor)
        assert factory.calls == 0


def test_tenant_mismatches_never_fall_back_globally_or_mutate() -> None:
    other_organization = UUID(int=701)
    other_workspace = UUID(int=702)
    scenarios = (
        (other_organization, WORKSPACE),
        (ORG, other_workspace),
        (other_organization, other_workspace),
    )
    for organization_id, workspace_id in scenarios:
        transaction = FakeTransaction(project=_project())
        with pytest.raises(ProjectNotFoundError, match="resource not found"):
            _service(transaction).get_project(ACTOR, organization_id, workspace_id, PROJECT)
        assert transaction.mutations == []
        assert ("project", organization_id, workspace_id, PROJECT, False) in transaction.calls
        assert not any(call[0] in {"create", "rename", "archive"} for call in transaction.calls)


def test_hidden_missing_and_cross_workspace_project_have_identical_failures() -> None:
    other_workspace = UUID(int=703)
    transactions = (
        FakeTransaction(organization_role=OrganizationRole.MEMBER, workspace_role=None),
        FakeTransaction(project=replace(_project(), project_id=UUID(int=704))),
        FakeTransaction(project=_project()),
    )
    scopes = ((ORG, WORKSPACE), (ORG, WORKSPACE), (ORG, other_workspace))
    failures = []
    for transaction, (organization_id, workspace_id) in zip(transactions, scopes, strict=True):
        with pytest.raises(ProjectNotFoundError) as captured:
            _service(transaction).get_project(ACTOR, organization_id, workspace_id, PROJECT)
        failures.append((type(captured.value), str(captured.value)))
        assert transaction.mutations == []
    assert failures == [(ProjectNotFoundError, "resource not found")] * 3


def test_invalid_actor_clock_id_and_uuid_fail_before_mutation() -> None:
    transaction = FakeTransaction()
    with pytest.raises(AuthenticationRequiredError):
        _service(transaction).create_project(object(), ORG, WORKSPACE, "Never")
    with pytest.raises(ProjectError, match="clock"):
        ProjectService(Factory(transaction), clock=lambda: datetime(2026, 8, 21)).create_project(
            ACTOR, ORG, WORKSPACE, "Never"
        )
    with pytest.raises(ProjectError, match="identifier"):
        ProjectService(
            Factory(transaction), clock=lambda: NOW, id_factory=lambda: str(PROJECT)
        ).create_project(ACTOR, ORG, WORKSPACE, "Never")
    with pytest.raises(ProjectValidationError):
        _service(transaction).get_project(ACTOR, str(ORG), WORKSPACE, PROJECT)
    assert transaction.mutations == []


def test_inactive_principal_rolls_back_and_performs_zero_mutation() -> None:
    transaction = FakeTransaction(principal_active=False)
    with pytest.raises(AuthenticationRequiredError):
        _service(transaction).create_project(ACTOR, ORG, WORKSPACE, "Never")
    assert transaction.mutations == []
    assert transaction.calls[-2:] == [("rollback",), ("close",)]


def test_commit_failure_is_observable_and_no_nominal_result_is_returned() -> None:
    marker = RuntimeError("commit marker")
    transaction = FakeTransaction(commit_error=marker)
    with pytest.raises(RuntimeError) as captured:
        _service(transaction).create_project(ACTOR, ORG, WORKSPACE, "Project")
    assert captured.value is marker
    assert transaction.calls[-3:] == [("commit",), ("rollback",), ("close",)]


def test_acquisition_and_control_failures_are_preserved_without_retry() -> None:
    marker = RuntimeError("acquisition marker")
    calls = 0

    def failing_factory():
        nonlocal calls
        calls += 1
        raise marker

    with pytest.raises(RuntimeError) as captured:
        ProjectService(failing_factory, clock=lambda: NOW).list_projects(ACTOR, ORG, WORKSPACE)
    assert captured.value is marker and calls == 1

    signal = KeyboardInterrupt()
    transaction = FakeTransaction(operation_error=signal)
    with pytest.raises(KeyboardInterrupt) as captured_signal:
        _service(transaction).create_project(ACTOR, ORG, WORKSPACE, "Project")
    assert captured_signal.value is signal
    assert transaction.calls[-2:] == [("rollback",), ("close",)]


def test_collision_contract_is_workspace_scoped() -> None:
    conflict = FakeTransaction(operation_error=ProjectConflictError("resource conflict"))
    with pytest.raises(ProjectConflictError):
        _service(conflict).create_project(ACTOR, ORG, WORKSPACE, "PROJECT")
    assert conflict.mutations == []

    other_workspace = UUID(int=777)
    first = _service(FakeTransaction()).create_project(ACTOR, ORG, WORKSPACE, "Project")
    second = _service(FakeTransaction()).create_project(ACTOR, ORG, other_workspace, "PROJECT")
    assert first.normalized_name == second.normalized_name
    assert first.workspace_id != second.workspace_id
