"use client";

import { useEffect, useRef } from "react";
import { X } from "lucide-react";

import { copy } from "@/lib/i18n";

import styles from "./artifactDialog.module.scss";

const backdropClass = styles.backdrop;
const dialogClass = `${styles.dialog} p-5`;
const headerClass = "f-row j-between g-5";
const titleClass = `${styles.title} m-0 mt-3`;
const closeClass = `${styles.close} grid p-center`;
const closeIconClass = styles.closeIcon;
const summaryClass = `${styles.summary} my-5`;
const previewClass = `${styles.preview} p-4`;
const previewTitleClass = `${styles.previewTitle} m-0`;
const previewListClass = `${styles.previewList} grid g-3 m-0 mt-3 pl-5`;
const footerClass = `${styles.footer} d-block mt-5`;

export function ArtifactDialog({
  title,
  summary,
  onClose,
  source = "result",
}: {
  title: string;
  summary: string;
  onClose: () => void;
  source?: "result" | "message";
}) {
  const closeRef = useRef<HTMLButtonElement>(null);
  const returnFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    returnFocusRef.current =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    closeRef.current?.focus();
    const keydown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
      if (event.key === "Tab") {
        event.preventDefault();
        closeRef.current?.focus();
      }
    };
    window.addEventListener("keydown", keydown);
    return () => {
      window.removeEventListener("keydown", keydown);
      requestAnimationFrame(() => returnFocusRef.current?.focus());
    };
  }, [onClose]);

  return (
    <div
      className={backdropClass}
      role="presentation"
      onMouseDown={(event) => event.target === event.currentTarget && onClose()}
    >
      <section
        className={dialogClass}
        role="dialog"
        aria-modal="true"
        aria-labelledby="artifact-dialog-title"
      >
        <div className={headerClass}>
          <div>
            <p className={styles.eyebrow}>{copy.artifactDialog.eyebrow}</p>
            <h2 className={titleClass} id="artifact-dialog-title">
              {title}
            </h2>
          </div>
          <button
            ref={closeRef}
            className={closeClass}
            type="button"
            data-tooltip={copy.artifactDialog.close}
            onClick={onClose}
            aria-label={copy.artifactDialog.closePreview}
          >
            <X className={closeIconClass} aria-hidden="true" />
          </button>
        </div>
        <p className={summaryClass}>{summary}</p>
        <div className={previewClass}>
          <h3 className={previewTitleClass}>
            {source === "message" ? copy.artifactDialog.messagePreview : copy.artifactDialog.contents}
          </h3>
          <ul className={previewListClass}>
            {copy.artifactDialog.items.map((item) => <li key={item}>{item}</li>)}
          </ul>
        </div>
        <small className={footerClass}>{copy.artifactDialog.localPreview}</small>
      </section>
    </div>
  );
}
