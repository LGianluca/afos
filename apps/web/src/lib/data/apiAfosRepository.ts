import { afosApi } from "@/lib/api/afosApiClient";
import type { AfosRepository } from "./afosRepository";

/**
 * API-backed adapter for capabilities that have a matching HTTP contract.
 *
 * Projects, chats, shell context, and free-form evaluation do not yet have
 * matching HTTP contracts, so those reads deliberately stay on the injected
 * fallback repository instead of inventing endpoints or wire shapes.
 */
export function createApiAfosRepository(fallback: AfosRepository): AfosRepository {
  return {
    getCurrentUser: () => afosApi.auth.me(),
    listProjects: () => fallback.listProjects(),
    getProject: (id) => fallback.getProject(id),
    listChats: () => fallback.listChats(),
    getChat: (id) => fallback.getChat(id),
    getShellData: () => fallback.getShellData(),
    // TODO: Promote this only when the workspace produces a governed case snapshot.
    evaluatePreEligibility: (request) => fallback.evaluatePreEligibility(request),
  };
}
