import type { ReactNode } from "react";
import type { ProjectView } from "./viewModels.types";

export interface NavbarSectionProps {
  label: string;
  children: ReactNode;
}

export interface BrandProps {
  size?: number;
  onNavigate?: () => void;
}

export interface SidebarProps {
  open: boolean;
  onNavigate: () => void;
  projects: ProjectView[];
}

export interface NavbarSectionConfig {
  id: string;
  label: string;
  children: ReactNode;
}

export interface NavbarProps {
  onNavigate: () => void;
  projects: ProjectView[];
}

export interface CollectionPageItem {
  id: string;
  href: string;
  title: string;
  description: string;
  label?: string;
  detail?: string;
  metadata?: string;
}

export interface CollectionPageProps {
  eyebrow: string;
  title: string;
  lede: string;
  items: readonly CollectionPageItem[];
  emptyMessage: string;
}
