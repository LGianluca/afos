import Link from "next/link";
import { Layers } from "lucide-react";
import { usePathname } from "next/navigation";
import { copy } from "@/lib/i18n";
import type { NavbarProps, NavbarSectionConfig } from "@/lib/types/ui.types";
import { NavbarSection } from "@/lib/ui/navbarSection/navbarSection";
import { navClass } from "@/utils/functions.utils";
import styles from "./navbar.module.scss";

export function Navbar({ onNavigate, projects }: NavbarProps) {
  const pathname = usePathname();
  const activeProjectId = pathname.startsWith("/projects/")
    ? pathname.slice("/projects/".length).split("/")[0]
    : undefined;
  const projectsActive = pathname === "/projects" || Boolean(activeProjectId);
  const sections: NavbarSectionConfig[] = [
    {
      id: "projects",
      label: copy.navigation.projects,
      children: (
        <li>
          <Link
            href="/projects"
            className={navClass(projectsActive)}
            aria-current={pathname === "/projects" ? "page" : undefined}
            onClick={onNavigate}
          >
            <Layers aria-hidden="true" />
            {copy.navigation.projects}
          </Link>
        </li>
      ),
    },
    {
      id: "recent-projects",
      label: copy.navigation.recentProjects,
      children: projects.length ? (
        projects.slice(0, 3).map((project) => {
          const href = `/projects/${project.id}`;
          return (
            <li key={project.id}>
              <Link
                href={href}
                className={`${navClass(activeProjectId === project.id)} nav-meta-link`}
                aria-current={pathname === href ? "page" : undefined}
                onClick={onNavigate}
              >
                <strong>{project.name}</strong>
                <small>{project.status}</small>
              </Link>
            </li>
          );
        })
      ) : (
        <li role="status">{copy.projectsPage.empty}</li>
      ),
    },
    {
      id: "conversations",
      label: copy.navigation.conversations,
      children: <li><Link href="/conversations/new" onClick={onNavigate}>Nuova conversazione</Link></li>,
    },
  ];

  return (
    <nav className={`${styles.navbar} f-1 oy-scroll ox-hidden g-4 px-2`}>
      {sections.map(({ id, label, children }) => (
        <NavbarSection key={id} label={label}>
          {children}
        </NavbarSection>
      ))}
    </nav>
  );
}
