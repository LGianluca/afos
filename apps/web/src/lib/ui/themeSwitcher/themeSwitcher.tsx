"use client";

import { useEffect, useState } from "react";
import { Monitor, Moon, Sun } from "lucide-react";
import { APP_CONFIG } from "@/utils/const.utils";
import { copy } from "@/lib/i18n";
import styles from "./themeSwitcher.module.scss";

export function ThemeSwitcher({ className }: { className?: string }) {
  const [mode, setMode] = useState<"light" | "dark" | "system">("system");

  const wrapperClass = `${styles.wrapper} w-100 f-row j-between a-center`
  const switcherClass = `${styles.switcher} ${className ? ` ${className}` : ""} p-2 g-2`

  useEffect(() => {
    const saved = window.localStorage.getItem(APP_CONFIG.themeStorageKey);
    if (saved !== "light" && saved !== "dark" && saved !== "system") return;
    const frame = requestAnimationFrame(() => setMode(saved));
    return () => cancelAnimationFrame(frame);
  }, []);

  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () =>
      document.documentElement.classList.toggle(
        "dark",
        mode === "dark" || (mode === "system" && media.matches),
      );
    apply();
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [mode]);

  function selectMode(next: typeof mode) {
    setMode(next);
    window.localStorage.setItem(APP_CONFIG.themeStorageKey, next);
  }

  return (
    <div className={wrapperClass}>
      <span>{copy.navigation.theme}</span>
      <div
        className={switcherClass}
        role="radiogroup"
        aria-label={copy.themeSwitcher.ariaLabel}
      >
        {[
          { value: "light", label: copy.themeSwitcher.light, Icon: Sun },
          { value: "dark", label: copy.themeSwitcher.dark, Icon: Moon },
          { value: "system", label: copy.themeSwitcher.system, Icon: Monitor },
        ].map((option) => (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={mode === option.value}
            aria-label={option.label}
            data-tooltip={option.label}
            className={`${mode === option.value ? styles.active : ""} grid p-center p-0`}
            onClick={() => selectMode(option.value as typeof mode)}
          >
            <option.Icon aria-hidden="true" />
          </button>
        ))}
      </div>
    </div>
  );
}
