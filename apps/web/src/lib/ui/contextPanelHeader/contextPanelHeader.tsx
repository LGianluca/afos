import { X } from "lucide-react";
import { copy } from "@/lib/i18n";
import styles from "./contextPanelHeader.module.scss";

export type ContextPanelHeaderProps = {
  onClose: () => void;
};

const headerClass = `${styles.header} flex a-center j-between py-0 pr-4 pl-5`;
const contentClass = "flex a-baseline g-3";
const titleClass = `${styles.title} m-0`;
const metaClass = `${styles.meta} uppercase`;
const closeClass = `${styles.close} grid p-0`;

export function ContextPanelHeader({ onClose }: ContextPanelHeaderProps) {
  return (
    <div className={headerClass}>
      <div className={contentClass}>
        <p className={titleClass}>{copy.contextPanel.title}</p>
        <span className={metaClass}>{copy.contextPanel.demoData}</span>
      </div>
      <button
        className={closeClass}
        type="button"
        aria-label={copy.chat.closeContextPanel}
        data-tooltip={copy.chat.closePanel}
        onClick={onClose}
      >
        <X className={styles.closeIcon} aria-hidden="true" />
      </button>
    </div>
  );
}
