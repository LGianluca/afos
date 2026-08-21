export type Folder = {
  id: string;
  name: string;
  intro: string;
  prompts: readonly string[];
};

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

export type Metric = { label: string; value: string };

export type MessageProps =
  | { kind: "text"; text: string }
  | { kind: "result"; title: string; note: string; status?: string; metrics: Metric[] }
  | { kind: "checklist"; title: string; items: { label: string; done: boolean }[] }
  | { kind: "table"; title: string; columns: string[]; rows: string[][] }
  | { kind: "request"; title: string; questions: string[] }
  | { kind: "document"; title: string; name: string; note: string }
  | { kind: "actions"; actions: string[] }
  | { kind: "artifact"; title: string; summary: string };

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

export type DocumentStatus =
  | "uploaded"
  | "verified"
  | "in_review"
  | "integration_required"
  | "missing";

export type WorkspaceDocument = {
  name: string;
  kind: string;
  status: DocumentStatus;
  uploadedAt: string;
  note?: string;
};

export type Artifact = { title: string; summary: string; updatedAt: string };
export type AgentPlan = { interpretedRequest: string; steps: string[] };
