"""Strict, version-owned HTTP v1 schemas for Project."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import Field

from app.models.pre_eligibility import ApplicationModel


class ProjectStatusValue(StrEnum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class CreateProjectRequest(ApplicationModel):
    display_name: str = Field(min_length=1, max_length=200)


class UpdateProjectRequest(ApplicationModel):
    display_name: str = Field(min_length=1, max_length=200)


class ProjectRead(ApplicationModel):
    project_id: UUID
    organization_id: UUID
    workspace_id: UUID
    display_name: str = Field(min_length=1, max_length=200)
    status: ProjectStatusValue
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime


class ProjectList(ApplicationModel):
    items: tuple[ProjectRead, ...]
    next_cursor: UUID | None = None


__all__ = [
    "CreateProjectRequest",
    "ProjectList",
    "ProjectRead",
    "ProjectStatusValue",
    "UpdateProjectRequest",
]
