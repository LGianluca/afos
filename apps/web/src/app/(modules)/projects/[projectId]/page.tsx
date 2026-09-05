import { ConversationList } from "@/lib/components/conversationWorkspace/conversationWorkspace";
import { toProjectView } from "@/lib/adapters/projects.adapter";
import { ProjectDetail } from "@/lib/components/projectDetail/projectDetail";
import { serverAfosApi } from "@/lib/data/serverAfosApi";
import { resolveServerTenantContext } from "@/lib/data/serverTenantContext";
import { notFound } from "next/navigation";

export default async function ProjectPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  const tenant = await resolveServerTenantContext();
  if (tenant.kind !== "ready") notFound();
  const project = await serverAfosApi.projects.read(
    tenant.organization.organization_id,
    tenant.workspace.workspace_id,
    projectId,
  );
  const conversations = await serverAfosApi.conversations.list(tenant.organization.organization_id, tenant.workspace.workspace_id, projectId);
  return (
    <>
    <ProjectDetail
      organizationId={tenant.organization.organization_id}
      workspaceId={tenant.workspace.workspace_id}
      project={toProjectView(project)}
    />
    <ConversationList organizationId={tenant.organization.organization_id} workspaceId={tenant.workspace.workspace_id} projectId={projectId} initial={conversations} />
    </>
  );
}
