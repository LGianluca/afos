import { afosApi } from "@/lib/api/afosApiClient";
import type { AfosRepository } from "./afosRepository";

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
    getShellData: async (tenant, projects) => ({
      tenant,
      projects,
      chats: [],
      context: {
        agentPlan: { interpretedRequest: "", steps: [] },
        agents: [],
        documents: [],
        artifacts: [],
      },
    }),
    evaluatePreEligibility: (snapshot) =>
      afosApi.preEligibility.governed({
        schema_version: "afos.pre-eligibility-api-request/v1",
        snapshot,
      }),
  };
}
