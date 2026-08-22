"use client";

import Link from "next/link";
import { PanelRightClose, PanelRightOpen } from "lucide-react";
import { useContextPanel } from "@/lib/components/appShell/appShell";
import { copy } from "@/lib/i18n";
import styles from "./chatHeader.module.scss";
import { ChatHeaderProps } from "@/lib/types/ui.types";

const headerClass = `${styles.header} relative flex a-center j-between g-3 py-3 px-5`;
const headerActionsClass = `${styles.headerActions} flex a-center`;
const breadcrumbClass = `${styles.breadcrumb} flex a-center`;

export default function ChatHeader({
  title,
  subtitle,
  project,
}: ChatHeaderProps) {
  const { open: contextOpen, toggle: toggleContext } = useContextPanel();

  return (
    <header className={headerClass}>
      <div className={styles.headerCopy}>
        {project ? (
          <nav className={breadcrumbClass} aria-label={copy.chat.projectPath}>
            <Link href="/projects">{copy.chat.projects}</Link>
            <span aria-hidden="true">/</span>
            <Link href={project.href}>{project.name}</Link>
          </nav>
        ) : null}
        <h1>{title}</h1>
        <p>{subtitle}</p>
      </div>
      <div className={headerActionsClass}>
        <button
          type="button"
          data-tooltip={
            contextOpen ? copy.chat.closePanel : copy.chat.openPanel
          }
          aria-expanded={contextOpen}
          onClick={toggleContext}
          aria-label={
            contextOpen
              ? copy.chat.closeContextPanel
              : copy.chat.openContextPanel
          }
        >
          {contextOpen ? (
            <PanelRightClose aria-hidden="true" />
          ) : (
            <PanelRightOpen aria-hidden="true" />
          )}
        </button>
      </div>
    </header>
  );
}
