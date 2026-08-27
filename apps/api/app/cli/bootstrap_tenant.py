"""Create the explicit first AFOS tenant atomically and idempotently."""

from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from app.core.display_name import normalize_display_name
from app.core.identity import normalize_email
from app.core.security import hash_password, verify_password
from app.db.config import database_url_from_env
from app.db.models.password_credential import PasswordCredential
from app.db.models.tenancy import (
    Organization,
    OrganizationMembership,
    OrganizationRole,
    OrganizationStatus,
    Workspace,
    WorkspaceMembership,
    WorkspaceRole,
    WorkspaceStatus,
)
from app.db.models.user import User, UserStatus
from app.db.session import acquire_session, create_engine_from_url, create_session_factory
from app.services.tenancy import normalize_workspace_name

_ERROR = "tenant bootstrap failed"
_REQUIRED = (
    "AFOS_BOOTSTRAP_ADMIN_EMAIL",
    "AFOS_BOOTSTRAP_ADMIN_DISPLAY_NAME",
    "AFOS_BOOTSTRAP_ADMIN_PASSWORD_FILE",
    "AFOS_BOOTSTRAP_ORGANIZATION_NAME",
    "AFOS_BOOTSTRAP_WORKSPACE_NAME",
)


def _required(name: str) -> str:
    value = os.environ.get(name)
    if type(value) is not str or not value or len(value) > 1024:
        raise ValueError("bootstrap configuration is incomplete")
    return value


def _password(path_name: str) -> str:
    path = Path(path_name)
    value = path.read_text(encoding="utf-8").rstrip("\r\n")
    if not value:
        raise ValueError("bootstrap password is empty")
    return value


def _verify_existing(
    session,
    email: str,
    display_name: str,
    organization_name: str,
    workspace_name: str,
    password: str,
) -> dict[str, str]:
    user = session.scalar(select(User).where(User.email_normalized == email))
    if user is None or user.status is not UserStatus.ACTIVE:
        raise ValueError("bootstrap configuration differs from existing state")
    if user.display_name != display_name:
        raise ValueError("bootstrap configuration differs from existing state")
    credential = session.scalar(
        select(PasswordCredential).where(PasswordCredential.user_id == user.user_id)
    )
    if credential is None or not verify_password(password, credential.password_hash):
        raise ValueError("bootstrap configuration differs from existing state")
    membership = session.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == user.user_id,
            OrganizationMembership.role == OrganizationRole.OWNER,
        )
    )
    if membership is None:
        raise ValueError("bootstrap configuration differs from existing state")
    organization = session.scalar(
        select(Organization).where(Organization.organization_id == membership.organization_id)
    )
    workspace = session.scalar(
        select(Workspace).where(
            Workspace.organization_id == membership.organization_id,
            Workspace.normalized_name == normalize_workspace_name(workspace_name)[1],
        )
    )
    if organization is None or organization.display_name != organization_name or workspace is None:
        raise ValueError("bootstrap configuration differs from existing state")
    return {
        "admin_user_id": str(user.user_id),
        "organization_id": str(organization.organization_id),
        "workspace_id": str(workspace.workspace_id),
        "status": "already_initialized",
    }


def _bootstrap(
    session,
    email: str,
    display_name: str,
    organization_name: str,
    workspace_name: str,
    password: str,
) -> dict[str, str]:
    existing = session.scalar(select(User).where(User.email_normalized == email))
    if existing is not None:
        return _verify_existing(
            session, email, display_name, organization_name, workspace_name, password
        )
    if session.scalar(select(User).limit(1)) is not None:
        raise ValueError("bootstrap configuration differs from existing state")
    now = datetime.now(UTC)
    user = User(
        user_id=uuid4(),
        email_normalized=email,
        display_name=display_name,
        status=UserStatus.ACTIVE,
        created_at=now,
        updated_at=now,
    )
    user.password_credential = PasswordCredential(password_hash=hash_password(password))
    organization = Organization(
        organization_id=uuid4(),
        display_name=organization_name,
        status=OrganizationStatus.ACTIVE,
        created_at=now,
        updated_at=now,
    )
    workspace_display, workspace_normalized = normalize_workspace_name(workspace_name)
    workspace = Workspace(
        workspace_id=uuid4(),
        organization_id=organization.organization_id,
        display_name=workspace_display,
        normalized_name=workspace_normalized,
        status=WorkspaceStatus.ACTIVE,
        created_at=now,
        updated_at=now,
    )

    session.add_all((user, organization))
    session.flush()

    session.add(workspace)
    session.flush()

    session.add(
        OrganizationMembership(
            organization_id=organization.organization_id,
            user_id=user.user_id,
            role=OrganizationRole.OWNER,
            created_at=now,
        )
    )
    session.add(
        WorkspaceMembership(
            organization_id=organization.organization_id,
            workspace_id=workspace.workspace_id,
            user_id=user.user_id,
            role=WorkspaceRole.MANAGER,
            created_at=now,
        )
    )
    session.flush()
    return {
        "admin_user_id": str(user.user_id),
        "organization_id": str(organization.organization_id),
        "workspace_id": str(workspace.workspace_id),
        "status": "initialized",
    }


def main() -> int:
    try:
        values = {name: _required(name) for name in _REQUIRED}
        email = normalize_email(values["AFOS_BOOTSTRAP_ADMIN_EMAIL"])
        display_name = normalize_display_name(values["AFOS_BOOTSTRAP_ADMIN_DISPLAY_NAME"])
        organization_name = normalize_display_name(values["AFOS_BOOTSTRAP_ORGANIZATION_NAME"])
        workspace_name = values["AFOS_BOOTSTRAP_WORKSPACE_NAME"]
        password = _password(values["AFOS_BOOTSTRAP_ADMIN_PASSWORD_FILE"])
        factory = create_session_factory(create_engine_from_url(database_url_from_env()))
        with acquire_session(factory) as session:
            payload = _bootstrap(
                session, email, display_name, organization_name, workspace_name, password
            )
            session.commit()
        sys.stdout.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")
        return 0
    except Exception:
        sys.stderr.write(f"{_ERROR}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
