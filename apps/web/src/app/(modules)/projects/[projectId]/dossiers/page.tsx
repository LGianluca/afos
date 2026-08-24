import Link from "next/link";
import { serverAfosApi } from "@/lib/data/serverAfosApi";
import { resolveServerTenantContext } from "@/lib/data/serverTenantContext";
import { listAllPages } from "@/lib/data/tenantContext";
import { toDossierView } from "@/lib/adapters/intake.adapter";

export default async function DossiersPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  const tenant = await resolveServerTenantContext();
  if (tenant.kind !== "ready") return null;
  const organizationId = tenant.organization.organization_id;
  const workspaceId = tenant.workspace.workspace_id;
  const dossiers = (
    await listAllPages((cursor) =>
      serverAfosApi.intake.listDossiers(
        organizationId,
        workspaceId,
        projectId,
        cursor,
      ),
    )
  ).map(toDossierView);

  return (
    <section id="main-content">
      <h1>Dossier</h1>
      <Link href={`/projects/${projectId}/dossiers/new`}>Crea dossier</Link>
      {dossiers.length ? (
        <ul>
          {dossiers.map((dossier) => (
            <li key={dossier.id}>
              <Link href={`/projects/${projectId}/dossiers/${dossier.id}`}>
                {dossier.name} · {dossier.status}
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <p role="status">Non sono presenti dossier per questo progetto.</p>
      )}
    </section>
  );
}
