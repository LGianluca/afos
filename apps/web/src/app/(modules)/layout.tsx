import type { ReactNode } from "react";
import { redirect } from "next/navigation";
import { ModulesShell } from "@/lib/components/modulesShell/modulesShell";
import { TenantOnboarding } from "@/lib/components/tenantOnboarding/tenantOnboarding";
import { resolveServerTenantContext } from "@/lib/data/serverTenantContext";
import { loadServerProjects } from "@/lib/data/serverProjects";
import { AfosHttpError } from "@/lib/api/afosApiClient";
import { AfosServerConfigurationError } from "@/lib/data/serverAfosConfig";
import type { TenantContext } from "@/lib/data/tenantContext";

type ModulesLayoutProps = { children: ReactNode };

function UnavailableShell() {
  return (
    <main id="main-content" role="alert">
      <h1>Servizio temporaneamente non disponibile</h1>
      <p>La configurazione o il servizio AFOS non sono disponibili. Riprova più tardi.</p>
    </main>
  );
}

export default async function ModulesLayout({ children }: ModulesLayoutProps) {
  let tenant: TenantContext;
  try {
    tenant = await resolveServerTenantContext();
  } catch (error) {
    if (error instanceof AfosHttpError && error.status === 401) redirect("/landing");
    if (
      error instanceof AfosServerConfigurationError ||
      (error instanceof AfosHttpError && error.status === 503) ||
      error instanceof TypeError
    ) {
      return <UnavailableShell />;
    }
    throw error;
  }
  const projects =
    tenant.kind === "ready"
      ? await loadServerProjects(
          tenant.organization.organization_id,
          tenant.workspace.workspace_id,
        )
      : [];
  if (tenant.kind !== "ready") {
    return (
      <ModulesShell projects={projects}>
        <TenantOnboarding tenant={tenant} />
      </ModulesShell>
    );
  }
  return <ModulesShell projects={projects}>{children}</ModulesShell>;
}
