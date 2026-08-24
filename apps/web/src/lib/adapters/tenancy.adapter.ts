import type {
  OrganizationRead,
  WorkspaceRead,
} from "@/lib/types/api/tenancy.types";
import type {
  OrganizationView,
  WorkspaceView,
} from "@/lib/types/viewModels.types";

export function toOrganizationView(value: OrganizationRead): OrganizationView {
  return {
    id: value.organization_id,
    name: value.display_name,
    status: value.status,
    updatedAt: value.updated_at,
  };
}

export function toWorkspaceView(value: WorkspaceRead): WorkspaceView {
  return {
    id: value.workspace_id,
    organizationId: value.organization_id,
    name: value.display_name,
    status: value.status,
    updatedAt: value.updated_at,
  };
}
