"use client";

import { copy } from "@/lib/i18n";
import styles from "./chatHeader.module.scss";
import { ChatHeaderProps } from "@/lib/types/ui.types";

const headerClass = `${styles.header} relative flex a-center j-between g-3 py-3 px-5`;

export default function ChatHeader({
  title,
  subtitle,
  project,
}: ChatHeaderProps) {
  return (
    <header className={headerClass}>
      <div className={styles.headerCopy}>
        {project ? (
          <p className={styles.breadcrumb} aria-label={copy.chat.projectPath}>
            <span>{copy.chat.projects}</span>
            <span aria-hidden="true">/</span>
            <span>{project.name}</span>
          </p>
        ) : null}
        <h1>{title}</h1>
        <p>{subtitle}</p>
      </div>
    </header>
  );
}
