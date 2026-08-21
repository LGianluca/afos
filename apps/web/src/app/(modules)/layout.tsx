import type { ReactNode } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { getAfosRepository } from "@/lib/data";
import { getRepositoryConfig } from "@/lib/data/repositoryConfig";
import { AppShell } from "@/lib/components/appShell/appShell";

type ModulesLayoutProps = { children: ReactNode };

export default async function ModulesLayout({ children }: ModulesLayoutProps) {
  const apiMode = getRepositoryConfig().dataSource === "api";

  if (apiMode && !(await cookies()).has("afos_session")) {
    redirect("/landing");
  }

  const shellData = await getAfosRepository().getShellData();

  return <AppShell data={shellData}>{children}</AppShell>;
}
