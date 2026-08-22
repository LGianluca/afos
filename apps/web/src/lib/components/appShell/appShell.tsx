"use client";

import { useState, type ReactNode } from "react";
import { Menu } from "lucide-react";
import styles from "./appShell.module.scss";

type AppShellProps = {
  children: ReactNode;
  sidebar: (props: { open: boolean; onNavigate: () => void }) => ReactNode;
  mobileBrand: string;
  navigationLabel: string;
  openNavigationLabel: string;
  closeNavigationLabel: string;
  skipToContentLabel: string;
};

const shellClass = styles.shell;
const contentClass = styles.content;
const mobileHeaderClass = styles.mobileHeader;
const menuButtonClass = styles.menuButton;
const mobileBrandClass = styles.brand;
const sidebarBackdropClass = styles.sidebarBackdrop;
const skipLinkClass = styles.skipLink;

export function AppShell({
  children,
  sidebar,
  mobileBrand,
  navigationLabel,
  openNavigationLabel,
  closeNavigationLabel,
  skipToContentLabel,
}: AppShellProps) {
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <div className={shellClass}>
      <a className={skipLinkClass} href="#main-content">
        {skipToContentLabel}
      </a>
      <header className={mobileHeaderClass}>
        <button
          type="button"
          className={menuButtonClass}
          aria-label={menuOpen ? closeNavigationLabel : openNavigationLabel}
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((open) => !open)}
        >
          <Menu aria-hidden="true" />
        </button>
        <span className={mobileBrandClass}>{mobileBrand}</span>
      </header>
      {menuOpen ? (
        <button
          className={sidebarBackdropClass}
          type="button"
          aria-label={closeNavigationLabel}
          onClick={() => setMenuOpen(false)}
        />
      ) : null}
      <div aria-label={navigationLabel}>
        {sidebar({ open: menuOpen, onNavigate: () => setMenuOpen(false) })}
      </div>
      <main id="main-content" className={contentClass}>{children}</main>
    </div>
  );
}
