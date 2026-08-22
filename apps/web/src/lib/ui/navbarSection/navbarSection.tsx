"use client";

import styles from "./navbarSection.module.scss";
import { NavbarSectionProps } from "@/lib/types/ui.types";

export function NavbarSection({
  label,
  children,
}: NavbarSectionProps) {
  return (
    <section className="f-column g-3 py-4">
      <p className={`${styles.navLabel} cc-muted`}>
        {label}
      </p>

      <ul className={styles.navList}>
        {children}
      </ul>
    </section>
  );
}
