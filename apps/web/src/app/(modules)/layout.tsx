import type { ReactNode } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { getAfosRepository } from "@/lib/data";
import { getRepositoryConfig } from "@/lib/data/repositoryConfig";
import { ModulesShell } from "@/lib/components/modulesShell/modulesShell";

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
  if (!session || !baseUrl) return false;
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
  if (
    getRepositoryConfig().dataSource === "api" &&
    !(await hasValidSession())
  ) {
    redirect("/landing");
  }

  const shellData = await getAfosRepository().getShellData();
  return <ModulesShell data={shellData}>{children}</ModulesShell>;
}
