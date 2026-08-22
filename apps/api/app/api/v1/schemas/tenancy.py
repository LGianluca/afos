"""Strict HTTP v1 schemas for organizations, workspaces, and membership RBAC."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.models.pre_eligibility import ApplicationModel


class OrganizationRoleValue(StrEnum):
    OWNER = "OWNER"
    ADMIN = "ADMIN"
    MEMBER = "MEMBER"


class WorkspaceRoleValue(StrEnum):
    MANAGER = "MANAGER"
    CONTRIBUTOR = "CONTRIBUTOR"
    VIEWER = "VIEWER"


class CreateOrganizationRequest(ApplicationModel):
    display_name: str = Field(min_length=1, max_length=200)


class AddOrganizationMemberRequest(ApplicationModel):
    user_id: UUID
    role: OrganizationRoleValue


class ChangeOrganizationRoleRequest(ApplicationModel):
    role: OrganizationRoleValue


class CreateWorkspaceRequest(ApplicationModel):
    display_name: str = Field(min_length=1, max_length=200)


class PutWorkspaceMemberRequest(ApplicationModel):
    role: WorkspaceRoleValue


class OrganizationRead(ApplicationModel):
    organization_id: UUID
    display_name: str = Field(min_length=1, max_length=200)
    status: Literal["ACTIVE", "DISABLED"]
    created_at: datetime
    updated_at: datetime


class OrganizationMembershipRead(ApplicationModel):
    organization_id: UUID
    user_id: UUID
    role: OrganizationRoleValue
    created_at: datetime


class WorkspaceRead(ApplicationModel):
    workspace_id: UUID
    organization_id: UUID
    display_name: str = Field(min_length=1, max_length=200)
    status: Literal["ACTIVE", "DISABLED"]
    created_at: datetime
    updated_at: datetime


class WorkspaceMembershipRead(ApplicationModel):
    organization_id: UUID
    workspace_id: UUID
    user_id: UUID
    role: WorkspaceRoleValue
    created_at: datetime


class OrganizationList(ApplicationModel):
    items: tuple[OrganizationRead, ...]
    next_cursor: UUID | None = None


class OrganizationMembershipList(ApplicationModel):
    items: tuple[OrganizationMembershipRead, ...]
    next_cursor: UUID | None = None


class WorkspaceList(ApplicationModel):
    items: tuple[WorkspaceRead, ...]
    next_cursor: UUID | None = None


class WorkspaceMembershipList(ApplicationModel):
    items: tuple[WorkspaceMembershipRead, ...]
    next_cursor: UUID | None = None


__all__ = [
    "AddOrganizationMemberRequest",
    "ChangeOrganizationRoleRequest",
    "CreateOrganizationRequest",
    "CreateWorkspaceRequest",
    "OrganizationList",
    "OrganizationMembershipList",
    "OrganizationMembershipRead",
    "OrganizationRead",
    "OrganizationRoleValue",
    "PutWorkspaceMemberRequest",
    "WorkspaceList",
    "WorkspaceMembershipList",
    "WorkspaceMembershipRead",
    "WorkspaceRead",
    "WorkspaceRoleValue",
]
