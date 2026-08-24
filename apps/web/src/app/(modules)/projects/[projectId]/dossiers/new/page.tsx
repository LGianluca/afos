import { notFound } from "next/navigation";
import { NewDossier } from "@/lib/components/dossierWorkspace/newDossier";
import { resolveServerTenantContext } from "@/lib/data/serverTenantContext";

export default async function NewDossierPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  const tenant = await resolveServerTenantContext();
  if (tenant.kind !== "ready") notFound();
  return (
    <NewDossier
      o={tenant.organization.organization_id}
      w={tenant.workspace.workspace_id}
      p={projectId}
    />
  );
}
