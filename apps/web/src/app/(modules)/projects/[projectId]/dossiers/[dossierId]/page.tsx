import { toDocumentMetadataView, toDossierView } from "@/lib/adapters/intake.adapter";
import { DossierWorkspace } from "@/lib/components/dossierWorkspace/dossierWorkspace";
import { serverAfosApi } from "@/lib/data/serverAfosApi";
import { resolveServerTenantContext } from "@/lib/data/serverTenantContext";
import { listAllPages } from "@/lib/data/tenantContext";
import { notFound } from "next/navigation";
export default async function DossierPage({params}:{params:Promise<{projectId:string;dossierId:string}>}) { const {projectId,dossierId}=await params; const tenant=await resolveServerTenantContext(); if(tenant.kind!=="ready") notFound(); const o=tenant.organization.organization_id,w=tenant.workspace.workspace_id; const [dossier,documents]=await Promise.all([serverAfosApi.intake.readDossier(o,w,projectId,dossierId),listAllPages(cursor=>serverAfosApi.intake.listDocuments(o,w,projectId,dossierId,cursor))]); return <DossierWorkspace o={o} w={w} p={projectId} dossier={toDossierView(dossier)} documents={documents.map(toDocumentMetadataView)}/>; }
