"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { copy } from "@/lib/i18n";
import styles from "./homeExperience.module.scss";

export function PremiumBackground() {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const element = ref.current;
    if (
      !element ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    )
      return;
    let frame = 0;
    const move = (event: PointerEvent) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const bounds = element.getBoundingClientRect();
        element.style.setProperty(
          "--pointer-x",
          `${event.clientX - bounds.left}px`,
        );
        element.style.setProperty(
          "--pointer-y",
          `${event.clientY - bounds.top}px`,
        );
      });
    };
    window.addEventListener("pointermove", move, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", move);
    };
  }, []);

  return (
    <div ref={ref} className={styles.background} aria-hidden="true">
      <i />
      <i />
      <i />
    </div>
  );
}

export function HomeTeam() {
  const [selected, setSelected] = useState<(typeof copy.agents)[number] | null>(
    null,
  );
  const closeRef = useRef<HTMLButtonElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const closeDialog = useCallback(() => {
    setSelected(null);
    requestAnimationFrame(() => triggerRef.current?.focus());
  }, []);

  useEffect(() => {
    if (!selected) return;
    closeRef.current?.focus();
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape") closeDialog();
      if (event.key === "Tab") {
        event.preventDefault();
        closeRef.current?.focus();
      }
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [closeDialog, selected]);

  return (
    <>
      <section className={styles.team}>
        <h2>{copy.home.teamTitle}</h2>
        <p>{copy.home.teamDescription}</p>
        <ul>
          {copy.agents.map((agent) => (
            <li key={agent.name}>
              <button
                type="button"
                className={styles.agent}
                data-tooltip={copy.home.openDetail}
                onClick={(event) => {
                  triggerRef.current = event.currentTarget;
                  setSelected(agent);
                }}
              >
                {agent.name}
              </button>
            </li>
          ))}
        </ul>
      </section>
      {selected ? (
        <div
          className={styles.dialogBackdrop}
          role="presentation"
          onMouseDown={(event) =>
            event.target === event.currentTarget && closeDialog()
          }
        >
          <section
            className={styles.dialog}
            role="dialog"
            aria-modal="true"
            aria-labelledby="agent-dialog-title"
          >
            <button
              ref={closeRef}
              className={styles.dialogClose}
              type="button"
              data-tooltip={copy.home.closeDetail}
              aria-label={copy.home.closeDetail}
              onClick={closeDialog}
            >
              <X aria-hidden="true" />
            </button>
            <p className={styles.eyebrow}>
              <span aria-hidden="true" /> {copy.home.skillEyebrow}
            </p>
            <h2 id="agent-dialog-title">{selected.name}</h2>
            <p>{selected.description}</p>
            <small>{copy.home.coordinatedBy}</small>
          </section>
        </div>
      ) : null}
    </>
  );
}
