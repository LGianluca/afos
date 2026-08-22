"use client";

import {
  createContext,
  type ReactNode,
  useContext,
  useEffect,
  useState,
  useSyncExternalStore,
} from "react";
import { Menu } from "lucide-react";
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

type AppShellProps = {
  children: ReactNode;
  sidebar: (props: { open: boolean; onNavigate: () => void }) => ReactNode;
  contextPanel?: ReactNode;
  contextSupported?: boolean;
  mobileBrand: string;
  navigationLabel: string;
  openNavigationLabel: string;
  closeNavigationLabel: string;
  skipToContentLabel: string;
};

export function AppShell({
  children,
  sidebar,
  contextPanel,
  contextSupported = false,
  mobileBrand,
  navigationLabel,
  openNavigationLabel,
  closeNavigationLabel,
  skipToContentLabel,
}: AppShellProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [contextOverride, setContextOverride] = useState<boolean | null>(null);
  const desktopContext = useSyncExternalStore(
    subscribeToDesktopContext,
    getDesktopContextSnapshot,
    () => false,
  );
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

  const toggleContext = () => {
    if (contextSupported) {
      setContextOverride(!(contextOverride ?? desktopContext));
    }
  };

  return (
    <ContextPanelState.Provider
      value={{ open: contextVisible, toggle: toggleContext }}
    >
      <div
        className={`${styles.shell}${contextVisible ? "" : ` ${styles.contextClosed}`}`}
      >
        <a className={styles.skipLink} href="#main-content">
          {skipToContentLabel}
        </a>
        <header className={styles.mobileHeader}>
          <button
            type="button"
            className={styles.menuButton}
            aria-label={
              menuOpen ? closeNavigationLabel : openNavigationLabel
            }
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
        {contextVisible ? contextPanel : null}
      </div>
    </ContextPanelState.Provider>
  );
}
