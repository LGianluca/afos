import type { ISODateTime, UUID } from "./auth.types";
import type { CursorPage } from "./tenancy.types";

export type ProjectStatus = "ACTIVE" | "ARCHIVED";

export interface CreateProjectRequest {
  display_name: string;
}

export interface UpdateProjectRequest {
  display_name: string;
}

export interface ProjectRead {
  project_id: UUID;
  organization_id: UUID;
  workspace_id: UUID;
  display_name: string;
  status: ProjectStatus;
  created_by_user_id: UUID;
  created_at: ISODateTime;
  updated_at: ISODateTime;
}

export type ProjectList = CursorPage<ProjectRead>;
