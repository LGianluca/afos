"use client";

import type { ReactNode } from "react";
import { AppShell } from "@/lib/components/appShell/appShell";
import { Sidebar } from "@/lib/components/sidebar/sidebar";
import type { ProjectView } from "@/lib/types/viewModels.types";
import { copy } from "@/lib/i18n";
import { APP_CONFIG } from "@/utils/const.utils";

export function ModulesShell({
  children,
  projects,
}: {
  children: ReactNode;
  projects: ProjectView[];
}) {
  return (
    <AppShell
      mobileBrand={APP_CONFIG.name}
      navigationLabel={copy.navigation.ariaLabel}
      openNavigationLabel={copy.navigation.open}
      closeNavigationLabel={copy.navigation.close}
      skipToContentLabel={copy.navigation.skipToContent}
      sidebar={({ open, onNavigate }) => (
        <Sidebar open={open} onNavigate={onNavigate} projects={projects} />
      )}
    >
      {children}
    </AppShell>
  );
}
