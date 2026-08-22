import type { UserRead } from "@/lib/types/api/auth.types";
import type {
  Agent,
  AgentPlan,
  Artifact,
  Chat,
  Project,
  WorkspaceDocument,
} from "@/lib/types/ui.types";
import type { GovernedPreEligibilityOutcome } from "@/lib/types/api/preEligibility.types";
import type { TenantContext } from "./tenantContext";

export interface WorkspaceContextData {
  agentPlan: AgentPlan;
  agents: Agent[];
  documents: WorkspaceDocument[];
  artifacts: Artifact[];
}

export interface ShellData {
  tenant: TenantContext;
  projects: Project[];
  chats: Chat[];
  context: WorkspaceContextData;
}

export interface AfosRepository {
  getCurrentUser(): Promise<UserRead>;
  listProjects(): Promise<Project[]>;
  getProject(id: string): Promise<Project | undefined>;
  listChats(): Promise<Chat[]>;
  getChat(id: string): Promise<Chat | undefined>;
  getShellData(tenant: TenantContext): Promise<ShellData>;
  evaluatePreEligibility(request: string): Promise<GovernedPreEligibilityOutcome>;
}
