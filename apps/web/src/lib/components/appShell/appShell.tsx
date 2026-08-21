"use client";

import {
  createContext,
  type ReactNode,
  useContext,
  useEffect,
  useState,
  useSyncExternalStore,
} from "react";
import Link from "next/link";
import { Menu } from "lucide-react";
import { usePathname } from "next/navigation";
import { ContextPanel } from "@/components/contextPanel/contextPanel";
import { Sidebar } from "@/components/sidebar/sidebar";
import { copy } from "@/lib/i18n";
import { APP_CONFIG } from "@/utils/const.utils";
import type { ShellData } from "@/lib/data";
import styles from "./appShell.module.scss";

const ContextPanelState = createContext<{
  open: boolean;
  toggle: () => void;
} | null>(null);
const desktopContextQuery = "(min-width: 1101px)";

function subscribeToDesktopContext(callback: () => void) {
  const media = window.matchMedia(desktopContextQuery);
  media.addEventListener("change", callback);
  return () => media.removeEventListener("change", callback);
}

function getDesktopContextSnapshot() {
  return window.matchMedia(desktopContextQuery).matches;
}

export function useContextPanel() {
  const state = useContext(ContextPanelState);
  if (!state) throw new Error("useContextPanel must be used inside AppShell");
  return state;
}

export function AppShell({ children, data }: { children: ReactNode; data: ShellData }) {
  const pathname = usePathname();
  const [menuOpen, setMenuOpen] = useState(false);
  const [contextOverride, setContextOverride] = useState<boolean | null>(null);
  const desktopContext = useSyncExternalStore(
    subscribeToDesktopContext,
    getDesktopContextSnapshot,
    () => false,
  );
  const contextSupported =
    pathname.startsWith("/chat/") ||
    pathname.startsWith("/folders/") ||
    /^\/projects\/[^/]+$/.test(pathname);
  const contextVisible =
    contextSupported && (contextOverride ?? desktopContext);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (
        event.key !== "Escape" ||
        document.querySelector("[role='dialog'][aria-modal='true']")
      )
        return;
      setContextOverride(false);
      setMenuOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  return (
    <ContextPanelState.Provider
      value={{
        open: contextVisible,
        toggle: () => contextSupported && setContextOverride(!contextVisible),
      }}
    >
      <div
        className={`${styles.shell}${contextVisible ? "" : ` ${styles.contextClosed}`}`}
      >
        <a className={styles.skipLink} href="#main-content">
          {copy.navigation.skipToContent}
        </a>
        <header className={styles.mobileHeader}>
          <button
            type="button"
            className={styles.menuButton}
            aria-label={copy.navigation.open}
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen(!menuOpen)}
          >
            <Menu aria-hidden="true" />
          </button>
          <Link className={styles.brand} href="/" aria-label={`${APP_CONFIG.name} home`}>
            <span>{APP_CONFIG.name.slice(0, 2)}</span>{APP_CONFIG.name.slice(2)}
          </Link>
        </header>
        {menuOpen ? (
          <button
            className={styles.sidebarBackdrop}
            type="button"
            aria-label={copy.navigation.close}
            onClick={() => setMenuOpen(false)}
          />
        ) : null}
        <Sidebar
          open={menuOpen}
          onNavigate={() => setMenuOpen(false)}
          chats={data.chats}
          projects={data.projects}
        />
        <main className={styles.content}>{children}</main>
        {contextVisible ? <ContextPanel data={data.context} /> : null}
      </div>
    </ContextPanelState.Provider>
  );
}
