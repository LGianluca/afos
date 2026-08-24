import type { ProjectRead } from "@/lib/types/api/projects.types";
import type { ProjectView } from "@/lib/types/viewModels.types";

export function toProjectView(value: ProjectRead): ProjectView {
  return {
    id: value.project_id,
    organizationId: value.organization_id,
    workspaceId: value.workspace_id,
    name: value.display_name,
    status: value.status,
    updatedAt: value.updated_at,
  };
}
