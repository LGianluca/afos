import type { ISODateTime, UUID } from "./auth.types";

export type OrganizationRole = "OWNER" | "ADMIN" | "MEMBER";
export type WorkspaceRole = "MANAGER" | "CONTRIBUTOR" | "VIEWER";
export type TenantStatus = "ACTIVE" | "DISABLED";

export interface CreateOrganizationRequest {
  display_name: string;
}

export interface AddOrganizationMemberRequest {
  user_id: UUID;
  role: OrganizationRole;
}

export interface ChangeOrganizationRoleRequest {
  role: OrganizationRole;
}

export interface OrganizationRead {
  organization_id: UUID;
  display_name: string;
  status: TenantStatus;
  created_at: ISODateTime;
  updated_at: ISODateTime;
}

export interface OrganizationMembershipRead {
  organization_id: UUID;
  user_id: UUID;
  role: OrganizationRole;
  created_at: ISODateTime;
}

export interface CreateWorkspaceRequest {
  display_name: string;
}

export interface PutWorkspaceMemberRequest {
  role: WorkspaceRole;
}

export interface WorkspaceRead {
  workspace_id: UUID;
  organization_id: UUID;
  display_name: string;
  status: TenantStatus;
  created_at: ISODateTime;
  updated_at: ISODateTime;
}

export interface WorkspaceMembershipRead {
  organization_id: UUID;
  workspace_id: UUID;
  user_id: UUID;
  role: WorkspaceRole;
  created_at: ISODateTime;
}

export interface CursorPage<T> {
  items: T[];
  next_cursor: UUID | null;
}

export type OrganizationList = CursorPage<OrganizationRead>;
export type OrganizationMembershipList = CursorPage<OrganizationMembershipRead>;
export type WorkspaceList = CursorPage<WorkspaceRead>;
export type WorkspaceMembershipList = CursorPage<WorkspaceMembershipRead>;
