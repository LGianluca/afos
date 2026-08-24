import type { UUID } from "./api/auth.types";
import type { DocumentStatus } from "./api/intake.types";
import type { ProjectStatus } from "./api/projects.types";
import type { DossierStatus } from "./api/intake.types";
import type { TenantStatus } from "./api/tenancy.types";

/** React-facing models deliberately omit transport-only ownership fields. */
export interface OrganizationView {
  id: UUID;
  name: string;
  status: TenantStatus;
  updatedAt: string;
}

export interface WorkspaceView {
  id: UUID;
  organizationId: UUID;
  name: string;
  status: TenantStatus;
  updatedAt: string;
}

export interface ProjectView {
  id: UUID;
  organizationId: UUID;
  workspaceId: UUID;
  name: string;
  status: ProjectStatus;
  updatedAt: string;
}

export interface DossierView {
  id: UUID;
  projectId: UUID;
  name: string;
  status: DossierStatus;
  updatedAt: string;
}

export interface DocumentMetadataView {
  id: UUID;
  dossierId: UUID;
  name: string;
  mediaType: string;
  byteSize: number;
  status: DocumentStatus;
  updatedAt: string;
}
