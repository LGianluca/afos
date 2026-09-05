import type { ConversationRead, MessageRead, TurnList, Page } from "@/lib/types/api/conversations.types";
import { cookies } from "next/headers";
import { AfosHttpError } from "@/lib/api/afosApiClient";
import { getAfosApiBaseUrl } from "@/lib/data/serverAfosConfig";
import type { UserRead } from "@/lib/types/api/auth.types";
import type {
  ProjectList,
  ProjectRead,
} from "@/lib/types/api/projects.types";
import type { ApiErrorResponse } from "@/lib/types/api/system.types";
import type {
  OrganizationList,
  WorkspaceList,
} from "@/lib/types/api/tenancy.types";
import type { DossierList, DossierRead, DocumentList } from "@/lib/types/api/intake.types";
import type { GovernedEvaluationFormRead } from "@/lib/types/api/governedEvaluation.types";

async function request<T>(path: string): Promise<T> {
  const session = (await cookies()).get("afos_session")?.value;
  const response = await fetch(new URL(path.replace(/^\//, ""), getAfosApiBaseUrl()), {
    cache: "no-store",
    headers: {
      Accept: "application/json",
      ...(session ? { Cookie: `afos_session=${encodeURIComponent(session)}` } : {}),
    },
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => undefined);
    throw new AfosHttpError(response.status, payload as ApiErrorResponse | undefined);
  }
  return response.json() as Promise<T>;
}

function listPath(path: string, cursor?: string) {
  if (!cursor) return path;
  return `${path}?${new URLSearchParams({ cursor })}`;
}

export const serverAfosApi = {
  conversations: {
    read: (o: string, w: string, c: string) => request<ConversationRead>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}`),
    list: (o: string, w: string, p: string, cursor?: string) => request<Page<ConversationRead>>(listPath(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/conversations`, cursor)),
    messages: (o: string, w: string, c: string) => request<Page<MessageRead>>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/messages`),
    turns: (o: string, w: string, c: string) => request<TurnList>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/turns`),
  },
  auth: { me: () => request<UserRead>("/v1/auth/me") },
  tenancy: {
    listOrganizations: (cursor?: string) =>
      request<OrganizationList>(listPath("/v1/organizations", cursor)),
    listWorkspaces: (organizationId: string, cursor?: string) =>
      request<WorkspaceList>(
        listPath(`/v1/organizations/${organizationId}/workspaces`, cursor),
      ),
  },
  projects: {
    list: (organizationId: string, workspaceId: string, cursor?: string) =>
      request<ProjectList>(
        listPath(
          `/v1/organizations/${organizationId}/workspaces/${workspaceId}/projects`,
          cursor,
        ),
      ),
    read: (organizationId: string, workspaceId: string, projectId: string) =>
      request<ProjectRead>(
        `/v1/organizations/${organizationId}/workspaces/${workspaceId}/projects/${projectId}`,
      ),
  },
  intake: {
    listDossiers: (o: string, w: string, p: string, cursor?: string) => request<DossierList>(listPath(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers`, cursor)),
    readDossier: (o: string, w: string, p: string, d: string) => request<DossierRead>(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers/${d}`),
    listDocuments: (o: string, w: string, p: string, d: string, cursor?: string) => request<DocumentList>(listPath(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers/${d}/documents`, cursor)),
  },
  governedEvaluation: {
    readForm: (o: string, w: string, p: string, d: string) => request<GovernedEvaluationFormRead>(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers/${d}/governed-evaluation/form`),
  },
};
