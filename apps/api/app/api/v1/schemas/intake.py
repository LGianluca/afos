"""Strict version 1 schemas for governed Dossier and Document metadata intake."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import Field

from app.models.pre_eligibility import ApplicationModel

DisplayName = Annotated[str, Field(min_length=1, max_length=200)]


class DossierStatusValue(StrEnum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class DocumentStatusValue(StrEnum):
    UPLOADING = "UPLOADING"
    AVAILABLE = "AVAILABLE"
    QUARANTINED = "QUARANTINED"
    FAILED = "FAILED"
    ARCHIVED = "ARCHIVED"


class CreateDossierRequest(ApplicationModel):
    display_name: DisplayName


class UpdateDossierRequest(ApplicationModel):
    display_name: DisplayName


class InitializeDocumentUploadRequest(ApplicationModel):
    display_name: DisplayName
    media_type: Annotated[str, Field(min_length=3, max_length=255)]
    byte_size: Annotated[int, Field(ge=0, le=9_223_372_036_854_775_807)]
    sha256_digest: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class DocumentUploadRead(ApplicationModel):
    document: "DocumentRead"
    upload_url: str
    upload_method: str
    upload_headers: dict[str, str]
    upload_expires_at: datetime


class DocumentDownloadRead(ApplicationModel):
    document: "DocumentRead"
    download_url: str
    download_expires_at: datetime


class DossierRead(ApplicationModel):
    dossier_id: UUID
    organization_id: UUID
    workspace_id: UUID
    project_id: UUID
    display_name: str
    status: DossierStatusValue
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime


class DossierList(ApplicationModel):
    items: tuple[DossierRead, ...]
    next_cursor: UUID | None


class DocumentRead(ApplicationModel):
    document_id: UUID
    organization_id: UUID
    workspace_id: UUID
    project_id: UUID
    dossier_id: UUID
    display_name: str
    media_type: str
    byte_size: int
    sha256_digest: str
    status: DocumentStatusValue
    revision: int
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime


class DocumentList(ApplicationModel):
    items: tuple[DocumentRead, ...]
    next_cursor: UUID | None
