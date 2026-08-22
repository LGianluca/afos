"use client";

import {
  type KeyboardEvent as ReactKeyboardEvent,
  useEffect,
  useRef,
  useState,
} from "react";
import { useContextPanel } from "@/lib/components/appShell/appShell";
import type { Artifact } from "@/lib/types/mock.types";
import type { WorkspaceContextData } from "@/lib/data";
import { ArtifactDialog } from "@/lib/ui/artifactDialog/artifactDialog";
import { ContextPanelHeader } from "@/lib/ui/contextPanelHeader/contextPanelHeader";
import { ContextView } from "@/lib/ui/contextView/contextView";
import { copy } from "@/lib/i18n";
import styles from "./contextPanel.module.scss";
import { ContextPanelTab } from "@/lib/types/ui.types";


const tabs: { id: ContextPanelTab; label: string }[] = [
  { id: "agents", label: copy.contextPanel.tabs.agents },
  { id: "documents", label: copy.contextPanel.tabs.documents },
  { id: "results", label: copy.contextPanel.tabs.results },
];

const tabsClass = `${styles.tabs} grid g-6 px-5`;
const backdropClass = `${styles.backdrop} w-100 h-100`;
const railClass = `${styles.rail} dvh-100`;
const tabClass = `${styles.tab} pt-1 px-0 pb-0 br-none bg-none`;
const tabId = (tab: ContextPanelTab) => `context-panel-tab-${tab}`;
const panelId = (tab: ContextPanelTab) => `context-panel-${tab}`;

export function ContextPanel({ data }: { data: WorkspaceContextData }) {
  const { toggle: toggleContext } = useContextPanel();
  const [tab, setTab] = useState<ContextPanelTab>("agents");
  const [openArtifact, setOpenArtifact] = useState<Artifact | null>(null);
  const tabsRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setOpenArtifact(null);
    }

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  function handleTabKey(
    event: ReactKeyboardEvent<HTMLButtonElement>,
    index: number,
  ) {
    const direction =
      event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!direction && event.key !== "Home" && event.key !== "End") return;

    event.preventDefault();
    const nextIndex =
      event.key === "Home"
        ? 0
        : event.key === "End"
          ? tabs.length - 1
          : (index + direction + tabs.length) % tabs.length;
    setTab(tabs[nextIndex].id);
    requestAnimationFrame(() =>
      tabsRef.current
        ?.querySelectorAll<HTMLButtonElement>("[role='tab']")
        [nextIndex]?.focus(),
    );
  }

  return (
    <>
      <button
        className={backdropClass}
        type="button"
        aria-label={copy.chat.closeContextPanel}
        onClick={toggleContext}
      />
      <aside className={railClass} aria-label={copy.contextPanel.ariaLabel}>
        <ContextPanelHeader onClose={toggleContext} />
        <div
          ref={tabsRef}
          className={tabsClass}
          role="tablist"
          aria-label={copy.contextPanel.tabsLabel}
        >
          {tabs.map((item, index) => (
            <button
              key={item.id}
              id={tabId(item.id)}
              className={tabClass}
              role="tab"
              type="button"
              aria-selected={tab === item.id}
              aria-controls={panelId(item.id)}
              tabIndex={tab === item.id ? 0 : -1}
              onKeyDown={(event) => handleTabKey(event, index)}
              onClick={() => setTab(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>
        {tab === "agents" ? (
          <ContextView
            type="agents"
            id={panelId("agents")}
            labelledBy={tabId("agents")}
            agentPlan={data.agentPlan}
            agents={data.agents}
          />
        ) : null}
        {tab === "documents" ? (
          <ContextView
            type="documents"
            id={panelId("documents")}
            labelledBy={tabId("documents")}
            documents={data.documents}
          />
        ) : null}
        {tab === "results" ? (
          <ContextView
            type="results"
            id={panelId("results")}
            labelledBy={tabId("results")}
            artifacts={data.artifacts}
            onOpenArtifact={setOpenArtifact}
          />
        ) : null}
      </aside>
      {openArtifact ? (
        <ArtifactDialog
          title={openArtifact.title}
          summary={openArtifact.summary}
          onClose={() => setOpenArtifact(null)}
        />
      ) : null}
    </>
  );
}
