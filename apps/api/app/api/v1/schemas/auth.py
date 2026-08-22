"""Strict HTTP v1 authentication request and response contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.models.pre_eligibility import ApplicationModel


class RegistrationRequest(ApplicationModel):
    email: str = Field(min_length=1, max_length=320, repr=False)
    display_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=12, max_length=256, repr=False)


class LoginRequest(ApplicationModel):
    email: str = Field(min_length=1, max_length=320, repr=False)
    password: str = Field(min_length=1, max_length=256, repr=False)


class UserRead(ApplicationModel):
    user_id: UUID
    email: str = Field(min_length=1, max_length=320, repr=False)
    display_name: str = Field(min_length=1, max_length=200)
    status: Literal["ACTIVE", "DISABLED"]
    created_at: datetime
    updated_at: datetime


class LoginResponse(ApplicationModel):
    user: UserRead


__all__ = ["LoginRequest", "LoginResponse", "RegistrationRequest", "UserRead"]
