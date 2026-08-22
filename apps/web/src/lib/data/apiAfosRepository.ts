import { afosApi } from "@/lib/api/afosApiClient";
import type { AfosRepository, ShellData } from "./afosRepository";

const emptyShellData: ShellData = {
  projects: [],
  chats: [],
  context: {
    agentPlan: { interpretedRequest: "", steps: [] },
    agents: [],
    documents: [],
    artifacts: [],
  },
};

function unsupportedCapability(capability: string): never {
  throw new Error(`${capability} is not available yet`);
}

/**
 * API-backed adapter. Capabilities without a real endpoint return an explicit
 * empty state or fail rather than substituting demo data.
 */
export function createApiAfosRepository(): AfosRepository {
  return {
    getCurrentUser: () => afosApi.auth.me(),
    listProjects: async () => [],
    getProject: async () => undefined,
    listChats: async () => [],
    getChat: async () => undefined,
    getShellData: async () => emptyShellData,
    evaluatePreEligibility: async () =>
      unsupportedCapability("Governed pre-eligibility evaluation"),
  };
}
