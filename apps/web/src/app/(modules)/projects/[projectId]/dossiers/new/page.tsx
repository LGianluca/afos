import { notFound } from "next/navigation";
import { NewDossier } from "@/lib/components/dossierWorkspace/newDossier";
import { resolveServerTenantContext } from "@/lib/data/serverTenantContext";
export default async function NewDossierPage({params}:{params:Promise<{projectId:string}>}){const {projectId}=await params;const t=await resolveServerTenantContext();if(t.kind!=="ready")notFound();return <NewDossier o={t.organization.organization_id} w={t.workspace.workspace_id} p={projectId}/>}
