import type { UserRead } from "@/lib/types/api/auth.types";
import type {
  Agent,
  AgentPlan,
  Artifact,
  Chat,
  WorkspaceDocument,
} from "@/lib/types/ui.types";
import type { ProjectView } from "@/lib/types/viewModels.types";
import type { GovernedPreEligibilityOutcome } from "@/lib/types/api/preEligibility.types";
import type { TenantContext } from "./tenantContext";
import type { PreEligibilityCaseSnapshot } from "@/lib/types/caseSnapshot.types";

export interface WorkspaceContextData {
  agentPlan: AgentPlan;
  agents: Agent[];
  documents: WorkspaceDocument[];
  artifacts: Artifact[];
}

export interface ShellData {
  tenant: TenantContext;
  projects: ProjectView[];
  chats: Chat[];
  context: WorkspaceContextData;
}

export interface AfosRepository {
  getCurrentUser(): Promise<UserRead>;
  listProjects(): Promise<ProjectView[]>;
  getProject(id: string): Promise<ProjectView | undefined>;
  listChats(): Promise<Chat[]>;
  getChat(id: string): Promise<Chat | undefined>;
  getShellData(tenant: TenantContext, projects: ProjectView[]): Promise<ShellData>;
  evaluatePreEligibility(snapshot: PreEligibilityCaseSnapshot): Promise<GovernedPreEligibilityOutcome>;
}
