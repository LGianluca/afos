import Link from "next/link";

import { copy } from "@/lib/i18n";
import type {
  NavbarProps,
  NavbarSectionConfig,
} from "@/lib/types/ui.types";
import { NavbarSection } from "@/lib/ui/navbarSection/navbarSection";
import {
  ClipboardCheck,
  FileSignature,
  FolderOpen,
  Layers,
  Radar,
  ScanSearch,
  ShieldCheck,
} from "lucide-react";
import { usePathname } from "next/navigation";

import styles from "./navbar.module.scss";
import { navClass } from "@/utils/functions.utils";

const folderIcons = [
  Radar,
  ShieldCheck,
  ScanSearch,
  FileSignature,
  FolderOpen,
  ClipboardCheck,
] as const;

export function Navbar({ onNavigate, chats, projects }: NavbarProps) {
  const pathname = usePathname();
  const activeChat = chats.find((chat) => pathname === `/chat/${chat.id}`);
  const activeProjectId = pathname.startsWith("/projects/")
    ? pathname.slice("/projects/".length)
    : activeChat?.projectId;
  const projectsActive = pathname === "/projects" || Boolean(activeProjectId);
  const foldersActive = pathname === "/folders" || pathname.startsWith("/folders/");
  const navbarClass = `${styles.navbar} f-1 oy-scroll ox-hidden g-4 px-2`;
  const navbarSections: NavbarSectionConfig[] = [
    {
      id: "operational-folders",
      label: copy.navigation.operationalFolders,
      children: (
        <>
          <li>
            <Link
              href="/folders"
              className={navClass(foldersActive)}
              aria-current={pathname === "/folders" ? "page" : undefined}
              onClick={onNavigate}
            >
              <FolderOpen aria-hidden="true" />
              {copy.navigation.operationalFolders}
            </Link>
          </li>
          {copy.operationalFolders.map((folder, index) => {
            const Icon = folderIcons[index] ?? FolderOpen;
            const href = `/folders/${folder.id}`;
            const active = pathname === href;

            return (
              <li key={folder.id}>
                <Link
                  href={href}
                  className={navClass(active)}
                  aria-current={active ? "page" : undefined}
                  onClick={onNavigate}
                >
                  <Icon aria-hidden="true" />
                  {folder.name}
                </Link>
              </li>
            );
          })}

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
        </>
      ),
    },

    {
      id: "recent-projects",
      label: copy.navigation.recentProjects,
      children: projects.slice(0, 3).map((project) => {
        const href = `/projects/${project.id}`;
        const active = activeProjectId === project.id;
        const isCurrentPage = pathname === href;

        return (
          <li key={project.id}>
            <Link
              href={href}
              className={`${navClass(active)} nav-meta-link`}
              aria-current={isCurrentPage ? "page" : undefined}
              onClick={onNavigate}
            >
              <strong>{project.name}</strong>
              <small>{project.company}</small>
            </Link>
          </li>
        );
      }),
    },

    {
      id: "conversations",
      label: copy.navigation.conversations,
      children: chats.map((chat) => {
        const project = projects.find((item) => item.id === chat.projectId);

        const href = `/chat/${chat.id}`;
        const active = pathname === href;

        return (
          <li key={chat.id}>
            <Link
              href={href}
              className={`${navClass(active)} nav-meta-link`}
              aria-current={active ? "page" : undefined}
              onClick={onNavigate}
            >
              <span>{chat.title}</span>

              <small>
                {project
                  ? `${project.name} · ${chat.createdAt}`
                  : chat.createdAt}
              </small>
            </Link>
          </li>
        );
      }),
    },
  ];
  return (
    <nav className={navbarClass}>
      {navbarSections.map(({ id, label, children }) => (
        <NavbarSection key={id} label={label}>
          {children}
        </NavbarSection>
      ))}
    </nav>
  );
}
