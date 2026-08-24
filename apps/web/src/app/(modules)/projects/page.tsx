import { ProjectsWorkspace } from "@/lib/components/projectsWorkspace/projectsWorkspace";
import { resolveServerTenantContext } from "@/lib/data/serverTenantContext";
import { loadServerProjects } from "@/lib/data/serverProjects";

export default async function ProjectsPage() {
  const tenant = await resolveServerTenantContext();
  if (tenant.kind !== "ready") return null;
  const projects = await loadServerProjects(
    tenant.organization.organization_id,
    tenant.workspace.workspace_id,
  );
  return (
    <ProjectsWorkspace
      organizationId={tenant.organization.organization_id}
      workspaceId={tenant.workspace.workspace_id}
      initialProjects={projects}
    />
  );
}
