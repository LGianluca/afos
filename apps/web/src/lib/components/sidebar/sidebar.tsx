"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { Brand } from "@/lib/ui/brand/brand";
import { Navbar, type NavigationSection } from "@/lib/components/navbar/navbar";
import styles from "./sidebar.module.scss";

type SidebarProps = {
  open: boolean;
  brand: Parameters<typeof Brand>[0];
  sections: readonly NavigationSection[];
  newRequest?: { href: string; label: string; icon?: ReactNode };
  footer?: ReactNode;
  onNavigate?: () => void;
};

export function Sidebar({
  open,
  brand,
  sections,
  newRequest,
  footer,
  onNavigate,
}: SidebarProps) {
  const sidebarClass = `${styles.sidebar}${open ? ` ${styles.open}` : ""} f-column j-between px-5 py-6`;
  const newRequestClass = `${styles.newRequest} f-row a-center g-4 my-5 py-4 px-5`;
  const footerClass = `${styles.bottom} pt-3`;

  return (
    <aside className={sidebarClass}>
      <Brand {...brand} onNavigate={onNavigate} />
      {newRequest ? (
        <Link href={newRequest.href} className={newRequestClass} onClick={onNavigate}>
          {newRequest.icon}
          {newRequest.label}
        </Link>
      ) : null}
      <Navbar sections={sections} onNavigate={onNavigate} />
      {footer ? <div className={footerClass}>{footer}</div> : null}
    </aside>
  );
}
