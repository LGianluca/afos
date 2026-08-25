import {
  toDocumentMetadataView,
  toDossierView,
} from "@/lib/adapters/intake.adapter";
import { DossierWorkspace } from "@/lib/components/dossierWorkspace/dossierWorkspace";
import { serverAfosApi } from "@/lib/data/serverAfosApi";
import { resolveServerTenantContext } from "@/lib/data/serverTenantContext";
import { listAllPages } from "@/lib/data/tenantContext";
import { notFound } from "next/navigation";
import { AfosHttpError } from "@/lib/api/afosApiClient";

export default async function DossierPage({
  params,
}: {
  params: Promise<{ projectId: string; dossierId: string }>;
}) {
  const { projectId, dossierId } = await params;
  const tenant = await resolveServerTenantContext();
  if (tenant.kind !== "ready") notFound();
  const organizationId = tenant.organization.organization_id;
  const workspaceId = tenant.workspace.workspace_id;
  const [dossier, documents, governedForm] = await Promise.all([
    serverAfosApi.intake.readDossier(
      organizationId,
      workspaceId,
      projectId,
      dossierId,
    ),
    listAllPages((cursor) =>
      serverAfosApi.intake.listDocuments(
        organizationId,
        workspaceId,
        projectId,
        dossierId,
        cursor,
      ),
    ),
    serverAfosApi.governedEvaluation.readForm(organizationId, workspaceId, projectId, dossierId)
      .catch((error: unknown) => error instanceof AfosHttpError ? { status: error.status } : { status: 503 }),
  ]);
  return (
    <DossierWorkspace
      o={organizationId}
      w={workspaceId}
      p={projectId}
      dossier={toDossierView(dossier)}
      documents={documents.map(toDocumentMetadataView)}
      governedForm={"status" in governedForm ? undefined : governedForm}
      governedFormStatus={"status" in governedForm ? governedForm.status : undefined}
    />
  );
}
