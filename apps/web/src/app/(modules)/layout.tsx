import type { ReactNode } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { getAfosRepository } from "@/lib/data";
import { ModulesShell } from "@/lib/components/modulesShell/modulesShell";
import { TenantOnboarding } from "@/lib/components/tenantOnboarding/tenantOnboarding";
import { resolveServerTenantContext } from "@/lib/data/serverTenantContext";
import { serverAfosApi } from "@/lib/data/serverAfosApi";
import { toProjectView } from "@/lib/adapters/projects.adapter";
import { listAllPages } from "@/lib/data/tenantContext";

type ModulesLayoutProps = { children: ReactNode };

function upstreamBaseUrl() {
  const configured = process.env.AFOS_API_BASE_URL?.trim();
  if (!configured) return null;
  try {
    const url = new URL(configured.endsWith("/") ? configured : `${configured}/`);
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.username ||
      url.password ||
      url.search ||
      url.hash
    ) {
      return null;
    }
    return url;
  } catch {
    return null;
  }
}

async function hasValidSession() {
  const session = (await cookies()).get("afos_session")?.value;
  const baseUrl = upstreamBaseUrl();
  if (!session) return false;
  if (!baseUrl) return true;
  try {
    const response = await fetch(new URL("v1/auth/me", baseUrl), {
      headers: {
        Accept: "application/json",
        Cookie: `afos_session=${encodeURIComponent(session)}`,
      },
      cache: "no-store",
    });
    return response.status === 200;
  } catch {
    return false;
  }
}

export default async function ModulesLayout({ children }: ModulesLayoutProps) {
  if (!(await hasValidSession())) {
    redirect("/landing");
  }

  const tenant = await resolveServerTenantContext();
  const projects =
    tenant.kind === "ready"
      ? (await listAllPages((cursor) => serverAfosApi.projects.list(
          tenant.organization.organization_id,
          tenant.workspace.workspace_id,
          cursor,
        ))).map(toProjectView)
      : [];
  const shellData = await getAfosRepository().getShellData(tenant, projects);
  if (tenant.kind !== "ready") {
    return (
      <ModulesShell data={shellData}>
        <TenantOnboarding tenant={tenant} />
      </ModulesShell>
    );
  }
  return <ModulesShell data={shellData}>{children}</ModulesShell>;
}
