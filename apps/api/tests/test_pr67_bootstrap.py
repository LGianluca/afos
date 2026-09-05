from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

from app.cli.bootstrap_tenant import _bootstrap
from app.db.models.tenancy import (
    OrganizationMembership,
    OrganizationRole,
    Workspace,
    WorkspaceMembership,
)
from app.db.models.user import UserStatus

USER_ID = UUID("11111111-1111-4111-8111-111111111111")
ORG_ID = UUID("22222222-2222-4222-8222-222222222222")
WORKSPACE_ID = UUID("33333333-3333-4333-8333-333333333333")


def test_tenant_bootstrap_creates_one_atomic_graph_and_accepts_rerun(monkeypatch) -> None:
    monkeypatch.setattr("app.cli.bootstrap_tenant.verify_password", lambda password, encoded: True)
    session = MagicMock()
    existing_user = SimpleNamespace(
        user_id=USER_ID, display_name="Initial Administrator", status=UserStatus.ACTIVE
    )
    existing_membership = SimpleNamespace(
        organization_id=ORG_ID, user_id=USER_ID, role=OrganizationRole.OWNER
    )
    existing_organization = SimpleNamespace(organization_id=ORG_ID, display_name="AFOS")
    existing_workspace = SimpleNamespace(workspace_id=WORKSPACE_ID)
    existing_credential = SimpleNamespace(password_hash="$argon2id$test")
    session.scalar.side_effect = [
        None,
        None,
        existing_user,
        existing_user,
        existing_credential,
        existing_membership,
        existing_organization,
        existing_workspace,
    ]

    first = _bootstrap(
        session,
        "admin@example.com",
        "Initial Administrator",
        "AFOS",
        "Initial Workspace",
        "not-a-real-password-used-by-test",
    )
    second = _bootstrap(
        session,
        "admin@example.com",
        "Initial Administrator",
        "AFOS",
        "Initial Workspace",
        "not-a-real-password-used-by-test",
    )

    assert first["status"] == "initialized"
    assert second == {
        "admin_user_id": str(USER_ID),
        "organization_id": str(ORG_ID),
        "workspace_id": str(WORKSPACE_ID),
        "status": "already_initialized",
    }
    session.add_all.assert_called_once()
    assert [type(item.args[0]) for item in session.add.call_args_list] == [
        Workspace, OrganizationMembership, WorkspaceMembership,
    ]
    assert session.flush.call_count == 3
    session.commit.assert_not_called()


def test_tenant_bootstrap_rejects_changed_existing_identity() -> None:
    session = MagicMock()
    session.scalar.side_effect = [
        SimpleNamespace(user_id=USER_ID, display_name="Different", status=UserStatus.ACTIVE),
        SimpleNamespace(user_id=USER_ID, display_name="Different", status=UserStatus.ACTIVE),
    ]

    try:
        _bootstrap(
            session,
            "admin@example.com",
            "Initial Administrator",
            "AFOS",
            "Initial Workspace",
            "ignored-on-rerun",
        )
    except ValueError as error:
        assert str(error) == "bootstrap configuration differs from existing state"
    else:
        raise AssertionError("changed bootstrap configuration was accepted")
