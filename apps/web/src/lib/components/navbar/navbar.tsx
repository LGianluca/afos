"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { NavbarSection } from "@/lib/ui/navbarSection/navbarSection";
import styles from "./navbar.module.scss";

export type NavigationItem = {
  href: string;
  label: string;
  icon?: ReactNode;
};

export type NavigationSection = {
  id: string;
  label: string;
  items: readonly NavigationItem[];
};

type NavbarProps = {
  sections: readonly NavigationSection[];
  onNavigate?: () => void;
};

const navbarClass = `${styles.navbar} f-1 oy-scroll ox-hidden g-4 px-2`;

function navigationLinkClass(active: boolean) {
  return `nav-link${active ? " active" : ""} f-row a-center g-4 py-3 px-4`;
}

export function Navbar({ sections, onNavigate }: NavbarProps) {
  const pathname = usePathname();

  return (
    <nav className={navbarClass}>
      {sections.map((section) => (
        <NavbarSection key={section.id} label={section.label}>
          {section.items.map((item) => {
            const active = pathname === item.href;
            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  className={navigationLinkClass(active)}
                  aria-current={active ? "page" : undefined}
                  onClick={onNavigate}
                >
                  {item.icon}
                  {item.label}
                </Link>
              </li>
            );
          })}
        </NavbarSection>
      ))}
    </nav>
  );
}
