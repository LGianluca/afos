"use client";

import type { ReactNode } from "react";
import { usePathname } from "next/navigation";
import { AppShell } from "@/lib/components/appShell/appShell";
import { ContextPanel } from "@/lib/components/contextPanel/contextPanel";
import { Sidebar } from "@/lib/components/sidebar/sidebar";
import type { ShellData } from "@/lib/data";
import { copy } from "@/lib/i18n";
import { APP_CONFIG } from "@/utils/const.utils";

export function ModulesShell({
  children,
  data,
}: {
  children: ReactNode;
  data: ShellData;
}) {
  const pathname = usePathname();
  const contextSupported =
    pathname.startsWith("/chat/") ||
    pathname.startsWith("/folders/") ||
    /^\/projects\/[^/]+$/.test(pathname);

  return (
    <AppShell
      mobileBrand={APP_CONFIG.name}
      navigationLabel={copy.navigation.ariaLabel}
      openNavigationLabel={copy.navigation.open}
      closeNavigationLabel={copy.navigation.close}
      skipToContentLabel={copy.navigation.skipToContent}
      contextSupported={contextSupported}
      contextPanel={<ContextPanel data={data.context} />}
      sidebar={({ open, onNavigate }) => (
        <Sidebar
          open={open}
          onNavigate={onNavigate}
          chats={data.chats}
          projects={data.projects}
        />
      )}
    >
      {children}
    </AppShell>
  );
}
