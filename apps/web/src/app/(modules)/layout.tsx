import type { ReactNode } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { ModuleShell } from "@/lib/components/moduleShell/moduleShell";
import { getRepositoryConfig } from "@/lib/data/repositoryConfig";

type ModulesLayoutProps = { children: ReactNode };

export default async function ModulesLayout({ children }: ModulesLayoutProps) {
  const apiMode = getRepositoryConfig().dataSource === "api";

  if (apiMode && !(await cookies()).has("afos_session")) {
    redirect("/landing");
  }

  return <ModuleShell bootstrapSession={apiMode}>{children}</ModuleShell>;
}
