"use client";

import type { ReactNode } from "react";
import { AppShell } from "@/lib/components/appShell/appShell";
import { LogoutButton, SessionBootstrap } from "@/lib/components/authActions/authActions";
import { Sidebar } from "@/lib/components/sidebar/sidebar";
import { copy } from "@/lib/i18n";
import { ThemeSwitcher } from "@/lib/ui/themeSwitcher/themeSwitcher";
import { APP_CONFIG } from "@/utils/const.utils";

type ModuleShellProps = { children: ReactNode; bootstrapSession: boolean };

const navigationSections = [
  {
    id: "workspace",
    label: copy.navigation.operationalFolders,
    items: [
      { href: "/folders", label: copy.navigation.operationalFolders },
      ...copy.operationalFolders.map((folder) => ({
        href: `/folders/${folder.id}`,
        label: folder.name,
      })),
    ],
  },
  {
    id: "projects",
    label: copy.navigation.projects,
    items: [
      { href: "/projects", label: copy.navigation.projects },
      { href: "/settings", label: copy.navigation.settings },
    ],
  },
] as const;

export function ModuleShell({ children, bootstrapSession }: ModuleShellProps) {
  return (
    <AppShell
      mobileBrand={APP_CONFIG.name}
      navigationLabel={copy.navigation.ariaLabel}
      openNavigationLabel={copy.navigation.open}
      closeNavigationLabel={copy.navigation.close}
      skipToContentLabel={copy.navigation.skipToContent}
      sidebar={({ open, onNavigate }) => (
        <Sidebar
          open={open}
          onNavigate={onNavigate}
          brand={{}}
          sections={navigationSections}
          footer={
            <>
              <ThemeSwitcher />
              {bootstrapSession ? <LogoutButton /> : null}
            </>
          }
        />
      )}
    >
      {bootstrapSession ? <SessionBootstrap /> : null}
      {children}
    </AppShell>
  );
}
