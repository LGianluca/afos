from __future__ import annotations

import ast
import os
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from queue import Empty, Queue
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from alembic.config import Config
from sqlalchemy import delete, event, inspect, select, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from alembic import command
from app.application.authentication import AuthenticationRequiredError
from app.application.tenancy import (
    Actor,
    AuthorizationDeniedError,
    OrganizationMembershipRecord,
    OrganizationRole,
    OrganizationStatus,
    ResourceConflictError,
    ResourceNotFoundError,
    TenancyService,
    WorkspaceMembershipRecord,
    WorkspaceRole,
    WorkspaceStatus,
)
from app.core.security import hash_password
from app.db.base import Base
from app.db.models.password_credential import PasswordCredential
from app.db.models.tenancy import (
    Organization,
    OrganizationMembership,
    Workspace,
    WorkspaceMembership,
)
from app.db.models.user import User, UserStatus
from app.db.models.user_session import UserSession
from app.db.session import create_engine_from_url, create_session_factory
from app.db.tenancy import SQLAlchemyTenancyTransaction, create_tenancy_transaction_factory
from app.persistence.errors import PersistenceOperationError, PersistenceUnavailableError

NOW = datetime(2026, 8, 21, 10, 0, tzinfo=UTC)
ORG = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
ORG_TWO = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaab")
OWNER = UUID("11111111-1111-4111-8111-111111111111")
OWNER_TWO = UUID("22222222-2222-4222-8222-222222222222")
MEMBER = UUID("33333333-3333-4333-8333-333333333333")
WORKSPACE = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
WORKSPACE_TWO = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbc")
WORKSPACE_THREE = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbd")
SESSION_ONE = UUID("55555555-5555-4555-8555-555555555551")
SESSION_TWO = UUID("55555555-5555-4555-8555-555555555552")
API_ROOT = Path(__file__).parents[1]
ALEMBIC_CONFIG = API_ROOT / "alembic.ini"


def test_tenancy_metadata_has_named_composite_integrity_and_no_explicit_indexes() -> None:
    expected = {
        "organizations",
        "organization_memberships",
        "workspaces",
        "workspace_memberships",
    }
    assert expected <= set(Base.metadata.tables)
    for name in expected:
        assert Base.metadata.tables[name].indexes == set()
        assert all(constraint.name for constraint in Base.metadata.tables[name].constraints)
    workspace_memberships = Base.metadata.tables["workspace_memberships"]
    assert {str(constraint.name) for constraint in workspace_memberships.constraints} == {
        "pk_workspace_memberships",
        "fk_workspace_memberships_organization_workspace_workspaces",
        "fk_ws_memberships_org_user_org_memberships",
    }
    workspaces = Base.metadata.tables["workspaces"]
    assert {
        "uq_workspaces_organization_id_workspace_id",
        "uq_workspaces_organization_normalized_name",
    } <= {str(constraint.name) for constraint in workspaces.constraints}


def test_named_collisions_are_conflicts_and_unexpected_integrity_is_internal() -> None:
    for constraint, expected in (
        ("uq_workspaces_organization_normalized_name", ResourceConflictError),
        ("private_unexpected_constraint", PersistenceOperationError),
    ):
        session = MagicMock(spec=Session)
        original = SimpleNamespace(diag=SimpleNamespace(constraint_name=constraint))
        session.flush.side_effect = IntegrityError("sensitive", {}, original)
        transaction = SQLAlchemyTenancyTransaction(session)
        with pytest.raises(expected) as captured:
            transaction.add_organization_member(
                OrganizationMembershipRecord(ORG, OWNER, OrganizationRole.MEMBER, NOW)
            )
        assert session.flush.call_count == 1
        assert "sensitive" not in repr(captured.value)


@pytest.mark.parametrize(
    ("method", "message"),
    [
        ("commit", "tenancy persistence commit failed"),
        ("rollback", "tenancy persistence rollback failed"),
        ("close", "tenancy persistence close failed"),
    ],
)
def test_lifecycle_failures_are_static_exactly_once(method: str, message: str) -> None:
    session = MagicMock(spec=Session)
    getattr(session, method).side_effect = SQLAlchemyError("secret database marker")
    transaction = SQLAlchemyTenancyTransaction(session)
    with pytest.raises(PersistenceOperationError, match=f"^{message}$") as captured:
        getattr(transaction, method)()
    assert getattr(session, method).call_count == 1
    assert "secret" not in repr(captured.value)


def test_session_acquisition_failure_is_unavailable_without_retry() -> None:
    factory = MagicMock(side_effect=SQLAlchemyError("private URL"))
    transaction_factory = create_tenancy_transaction_factory(factory)
    with pytest.raises(PersistenceUnavailableError):
        transaction_factory()
    factory.assert_called_once_with()


def test_last_owner_change_and_remove_are_checked_under_membership_lock() -> None:
    membership = OrganizationMembership(
        organization_id=ORG, user_id=OWNER, role=OrganizationRole.OWNER, created_at=NOW
    )
    session = MagicMock(spec=Session)
    session.scalars.side_effect = [(membership,), (membership,)]
    transaction = SQLAlchemyTenancyTransaction(session)
    with pytest.raises(ResourceConflictError):
        transaction.change_organization_role(ORG, OWNER, OrganizationRole.ADMIN)
    with pytest.raises(ResourceConflictError):
        transaction.remove_organization_member(ORG, OWNER)
    statements = [call.args[0] for call in session.scalars.call_args_list]
    assert all("FOR UPDATE" in str(statement) for statement in statements)
    assert session.flush.call_count == 0


@pytest.mark.parametrize("elevated_role", [OrganizationRole.ADMIN, OrganizationRole.OWNER])
def test_promotion_locks_and_removes_explicit_workspace_assignments(
    elevated_role: OrganizationRole,
) -> None:
    target = OrganizationMembership(
        organization_id=ORG,
        user_id=MEMBER,
        role=OrganizationRole.MEMBER,
        created_at=NOW,
    )
    workspace = Workspace(
        workspace_id=WORKSPACE,
        organization_id=ORG,
        display_name="Workspace",
        normalized_name="workspace",
        status=WorkspaceStatus.ACTIVE,
        created_at=NOW,
        updated_at=NOW,
    )
    assignment = WorkspaceMembership(
        organization_id=ORG,
        workspace_id=WORKSPACE,
        user_id=MEMBER,
        role=WorkspaceRole.VIEWER,
        created_at=NOW,
    )
    session = MagicMock(spec=Session)
    session.scalars.side_effect = [(target,), (workspace,), (assignment,)]
    transaction = SQLAlchemyTenancyTransaction(session)
    changed = transaction.change_organization_role(ORG, MEMBER, elevated_role)
    assert changed.role is elevated_role
    session.delete.assert_called_once_with(assignment)
    session.flush.assert_called_once_with()
    statements = [str(call.args[0]) for call in session.scalars.call_args_list]
    assert all("FOR UPDATE" in statement for statement in statements)
    assert statements[0].index("organization_memberships") >= 0
    assert statements[1].index("workspaces") >= 0
    assert statements[2].index("workspace_memberships") >= 0


def _statement_shapes(session: MagicMock) -> tuple[str, ...]:
    return tuple(
        " ".join(str(call.args[0].compile(dialect=postgresql.dialect())).split())
        for call in session.scalar.call_args_list
    )


def test_principal_revalidation_reads_user_then_bound_session_and_locks_mutations() -> None:
    user = _user(OWNER, "principal@example.com")
    valid = UserSession(
        session_id=SESSION_ONE,
        user_id=OWNER,
        token_digest="e" * 64,
        created_at=NOW,
        expires_at=NOW + timedelta(days=1),
    )
    session = MagicMock(spec=Session)
    session.scalar.side_effect = [user, valid]
    transaction = SQLAlchemyTenancyTransaction(session)
    assert transaction.principal_is_active(OWNER, SESSION_ONE, NOW, lock=True)
    statements = _statement_shapes(session)
    assert statements[0].endswith("FOR UPDATE OF users")
    assert statements[1].endswith("FOR UPDATE OF user_sessions")
    assert "user_sessions.session_id" in statements[1]
    assert "user_sessions.user_id" in statements[1]


@pytest.mark.parametrize(
    "failure", ["missing-user", "missing-session", "disabled", "revoked", "expired"]
)
def test_principal_revalidation_fails_closed_for_every_invalid_binding(failure: str) -> None:
    user = _user(OWNER, "principal-invalid@example.com")
    session_record = UserSession(
        session_id=SESSION_ONE,
        user_id=OWNER,
        token_digest="f" * 64,
        created_at=NOW - timedelta(days=2),
        expires_at=NOW + timedelta(days=1),
    )
    if failure == "disabled":
        user.status = UserStatus.DISABLED
    elif failure == "revoked":
        session_record.revoked_at = NOW - timedelta(minutes=1)
    elif failure == "expired":
        session_record.expires_at = NOW - timedelta(days=1)
    values = [None if failure == "missing-user" else user]
    values.append(None if failure == "missing-session" else session_record)
    session = MagicMock(spec=Session)
    session.scalar.side_effect = values
    transaction = SQLAlchemyTenancyTransaction(session)
    assert not transaction.principal_is_active(OWNER, SESSION_ONE, NOW, lock=True)
    assert session.scalar.call_count == 2


def test_organization_missing_and_hidden_locked_probes_have_identical_query_shape() -> None:
    organization = Organization(
        organization_id=ORG,
        display_name="Organization",
        status=OrganizationStatus.ACTIVE,
        created_at=NOW,
        updated_at=NOW,
    )
    shapes = []
    for values in ([None, None], [organization, None]):
        session = MagicMock(spec=Session)
        session.scalar.side_effect = values
        assert (
            SQLAlchemyTenancyTransaction(session).organization_access(ORG, OWNER, lock=True) is None
        )
        assert session.scalar.call_count == 2
        shapes.append(_statement_shapes(session))
    assert shapes[0] == shapes[1]


def test_workspace_missing_and_hidden_locked_probes_have_identical_query_shape() -> None:
    organization = Organization(
        organization_id=ORG,
        display_name="Organization",
        status=OrganizationStatus.ACTIVE,
        created_at=NOW,
        updated_at=NOW,
    )
    membership = OrganizationMembership(
        organization_id=ORG,
        user_id=MEMBER,
        role=OrganizationRole.MEMBER,
        created_at=NOW,
    )
    workspace = Workspace(
        workspace_id=WORKSPACE,
        organization_id=ORG,
        display_name="Workspace",
        normalized_name="workspace",
        status=WorkspaceStatus.ACTIVE,
        created_at=NOW,
        updated_at=NOW,
    )
    shapes = []
    for values in (
        [organization, membership, None, None],
        [organization, membership, workspace, None],
    ):
        session = MagicMock(spec=Session)
        session.scalar.side_effect = values
        assert (
            SQLAlchemyTenancyTransaction(session).workspace_access(
                ORG, WORKSPACE, MEMBER, lock=True
            )
            is None
            or values[2] is workspace
        )
        assert session.scalar.call_count == 4
        shapes.append(_statement_shapes(session))
    assert shapes[0] == shapes[1]


def test_tenancy_application_and_adapter_import_boundaries() -> None:
    application_path = API_ROOT / "app" / "application" / "tenancy.py"
    tree = ast.parse(application_path.read_text(encoding="utf-8"))
    imports = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }
    assert not any(
        value.startswith(("fastapi", "starlette", "sqlalchemy", "psycopg", "app.db", "app.api"))
        for value in imports
    )
    adapter_source = (API_ROOT / "app" / "db" / "tenancy.py").read_text(encoding="utf-8")
    assert "fastapi" not in adapter_source
    assert "starlette" not in adapter_source
    assert "HTTPException" not in adapter_source


def _database_url() -> str:
    value = os.environ.get("AFOS_TEST_DATABASE_URL")
    if value is None:
        pytest.skip("AFOS_TEST_DATABASE_URL is not configured for this test runtime")
    return value


def _user(user_id: UUID, email: str) -> User:
    user = User(
        user_id=user_id,
        email_normalized=email,
        display_name=email.split("@", 1)[0],
        status=UserStatus.ACTIVE,
    )
    user.password_credential = PasswordCredential(
        password_hash=hash_password("a sufficiently long password")
    )
    return user


@pytest.mark.parametrize("revocation", ["disable-user", "revoke-session"])
def test_real_postgresql_committed_auth_revocation_precedes_tenancy_without_mutation(
    monkeypatch: pytest.MonkeyPatch,
    revocation: str,
) -> None:
    database_url = _database_url()
    monkeypatch.setenv("AFOS_DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine_from_url(database_url)
    session_factory = create_session_factory(engine)
    try:
        with session_factory.begin() as session:
            session.add(_user(OWNER, f"{revocation}@example.com"))
            session.add(
                UserSession(
                    session_id=SESSION_ONE,
                    user_id=OWNER,
                    token_digest="e" * 64,
                    created_at=NOW,
                    expires_at=NOW + timedelta(days=1),
                )
            )
        with session_factory.begin() as revocation_transaction:
            if revocation == "disable-user":
                user = revocation_transaction.get(User, OWNER)
                assert user is not None
                user.status = UserStatus.DISABLED
            else:
                user_session = revocation_transaction.get(UserSession, SESSION_ONE)
                assert user_session is not None
                user_session.revoked_at = NOW

        service = TenancyService(
            create_tenancy_transaction_factory(session_factory), clock=lambda: NOW
        )
        with pytest.raises(AuthenticationRequiredError, match="^authentication required$"):
            service.create_organization(Actor(OWNER, SESSION_ONE), "Must not exist")
        with session_factory() as verification:
            assert verification.scalar(select(Organization)) is None
            assert verification.scalar(select(OrganizationMembership)) is None
    finally:
        engine.dispose()


def test_real_postgresql_tenancy_lock_linearizes_before_session_revocation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = _database_url()
    monkeypatch.setenv("AFOS_DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine_from_url(database_url)
    session_factory = create_session_factory(engine)
    principal_locked = threading.Event()
    release_tenancy = threading.Event()

    class CheckpointTransaction(SQLAlchemyTenancyTransaction):
        def principal_is_active(
            self,
            user_id: UUID,
            session_id: UUID,
            now: datetime,
            *,
            lock: bool,
        ) -> bool:
            active = super().principal_is_active(user_id, session_id, now, lock=lock)
            principal_locked.set()
            assert release_tenancy.wait(timeout=10)
            return active

    try:
        with session_factory.begin() as session:
            session.add(_user(OWNER, "linearization@example.com"))
            session.add(
                UserSession(
                    session_id=SESSION_ONE,
                    user_id=OWNER,
                    token_digest="f" * 64,
                    created_at=NOW,
                    expires_at=NOW + timedelta(days=1),
                )
            )

        tenancy_outcome: list[Exception | None] = []

        def tenancy_request() -> None:
            service = TenancyService(
                lambda: CheckpointTransaction(session_factory()), clock=lambda: NOW
            )
            try:
                service.create_organization(Actor(OWNER, SESSION_ONE), "Linearized")
            except Exception as error:  # thread outcome must be relayed to the test
                tenancy_outcome.append(error)
            else:
                tenancy_outcome.append(None)

        tenancy_thread = threading.Thread(target=tenancy_request)
        tenancy_thread.start()
        assert principal_locked.wait(timeout=10)

        revoke_attempted = threading.Event()
        revoker_pid: list[int] = []

        def revoke_request() -> None:
            with session_factory.begin() as revocation_transaction:
                revoker_pid.append(
                    int(revocation_transaction.scalar(text("SELECT pg_backend_pid()")))
                )

                def observe(_conn, _cursor, statement, _parameters, _context, _many) -> None:
                    if statement.lstrip().startswith("UPDATE user_sessions"):
                        revoke_attempted.set()

                event.listen(revocation_transaction.connection(), "before_cursor_execute", observe)
                user_session = revocation_transaction.get(UserSession, SESSION_ONE)
                assert user_session is not None
                user_session.revoked_at = NOW

        revoke_thread = threading.Thread(target=revoke_request)
        revoke_thread.start()
        assert revoke_attempted.wait(timeout=10)
        blockers: list[int] = []
        with engine.connect() as observer:
            for _ in range(1_000):
                blockers = list(
                    observer.execute(
                        text("SELECT unnest(pg_blocking_pids(:pid))"),
                        {"pid": revoker_pid[0]},
                    ).scalars()
                )
                if blockers:
                    break
        assert blockers
        release_tenancy.set()
        tenancy_thread.join(timeout=10)
        revoke_thread.join(timeout=10)
        assert not tenancy_thread.is_alive()
        assert not revoke_thread.is_alive()
        assert tenancy_outcome == [None]
        with session_factory() as verification:
            assert verification.scalar(select(Organization)) is not None
            user_session = verification.get(UserSession, SESSION_ONE)
            assert user_session is not None
            assert user_session.revoked_at == NOW
    finally:
        release_tenancy.set()
        engine.dispose()


def test_real_postgresql_composite_constraints_cascade_and_auth_preservation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = _database_url()
    monkeypatch.setenv("AFOS_DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    command.downgrade(config, "base")
    command.upgrade(config, "20260821_0003")
    engine = create_engine_from_url(database_url)
    session_factory = create_session_factory(engine)
    try:
        with session_factory.begin() as session:
            session.add_all(
                [_user(OWNER, "owner@example.com"), _user(OWNER_TWO, "owner2@example.com")]
            )
            session.add_all(
                [
                    UserSession(
                        session_id=session_id,
                        user_id=user_id,
                        token_digest=character * 64,
                        created_at=NOW,
                        expires_at=NOW + timedelta(days=1),
                    )
                    for session_id, user_id, character in (
                        (SESSION_ONE, OWNER, "a"),
                        (SESSION_TWO, OWNER_TWO, "b"),
                    )
                ]
            )
        command.upgrade(config, "20260821_0004")
        with session_factory.begin() as session:
            assert session.scalar(select(User).where(User.user_id == OWNER)) is not None
            session.add_all(
                [
                    Organization(
                        organization_id=ORG,
                        display_name="One",
                        status=OrganizationStatus.ACTIVE,
                        created_at=NOW,
                        updated_at=NOW,
                    ),
                    Organization(
                        organization_id=ORG_TWO,
                        display_name="Two",
                        status=OrganizationStatus.ACTIVE,
                        created_at=NOW,
                        updated_at=NOW,
                    ),
                ]
            )
            session.flush()
            session.add_all(
                [
                    OrganizationMembership(
                        organization_id=ORG,
                        user_id=OWNER,
                        role=OrganizationRole.OWNER,
                        created_at=NOW,
                    ),
                    OrganizationMembership(
                        organization_id=ORG_TWO,
                        user_id=OWNER_TWO,
                        role=OrganizationRole.OWNER,
                        created_at=NOW,
                    ),
                ]
            )
            session.add(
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
            session.add(
                Workspace(
                    workspace_id=WORKSPACE_TWO,
                    organization_id=ORG_TWO,
                    display_name="Workspace",
                    normalized_name="workspace",
                    status=WorkspaceStatus.ACTIVE,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        with pytest.raises(IntegrityError) as duplicate_organization_membership:
            with session_factory.begin() as session:
                session.add(
                    OrganizationMembership(
                        organization_id=ORG,
                        user_id=OWNER,
                        role=OrganizationRole.MEMBER,
                        created_at=NOW,
                    )
                )
        assert (
            duplicate_organization_membership.value.orig.diag.constraint_name
            == "pk_organization_memberships"
        )
        with pytest.raises(IntegrityError) as duplicate_workspace_name:
            with session_factory.begin() as session:
                session.add(
                    Workspace(
                        workspace_id=WORKSPACE_THREE,
                        organization_id=ORG,
                        display_name="WORKSPACE",
                        normalized_name="workspace",
                        status=WorkspaceStatus.ACTIVE,
                        created_at=NOW,
                        updated_at=NOW,
                    )
                )
        assert (
            duplicate_workspace_name.value.orig.diag.constraint_name
            == "uq_workspaces_organization_normalized_name"
        )
        with pytest.raises(IntegrityError) as workspace_scope_violation:
            with session_factory.begin() as session:
                session.add(
                    WorkspaceMembership(
                        organization_id=ORG_TWO,
                        workspace_id=WORKSPACE,
                        user_id=OWNER_TWO,
                        role=WorkspaceRole.VIEWER,
                        created_at=NOW,
                    )
                )
        assert (
            workspace_scope_violation.value.orig.diag.constraint_name
            == "fk_workspace_memberships_organization_workspace_workspaces"
        )
        with pytest.raises(IntegrityError) as user_scope_violation:
            with session_factory.begin() as session:
                session.add(
                    WorkspaceMembership(
                        organization_id=ORG,
                        workspace_id=WORKSPACE,
                        user_id=OWNER_TWO,
                        role=WorkspaceRole.VIEWER,
                        created_at=NOW,
                    )
                )
        assert (
            user_scope_violation.value.orig.diag.constraint_name
            == "fk_ws_memberships_org_user_org_memberships"
        )
        with session_factory.begin() as session:
            session.add(
                WorkspaceMembership(
                    organization_id=ORG,
                    workspace_id=WORKSPACE,
                    user_id=OWNER,
                    role=WorkspaceRole.MANAGER,
                    created_at=NOW,
                )
            )
        with pytest.raises(IntegrityError) as duplicate_workspace_membership:
            with session_factory.begin() as session:
                session.add(
                    WorkspaceMembership(
                        organization_id=ORG,
                        workspace_id=WORKSPACE,
                        user_id=OWNER,
                        role=WorkspaceRole.CONTRIBUTOR,
                        created_at=NOW,
                    )
                )
        assert (
            duplicate_workspace_membership.value.orig.diag.constraint_name
            == "pk_workspace_memberships"
        )
        with session_factory.begin() as session:
            workspace = session.get(Workspace, WORKSPACE)
            assert workspace is not None
            session.delete(workspace)
        with session_factory() as session:
            assert session.scalar(select(WorkspaceMembership)) is None
        with session_factory.begin() as session:
            session.add(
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
            session.add(
                WorkspaceMembership(
                    organization_id=ORG,
                    workspace_id=WORKSPACE,
                    user_id=OWNER,
                    role=WorkspaceRole.MANAGER,
                    created_at=NOW,
                )
            )
        with session_factory.begin() as session:
            session.execute(
                delete(OrganizationMembership).where(
                    OrganizationMembership.organization_id == ORG,
                    OrganizationMembership.user_id == OWNER,
                )
            )
        with session_factory() as session:
            assert session.scalar(select(WorkspaceMembership)) is None
        with session_factory.begin() as session:
            session.add(
                OrganizationMembership(
                    organization_id=ORG,
                    user_id=OWNER,
                    role=OrganizationRole.OWNER,
                    created_at=NOW,
                )
            )
            session.add(
                WorkspaceMembership(
                    organization_id=ORG,
                    workspace_id=WORKSPACE,
                    user_id=OWNER,
                    role=WorkspaceRole.MANAGER,
                    created_at=NOW,
                )
            )
        with session_factory.begin() as session:
            organization = session.get(Organization, ORG)
            assert organization is not None
            session.delete(organization)
        with session_factory() as session:
            assert session.get(Workspace, WORKSPACE) is None
            assert (
                session.scalar(
                    select(OrganizationMembership).where(
                        OrganizationMembership.organization_id == ORG
                    )
                )
                is None
            )
            assert (
                session.scalar(
                    select(WorkspaceMembership).where(WorkspaceMembership.organization_id == ORG)
                )
                is None
            )
        with session_factory.begin() as session:
            session.add(
                WorkspaceMembership(
                    organization_id=ORG_TWO,
                    workspace_id=WORKSPACE_TWO,
                    user_id=OWNER_TWO,
                    role=WorkspaceRole.VIEWER,
                    created_at=NOW,
                )
            )
        with session_factory.begin() as session:
            user = session.get(User, OWNER_TWO)
            assert user is not None
            session.delete(user)
        with session_factory() as session:
            assert session.get(OrganizationMembership, (ORG_TWO, OWNER_TWO)) is None
            assert session.get(WorkspaceMembership, (WORKSPACE_TWO, OWNER_TWO)) is None
        command.downgrade(config, "20260821_0003")
        assert "organizations" not in inspect(engine).get_table_names()
        with session_factory() as session:
            assert session.scalar(select(User).where(User.user_id == OWNER)) is not None
        command.upgrade(config, "20260821_0004")
    finally:
        engine.dispose()


def test_real_postgresql_concurrent_owner_removals_cannot_leave_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = _database_url()
    monkeypatch.setenv("AFOS_DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine_from_url(database_url)
    session_factory = create_session_factory(engine)
    session_expires_at = datetime.now(UTC) + timedelta(days=1)
    try:
        with session_factory.begin() as session:
            session.add_all(
                [
                    _user(OWNER, "race1@example.com"),
                    _user(OWNER_TWO, "race2@example.com"),
                    _user(MEMBER, "race-member@example.com"),
                ]
            )
            session.add_all(
                [
                    UserSession(
                        session_id=SESSION_ONE,
                        user_id=OWNER,
                        token_digest="c" * 64,
                        created_at=NOW,
                        expires_at=session_expires_at,
                    ),
                    UserSession(
                        session_id=SESSION_TWO,
                        user_id=OWNER_TWO,
                        token_digest="d" * 64,
                        created_at=NOW,
                        expires_at=session_expires_at,
                    ),
                ]
            )
            session.add(
                Organization(
                    organization_id=ORG,
                    display_name="Race",
                    status=OrganizationStatus.ACTIVE,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            session.flush()
            session.add_all(
                [
                    OrganizationMembership(
                        organization_id=ORG,
                        user_id=user_id,
                        role=OrganizationRole.OWNER,
                        created_at=NOW,
                    )
                    for user_id in (OWNER, OWNER_TWO)
                ]
            )
        membership_barrier = threading.Barrier(2)
        membership_outcomes: list[type[BaseException] | None] = []

        def add_member() -> None:
            service = TenancyService(create_tenancy_transaction_factory(session_factory))
            membership_barrier.wait()
            try:
                service.add_organization_member(
                    Actor(OWNER, SESSION_ONE), ORG, MEMBER, OrganizationRole.MEMBER
                )
            except ResourceConflictError as error:
                membership_outcomes.append(type(error))
            else:
                membership_outcomes.append(None)

        membership_threads = [threading.Thread(target=add_member) for _ in range(2)]
        for thread in membership_threads:
            thread.start()
        for thread in membership_threads:
            thread.join(timeout=10)
        assert all(not thread.is_alive() for thread in membership_threads)
        assert membership_outcomes.count(None) == 1
        assert membership_outcomes.count(ResourceConflictError) == 1

        barrier = threading.Barrier(2)
        outcomes: list[type[BaseException] | None] = []

        def remove(actor_id: UUID, session_id: UUID, target_id: UUID) -> None:
            service = TenancyService(create_tenancy_transaction_factory(session_factory))
            barrier.wait()
            try:
                service.remove_organization_member(Actor(actor_id, session_id), ORG, target_id)
            except (ResourceNotFoundError, ResourceConflictError) as error:
                outcomes.append(type(error))
            else:
                outcomes.append(None)

        threads = [
            threading.Thread(target=remove, args=(OWNER, SESSION_ONE, OWNER_TWO)),
            threading.Thread(target=remove, args=(OWNER_TWO, SESSION_TWO, OWNER)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        assert all(not thread.is_alive() for thread in threads)
        assert outcomes.count(None) == 1
        with session_factory() as session:
            owners = tuple(
                session.scalars(
                    select(OrganizationMembership).where(
                        OrganizationMembership.organization_id == ORG,
                        OrganizationMembership.role == OrganizationRole.OWNER,
                    )
                )
            )
        assert len(owners) == 1
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("first_action", "second_action"),
    [
        ("remove-other", "remove-other"),
        ("remove-self", "remove-self"),
        ("demote-other", "demote-other"),
        ("remove-other", "demote-other"),
    ],
)
def test_real_postgresql_owner_races_prove_organization_lock_wait(
    monkeypatch: pytest.MonkeyPatch,
    first_action: str,
    second_action: str,
) -> None:
    database_url = _database_url()
    monkeypatch.setenv("AFOS_DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine_from_url(database_url)
    session_factory = create_session_factory(engine)

    def apply(transaction, action: str, target_id: UUID) -> None:
        if action.startswith("remove"):
            transaction.remove_organization_member(ORG, target_id)
        else:
            transaction.change_organization_role(ORG, target_id, OrganizationRole.ADMIN)

    try:
        with session_factory.begin() as session:
            session.add_all(
                [_user(OWNER, "lock-a@example.com"), _user(OWNER_TWO, "lock-b@example.com")]
            )
            session.add_all(
                [
                    UserSession(
                        session_id=SESSION_ONE,
                        user_id=OWNER,
                        token_digest="1" * 64,
                        created_at=NOW,
                        expires_at=NOW + timedelta(days=1),
                    ),
                    UserSession(
                        session_id=SESSION_TWO,
                        user_id=OWNER_TWO,
                        token_digest="2" * 64,
                        created_at=NOW,
                        expires_at=NOW + timedelta(days=1),
                    ),
                    Organization(
                        organization_id=ORG,
                        display_name="Lock proof",
                        status=OrganizationStatus.ACTIVE,
                        created_at=NOW,
                        updated_at=NOW,
                    ),
                ]
            )
            session.flush()
            session.add_all(
                [
                    OrganizationMembership(
                        organization_id=ORG,
                        user_id=user_id,
                        role=OrganizationRole.OWNER,
                        created_at=NOW,
                    )
                    for user_id in (OWNER, OWNER_TWO)
                ]
            )

        first_session = session_factory()
        first = SQLAlchemyTenancyTransaction(first_session)
        assert first.principal_is_active(OWNER, SESSION_ONE, NOW, lock=True)
        assert first.organization_access(ORG, OWNER, lock=True) is not None

        attempted = threading.Event()
        second_pid: list[int] = []
        outcome: list[type[BaseException] | None] = []

        def second_request() -> None:
            second_session = session_factory()
            second_pid.append(int(second_session.scalar(text("SELECT pg_backend_pid()"))))

            def observe(_conn, _cursor, statement, _parameters, _context, _many) -> None:
                if "FOR UPDATE OF organizations" in statement:
                    attempted.set()

            event.listen(second_session.connection(), "before_cursor_execute", observe)
            service = TenancyService(
                lambda: SQLAlchemyTenancyTransaction(second_session), clock=lambda: NOW
            )
            target = OWNER_TWO if second_action == "remove-self" else OWNER
            try:
                if second_action.startswith("remove"):
                    service.remove_organization_member(Actor(OWNER_TWO, SESSION_TWO), ORG, target)
                else:
                    service.change_organization_role(
                        Actor(OWNER_TWO, SESSION_TWO),
                        ORG,
                        target,
                        OrganizationRole.ADMIN,
                    )
            except (
                AuthorizationDeniedError,
                ResourceNotFoundError,
                ResourceConflictError,
            ) as error:
                outcome.append(type(error))
            else:
                outcome.append(None)

        thread = threading.Thread(target=second_request)
        thread.start()
        assert attempted.wait(timeout=10)
        assert second_pid
        blockers: list[int] = []
        with engine.connect() as observer:
            for _ in range(1_000):
                blockers = list(
                    observer.execute(
                        text("SELECT unnest(pg_blocking_pids(:pid))"), {"pid": second_pid[0]}
                    ).scalars()
                )
                if blockers:
                    break
        assert blockers

        first_target = OWNER if first_action == "remove-self" else OWNER_TWO
        apply(first, first_action, first_target)
        first_session.commit()
        first_session.close()
        thread.join(timeout=10)
        assert not thread.is_alive()
        assert len(outcome) == 1
        with session_factory() as session:
            owners = tuple(
                session.scalars(
                    select(OrganizationMembership).where(
                        OrganizationMembership.organization_id == ORG,
                        OrganizationMembership.role == OrganizationRole.OWNER,
                    )
                )
            )
        assert owners
    finally:
        engine.dispose()


def test_real_postgresql_membership_scan_proves_its_own_lock_wait(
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
        with session_factory.begin() as session:
            session.add(_user(OWNER, "membership-lock@example.com"))
            session.add(
                Organization(
                    organization_id=ORG,
                    display_name="Membership lock",
                    status=OrganizationStatus.ACTIVE,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            session.flush()
            session.add(
                OrganizationMembership(
                    organization_id=ORG,
                    user_id=OWNER,
                    role=OrganizationRole.OWNER,
                    created_at=NOW,
                )
            )
        first_session = session_factory()
        first = SQLAlchemyTenancyTransaction(first_session)
        assert first._locked_organization_memberships(ORG)  # noqa: SLF001 - lock oracle
        attempted = threading.Event()
        second_pid: list[int] = []

        def second_scan() -> None:
            second_session = session_factory()
            second_pid.append(int(second_session.scalar(text("SELECT pg_backend_pid()"))))

            def observe(_conn, _cursor, statement, _parameters, _context, _many) -> None:
                if "FOR UPDATE OF organization_memberships" in statement:
                    attempted.set()

            event.listen(second_session.connection(), "before_cursor_execute", observe)
            SQLAlchemyTenancyTransaction(second_session)._locked_organization_memberships(  # noqa: SLF001
                ORG
            )
            second_session.rollback()
            second_session.close()

        thread = threading.Thread(target=second_scan)
        thread.start()
        assert attempted.wait(timeout=10)
        blockers: list[int] = []
        with engine.connect() as observer:
            for _ in range(1_000):
                blockers = list(
                    observer.execute(
                        text("SELECT unnest(pg_blocking_pids(:pid))"),
                        {"pid": second_pid[0]},
                    ).scalars()
                )
                if blockers:
                    break
        assert blockers
        first_session.rollback()
        first_session.close()
        thread.join(timeout=10)
        assert not thread.is_alive()
    finally:
        engine.dispose()


def test_real_postgresql_commit_failure_rolls_back_owner_mutation(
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
        with session_factory.begin() as session:
            session.add_all(
                [_user(OWNER, "commit-a@example.com"), _user(OWNER_TWO, "commit-b@example.com")]
            )
            session.add(
                UserSession(
                    session_id=SESSION_ONE,
                    user_id=OWNER,
                    token_digest="3" * 64,
                    created_at=NOW,
                    expires_at=NOW + timedelta(days=1),
                )
            )
            session.add(
                Organization(
                    organization_id=ORG,
                    display_name="Commit rollback",
                    status=OrganizationStatus.ACTIVE,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            session.flush()
            session.add_all(
                [
                    OrganizationMembership(
                        organization_id=ORG,
                        user_id=user_id,
                        role=OrganizationRole.OWNER,
                        created_at=NOW,
                    )
                    for user_id in (OWNER, OWNER_TWO)
                ]
            )
        failing_session = session_factory()

        def fail_commit(_session) -> None:
            raise SQLAlchemyError("forced commit failure")

        event.listen(failing_session, "before_commit", fail_commit, once=True)
        service = TenancyService(
            lambda: SQLAlchemyTenancyTransaction(failing_session), clock=lambda: NOW
        )
        with pytest.raises(PersistenceOperationError):
            service.remove_organization_member(Actor(OWNER, SESSION_ONE), ORG, OWNER_TWO)
        with session_factory() as session:
            persisted = tuple(
                session.scalars(
                    select(OrganizationMembership).where(
                        OrganizationMembership.organization_id == ORG
                    )
                )
            )
        assert len(persisted) == 2
        assert all(row.role is OrganizationRole.OWNER for row in persisted)
    finally:
        engine.dispose()


def test_real_postgresql_failed_promotion_preserves_role_and_assignment(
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
        with session_factory.begin() as session:
            session.add_all(
                [
                    _user(OWNER, "promotion-owner@example.com"),
                    _user(MEMBER, "promotion-member@example.com"),
                ]
            )
            session.add(
                UserSession(
                    session_id=SESSION_ONE,
                    user_id=OWNER,
                    token_digest="4" * 64,
                    created_at=NOW,
                    expires_at=NOW + timedelta(days=1),
                )
            )
            session.add(
                Organization(
                    organization_id=ORG,
                    display_name="Promotion rollback",
                    status=OrganizationStatus.ACTIVE,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            session.flush()
            session.add_all(
                [
                    OrganizationMembership(
                        organization_id=ORG,
                        user_id=OWNER,
                        role=OrganizationRole.OWNER,
                        created_at=NOW,
                    ),
                    OrganizationMembership(
                        organization_id=ORG,
                        user_id=MEMBER,
                        role=OrganizationRole.MEMBER,
                        created_at=NOW,
                    ),
                    Workspace(
                        workspace_id=WORKSPACE,
                        organization_id=ORG,
                        display_name="Promotion workspace",
                        normalized_name="promotion workspace",
                        status=WorkspaceStatus.ACTIVE,
                        created_at=NOW,
                        updated_at=NOW,
                    ),
                ]
            )
            session.flush()
            session.add(
                WorkspaceMembership(
                    organization_id=ORG,
                    workspace_id=WORKSPACE,
                    user_id=MEMBER,
                    role=WorkspaceRole.VIEWER,
                    created_at=NOW,
                )
            )
        failing_session = session_factory()

        def fail_commit(_session) -> None:
            raise SQLAlchemyError("forced promotion commit failure")

        event.listen(failing_session, "before_commit", fail_commit, once=True)
        service = TenancyService(
            lambda: SQLAlchemyTenancyTransaction(failing_session), clock=lambda: NOW
        )
        with pytest.raises(PersistenceOperationError):
            service.change_organization_role(
                Actor(OWNER, SESSION_ONE), ORG, MEMBER, OrganizationRole.ADMIN
            )
        with session_factory() as verification:
            membership = verification.get(OrganizationMembership, (ORG, MEMBER))
            assignment = verification.get(WorkspaceMembership, (WORKSPACE, MEMBER))
            assert membership is not None
            assert membership.role is OrganizationRole.MEMBER
            assert assignment is not None
    finally:
        engine.dispose()


@pytest.mark.parametrize("linearization", ["assignment-first", "promotion-first"])
def test_real_postgresql_promotion_and_assignment_linearize_without_dormant_access(
    monkeypatch: pytest.MonkeyPatch,
    linearization: str,
) -> None:
    database_url = _database_url()
    monkeypatch.setenv("AFOS_DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine_from_url(database_url)
    session_factory = create_session_factory(engine)
    first_mutation_ready = threading.Event()
    release_first = threading.Event()
    second_lock_attempted = threading.Event()
    first_pid: list[int] = []
    second_pid: list[int] = []
    cleanup_failure = tuple[str, str, str]
    worker_result = tuple[
        str,
        BaseException | None,
        str | None,
        tuple[cleanup_failure, ...],
    ]
    worker_results: Queue[worker_result] = Queue(maxsize=2)
    outcomes: dict[str, tuple[BaseException | None, str | None]] = {}
    primary_error: BaseException | None = None
    secondary_failures: list[cleanup_failure] = []
    lifecycles: dict[str, list[str]] = {"first": [], "second": []}
    started_threads: list[tuple[str, threading.Thread]] = []
    started_workers: set[str] = set()

    class TrackingTransaction(SQLAlchemyTenancyTransaction):
        def __init__(self, session: Session, lifecycle: list[str]) -> None:
            super().__init__(session)
            self.lifecycle = lifecycle

        def commit(self) -> None:
            self.lifecycle.append("commit")
            super().commit()

        def rollback(self) -> None:
            self.lifecycle.append("rollback")
            super().rollback()

        def close(self) -> None:
            self.lifecycle.append("close")
            super().close()

    class AssignmentCheckpointTransaction(TrackingTransaction):
        def put_workspace_member(
            self, membership: WorkspaceMembershipRecord
        ) -> WorkspaceMembershipRecord:
            result = super().put_workspace_member(membership)
            first_mutation_ready.set()
            assert release_first.wait(timeout=10)
            return result

    class PromotionCheckpointTransaction(TrackingTransaction):
        def change_organization_role(
            self, organization_id: UUID, user_id: UUID, role: OrganizationRole
        ) -> OrganizationMembershipRecord:
            result = super().change_organization_role(organization_id, user_id, role)
            first_mutation_ready.set()
            assert release_first.wait(timeout=10)
            return result

    def record_result(
        name: str,
        error: BaseException | None,
        error_phase: str | None,
        cleanup_failures: tuple[cleanup_failure, ...],
    ) -> None:
        worker_results.put_nowait((name, error, error_phase, cleanup_failures))

    def close_worker_session(
        worker_name: str,
        session: Session,
        error: BaseException | None,
        error_phase: str | None,
    ) -> tuple[BaseException | None, str | None, tuple[cleanup_failure, ...]]:
        cleanup_failures: list[cleanup_failure] = []
        try:
            if session.in_transaction():
                session.rollback()
        except BaseException as cleanup_error:
            if error is None:
                error = cleanup_error
                error_phase = "rollback"
            else:
                cleanup_failures.append((worker_name, "rollback", type(cleanup_error).__name__))
        finally:
            try:
                session.close()
            except BaseException as cleanup_error:
                if error is None:
                    error = cleanup_error
                    error_phase = "close"
                else:
                    cleanup_failures.append((worker_name, "close", type(cleanup_error).__name__))
        return error, error_phase, tuple(cleanup_failures)

    def drain_worker_results() -> None:
        while True:
            try:
                name, error, error_phase, cleanup_failures = worker_results.get_nowait()
            except Empty:
                return
            if name not in {"assignment", "promotion"}:
                secondary_failures.append(("unknown", "outcome", "UnknownOutcome"))
                continue
            if name not in started_workers:
                secondary_failures.append((name, "outcome", "OutcomeFromUnstartedWorker"))
                continue
            if name in outcomes:
                secondary_failures.append((name, "outcome", "DuplicateOutcome"))
                if error is not None:
                    secondary_failures.append(
                        (name, error_phase or "operation", type(error).__name__)
                    )
                secondary_failures.extend(cleanup_failures)
                continue
            outcomes[name] = (error, error_phase)
            secondary_failures.extend(cleanup_failures)

    def require_checkpoint(checkpoint: threading.Event, label: str) -> None:
        if checkpoint.wait(timeout=10):
            return
        drain_worker_results()
        for name in ("assignment", "promotion"):
            error, _error_phase = outcomes.get(name, (None, None))
            if error is not None:
                raise error
        raise AssertionError(f"{label} was not reached")

    def run_assignment(*, first: bool) -> None:
        session: Session | None = None
        error: BaseException | None = None
        error_phase: str | None = None
        cleanup_failures: tuple[cleanup_failure, ...] = ()
        try:
            session = session_factory()
            pid = int(session.scalar(text("SELECT pg_backend_pid()")))
            (first_pid if first else second_pid).append(pid)
            if not first:

                def observe(_conn, _cursor, statement, _parameters, _context, _many) -> None:
                    if "FOR UPDATE OF organizations" in statement:
                        second_lock_attempted.set()

                event.listen(session.connection(), "before_cursor_execute", observe)
            transaction_type = AssignmentCheckpointTransaction if first else TrackingTransaction
            transaction = transaction_type(session, lifecycles["first" if first else "second"])
            service = TenancyService(lambda: transaction, clock=lambda: NOW)
            service.put_workspace_member(
                Actor(OWNER, SESSION_ONE),
                ORG,
                WORKSPACE,
                MEMBER,
                WorkspaceRole.VIEWER,
            )
        except BaseException as worker_error:
            error = worker_error
            error_phase = "operation"
        finally:
            if session is not None:
                error, error_phase, cleanup_failures = close_worker_session(
                    "assignment", session, error, error_phase
                )
            record_result("assignment", error, error_phase, cleanup_failures)

    def run_promotion(*, first: bool) -> None:
        session: Session | None = None
        error: BaseException | None = None
        error_phase: str | None = None
        cleanup_failures: tuple[cleanup_failure, ...] = ()
        try:
            session = session_factory()
            pid = int(session.scalar(text("SELECT pg_backend_pid()")))
            (first_pid if first else second_pid).append(pid)
            if not first:

                def observe(_conn, _cursor, statement, _parameters, _context, _many) -> None:
                    if "FOR UPDATE OF organizations" in statement:
                        second_lock_attempted.set()

                event.listen(session.connection(), "before_cursor_execute", observe)
            transaction_type = PromotionCheckpointTransaction if first else TrackingTransaction
            transaction = transaction_type(session, lifecycles["first" if first else "second"])
            service = TenancyService(lambda: transaction, clock=lambda: NOW)
            service.change_organization_role(
                Actor(OWNER_TWO, SESSION_TWO), ORG, MEMBER, OrganizationRole.ADMIN
            )
        except BaseException as worker_error:
            error = worker_error
            error_phase = "operation"
        finally:
            if session is not None:
                error, error_phase, cleanup_failures = close_worker_session(
                    "promotion", session, error, error_phase
                )
            record_result("promotion", error, error_phase, cleanup_failures)

    try:
        with session_factory.begin() as session:
            session.add_all(
                [
                    _user(OWNER, "assignment-owner@example.com"),
                    _user(OWNER_TWO, "promotion-owner@example.com"),
                    _user(MEMBER, "promotion-target@example.com"),
                ]
            )
            session.add_all(
                [
                    UserSession(
                        session_id=session_id,
                        user_id=user_id,
                        token_digest=character * 64,
                        created_at=NOW,
                        expires_at=NOW + timedelta(days=1),
                    )
                    for session_id, user_id, character in (
                        (SESSION_ONE, OWNER, "5"),
                        (SESSION_TWO, OWNER_TWO, "6"),
                    )
                ]
            )
            session.add(
                Organization(
                    organization_id=ORG,
                    display_name="Promotion assignment race",
                    status=OrganizationStatus.ACTIVE,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            session.flush()
            session.add_all(
                [
                    OrganizationMembership(
                        organization_id=ORG,
                        user_id=user_id,
                        role=role,
                        created_at=NOW,
                    )
                    for user_id, role in (
                        (OWNER, OrganizationRole.OWNER),
                        (OWNER_TWO, OrganizationRole.OWNER),
                        (MEMBER, OrganizationRole.MEMBER),
                    )
                ]
            )
            session.add(
                Workspace(
                    workspace_id=WORKSPACE,
                    organization_id=ORG,
                    display_name="Race workspace",
                    normalized_name="race workspace",
                    status=WorkspaceStatus.ACTIVE,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            if linearization == "promotion-first":
                session.flush()
                session.add(
                    WorkspaceMembership(
                        organization_id=ORG,
                        workspace_id=WORKSPACE,
                        user_id=MEMBER,
                        role=WorkspaceRole.CONTRIBUTOR,
                        created_at=NOW,
                    )
                )

        if linearization == "assignment-first":
            first_name, first_target = "assignment", run_assignment
            second_name, second_target = "promotion", run_promotion
        else:
            first_name, first_target = "promotion", run_promotion
            second_name, second_target = "assignment", run_assignment
        first_thread = threading.Thread(
            name=f"{first_name}-worker", target=first_target, kwargs={"first": True}
        )
        first_thread.start()
        started_threads.append((first_name, first_thread))
        started_workers.add(first_name)
        require_checkpoint(first_mutation_ready, "first mutation checkpoint")
        assert len(first_pid) == 1
        assert first_pid[0] > 0
        second_thread = threading.Thread(
            name=f"{second_name}-worker", target=second_target, kwargs={"first": False}
        )
        second_thread.start()
        started_threads.append((second_name, second_thread))
        started_workers.add(second_name)
        require_checkpoint(second_lock_attempted, "second lock attempt")
        assert len(second_pid) == 1
        assert second_pid[0] > 0
        assert first_pid[0] != second_pid[0]
        blockers: list[int] = []
        with engine.connect() as observer:
            for _ in range(1_000):
                blockers = list(
                    observer.execute(
                        text("SELECT unnest(pg_blocking_pids(:pid))"),
                        {"pid": second_pid[0]},
                    ).scalars()
                )
                if blockers:
                    break
        assert first_pid[0] in blockers
        release_first.set()
    except BaseException as error:
        primary_error = error
    finally:
        try:
            release_first.set()
        except BaseException as cleanup_error:
            secondary_failures.append(("main", "release_event", type(cleanup_error).__name__))
        for worker_name, thread in started_threads:
            try:
                thread.join(timeout=10)
            except BaseException as cleanup_error:
                secondary_failures.append((worker_name, "final_join", type(cleanup_error).__name__))
            try:
                thread_alive = thread.is_alive()
            except BaseException as cleanup_error:
                secondary_failures.append(
                    (worker_name, "alive_check", type(cleanup_error).__name__)
                )
            else:
                if thread_alive:
                    secondary_failures.append((worker_name, "final_join", "ThreadStillAlive"))
        try:
            drain_worker_results()
        except BaseException as cleanup_error:
            secondary_failures.append(("main", "queue_drain", type(cleanup_error).__name__))
        for worker_name in ("assignment", "promotion"):
            if worker_name in started_workers and worker_name not in outcomes:
                secondary_failures.append((worker_name, "outcome", "MissingOutcome"))
        try:
            engine.dispose()
        except BaseException as cleanup_error:
            secondary_failures.append(("main", "engine_dispose", type(cleanup_error).__name__))

    assignment_error, assignment_phase = outcomes.get("assignment", (None, None))
    promotion_error, promotion_phase = outcomes.get("promotion", (None, None))
    expected_assignment_conflict = (
        linearization == "promotion-first"
        and isinstance(assignment_error, ResourceConflictError)
        and str(assignment_error) == "resource conflict"
    )
    worker_errors: list[tuple[str, BaseException, str | None]] = []
    if assignment_error is not None and not expected_assignment_conflict:
        worker_errors.append(("assignment", assignment_error, assignment_phase))
    if promotion_error is not None:
        worker_errors.append(("promotion", promotion_error, promotion_phase))

    if primary_error is not None:
        for worker_name, error, error_phase in worker_errors:
            if error is not primary_error:
                secondary_failures.append(
                    (worker_name, error_phase or "operation", type(error).__name__)
                )
        for worker_name, phase, error_type in secondary_failures:
            primary_error.add_note(
                f"secondary failure: worker={worker_name}; phase={phase}; error_type={error_type}"
            )
        raise primary_error

    if worker_errors:
        _worker_name, selected_error, _error_phase = worker_errors[0]
        for worker_name, error, error_phase in worker_errors[1:]:
            secondary_failures.append(
                (worker_name, error_phase or "operation", type(error).__name__)
            )
        for worker_name, phase, error_type in secondary_failures:
            selected_error.add_note(
                f"secondary failure: worker={worker_name}; phase={phase}; error_type={error_type}"
            )
        raise selected_error

    if secondary_failures:
        structural_error = AssertionError("worker cleanup or outcome validation failed")
        for worker_name, phase, error_type in secondary_failures:
            structural_error.add_note(
                f"secondary failure: worker={worker_name}; phase={phase}; error_type={error_type}"
            )
        raise structural_error

    assert set(outcomes) == {"assignment", "promotion"}
    assert promotion_error is None
    if linearization == "assignment-first":
        assert assignment_error is None
        assert lifecycles == {
            "first": ["commit", "close"],
            "second": ["commit", "close"],
        }
    else:
        assert expected_assignment_conflict
        assert lifecycles == {
            "first": ["commit", "close"],
            "second": ["rollback", "close"],
        }
    try:
        with session_factory() as verification:
            membership = verification.get(OrganizationMembership, (ORG, MEMBER))
            assert membership is not None
            assert membership.role is OrganizationRole.ADMIN
            assert verification.get(WorkspaceMembership, (WORKSPACE, MEMBER)) is None
    except BaseException as error:
        primary_error = error
    finally:
        try:
            engine.dispose()
        except BaseException as cleanup_error:
            secondary_failures.append(
                ("main", "verification_dispose", type(cleanup_error).__name__)
            )
    if primary_error is not None:
        for worker_name, phase, error_type in secondary_failures:
            primary_error.add_note(
                f"secondary failure: worker={worker_name}; phase={phase}; error_type={error_type}"
            )
        raise primary_error
    if secondary_failures:
        structural_error = AssertionError("verification cleanup failed")
        for worker_name, phase, error_type in secondary_failures:
            structural_error.add_note(
                f"secondary failure: worker={worker_name}; phase={phase}; error_type={error_type}"
            )
        raise structural_error
