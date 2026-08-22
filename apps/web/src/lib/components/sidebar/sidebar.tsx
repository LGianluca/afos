"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { MessageSquarePlus, Settings } from "lucide-react";
import { ThemeSwitcher } from "@/ui/themeSwitcher/themeSwitcher";
import { copy } from "@/lib/i18n";
import { Brand } from "@/lib/ui/brand/brand";
import type { SidebarProps } from "@/lib/types/ui.types";
import { navClass } from "@/utils/functions.utils";

import styles from "./sidebar.module.scss";
import { Navbar } from "../navbar/navbar";

export function Sidebar({
  open,
  onNavigate,
  chats,
  projects,
}: SidebarProps) {
  const pathname = usePathname();

  const sidebarClass = `${styles.sidebar} ${open ? ` ${styles.open}` : ""} f-column j-between px-5 py-6`;
  const newChatClass = `${styles.newChat} f-row a-center g-4 my-5 py-4 px-5`;
  const settingsWrapperClass = `${styles.bottom} pt-3`;

  return (
    <aside className={sidebarClass} aria-label={copy.navigation.ariaLabel}>
      <Brand onNavigate={onNavigate} />
      <Link href="/" className={newChatClass} onClick={onNavigate}>
        <MessageSquarePlus aria-hidden="true" />
        {copy.navigation.newConversation}
      </Link>
      <Navbar
        onNavigate={onNavigate}
        chats={chats}
        projects={projects}
      />

      <div className={settingsWrapperClass}>
        <Link
          href="/settings"
          className={`${navClass(pathname === "/settings")} mb-5`}
          aria-current={pathname === "/settings" ? "page" : undefined}
          onClick={onNavigate}
        >
          <Settings aria-hidden="true" />
          {copy.navigation.settings}
        </Link>
        <ThemeSwitcher />
      </div>
    </aside>
  );
}
