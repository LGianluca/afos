import type { ReactNode } from "react";

export type ProjectStatus =
  | "In analisi"
  | "In preparazione"
  | "In rendicontazione"
  | "Presentato";

export type Project = {
  id: string;
  name: string;
  company: string;
  measure: string;
  status: ProjectStatus;
  documentCount: number;
  chatCount: number;
  lastActivity: string;
  chatId?: string;
};

export type Chat = {
  id: string;
  title: string;
  projectId?: string;
  createdAt: string;
  conversation: { role: "user" | "afos"; messages: MessageProps[] }[];
};

export type Agent = {
  name: string;
  role: string;
  status: "active" | "queued" | "completed" | "waiting";
  activity: string;
  outcome?: string;
  dependsOn?: string;
};

export type WorkspaceDocument = {
  name: string;
  kind: string;
  status: "uploaded" | "verified" | "in_review" | "integration_required" | "missing";
  uploadedAt: string;
  note?: string;
};

export type Artifact = { title: string; summary: string; updatedAt: string };
export type AgentPlan = { interpretedRequest: string; steps: string[] };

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
  chats: Chat[];
  projects: Project[];
}

export interface NavbarSectionConfig {
  id: string;
  label: string;
  children: ReactNode;
}

export interface NavbarProps {
  onNavigate: () => void;
  chats: Chat[];
  projects: Project[];
}

export type Metric = { label: string; value: string };

export type MessageProps =
  | { kind: "text"; text: string }
  | {
      kind: "result";
      title: string;
      note: string;
      status?: string;
      metrics: Metric[];
    }
  | {
      kind: "checklist";
      title: string;
      items: { label: string; done: boolean }[];
    }
  | { kind: "table"; title: string; columns: string[]; rows: string[][] }
  | { kind: "request"; title: string; questions: string[] }
  | { kind: "document"; title: string; name: string; note: string }
  | { kind: "actions"; actions: string[] }
  | { kind: "artifact"; title: string; summary: string };

export interface MessagesProps {
  messages: MessageProps[];
};

export interface ArtifactDialogProps {
  title: string;
  summary: string;
};


export interface ChatHeaderProps {
  title: string;
  subtitle: string;
  project?: { name: string; href: string };
}

export interface ChatWorkspaceProps extends ChatHeaderProps {
  intro: string;
  prompts: readonly string[];
  chat?: Chat;
};


export interface DemoAttachment {
  id: string;
  name: string;
  size: string;
  type: string;
};

export interface MessageComposerProps {
  actionLabel: string;
  id: string;
  label: string;
  rows?: number;
  suggestions?: string[];
  prefill?: string;
  variant?: "default" | "home";
  onSubmit?: (text: string, attachments: DemoAttachment[]) => void;
};

export type UseMessageComposerOptions = Pick<
  MessageComposerProps,
  "onSubmit" | "prefill" | "rows"
>;


export interface PanelFrameProps {
  id: string;
  labelledBy: string;
};

export type ContextPanelTab = "agents" | "documents" | "results";


export type ContextViewProps =
  | (PanelFrameProps & {
      type: "agents";
      agentPlan: AgentPlan;
      agents: Agent[];
    })
  | (PanelFrameProps & {
      type: "documents";
      documents: WorkspaceDocument[];
    })
  | (PanelFrameProps & {
      type: "results";
      artifacts: Artifact[];
      onOpenArtifact: (artifact: Artifact) => void;
    });

export interface CollectionPageItem {
  id: string;
  href: string;
  title: string;
  description: string;
  label?: string;
  detail?: string;
  metadata?: string;
};

export interface CollectionPageProps {
  eyebrow: string;
  title: string;
  lede: string;
  items: readonly CollectionPageItem[];
};
