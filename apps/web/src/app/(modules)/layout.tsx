"use client";

import type { ReactNode } from "react";
import { AppShell } from "@/lib/components/appShell/appShell";
import { Sidebar } from "@/lib/components/sidebar/sidebar";
import { ThemeSwitcher } from "@/lib/ui/themeSwitcher/themeSwitcher";
import { copy } from "@/lib/i18n";
import { APP_CONFIG } from "@/utils/const.utils";

type ModulesLayoutProps = { children: ReactNode };

export default function ModulesLayout({ children }: ModulesLayoutProps) {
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
          sections={[]}
          footer={<ThemeSwitcher />}
        />
      )}
    >
      {children}
    </AppShell>
  );
}
