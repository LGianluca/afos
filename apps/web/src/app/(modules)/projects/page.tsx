import { toProjectView } from "@/lib/adapters/projects.adapter";
import { ProjectsWorkspace } from "@/lib/components/projectsWorkspace/projectsWorkspace";
import { serverAfosApi } from "@/lib/data/serverAfosApi";
import { resolveServerTenantContext } from "@/lib/data/serverTenantContext";
import { listAllPages } from "@/lib/data/tenantContext";

export default async function ProjectsPage() {
  const tenant = await resolveServerTenantContext();
  if (tenant.kind !== "ready") return null;
  const projects = await listAllPages((cursor) =>
    serverAfosApi.projects.list(
      tenant.organization.organization_id,
      tenant.workspace.workspace_id,
      cursor,
    ),
  );
  return (
    <ProjectsWorkspace
      organizationId={tenant.organization.organization_id}
      workspaceId={tenant.workspace.workspace_id}
      initialProjects={projects.map(toProjectView)}
    />
  );
}
