"use client";

import { type ReactNode, useEffect, useState } from "react";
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

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (
        event.key !== "Escape" ||
        document.querySelector("[role='dialog'][aria-modal='true']")
      )
        return;
      setMenuOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  return (
    <div className={`${styles.shell} ${styles.contextClosed}`}>
      <a className={styles.skipLink} href="#main-content">
        {skipToContentLabel}
      </a>
      <header className={styles.mobileHeader}>
        <button
          type="button"
          className={styles.menuButton}
          aria-label={menuOpen ? closeNavigationLabel : openNavigationLabel}
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((open) => !open)}
        >
          <Menu aria-hidden="true" />
        </button>
        <span className={styles.brand}>{mobileBrand}</span>
      </header>
      {menuOpen ? (
        <button
          className={styles.sidebarBackdrop}
          type="button"
          aria-label={closeNavigationLabel}
          onClick={() => setMenuOpen(false)}
        />
      ) : null}
      <div aria-label={navigationLabel}>
        {sidebar({ open: menuOpen, onNavigate: () => setMenuOpen(false) })}
      </div>
      <main id="main-content" className={styles.content}>
        {children}
      </main>
    </div>
  );
}
