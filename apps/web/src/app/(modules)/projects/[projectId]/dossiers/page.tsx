import Link from "next/link";
import { serverAfosApi } from "@/lib/data/serverAfosApi";
import { resolveServerTenantContext } from "@/lib/data/serverTenantContext";
import { listAllPages } from "@/lib/data/tenantContext";
import { toDossierView } from "@/lib/adapters/intake.adapter";
export default async function DossiersPage({params}:{params:Promise<{projectId:string}>}) { const {projectId}=await params; const tenant=await resolveServerTenantContext(); if(tenant.kind!=="ready") return null; const o=tenant.organization.organization_id,w=tenant.workspace.workspace_id; const dossiers=await listAllPages(cursor=>serverAfosApi.intake.listDossiers(o,w,projectId,cursor)); return <section id="main-content"><h1>Dossier</h1><form action={`/projects/${projectId}/dossiers/new`}><button>Crea dossier</button></form><ul>{dossiers.map(toDossierView).map(d=><li key={d.id}><Link href={`/projects/${projectId}/dossiers/${d.id}`}>{d.name} · {d.status}</Link></li>)}</ul></section>; }
