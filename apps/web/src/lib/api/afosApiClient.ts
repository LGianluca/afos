import type {
  LoginRequest,
  LoginResponse,
  RegistrationRequest,
  UserRead,
} from "@/lib/types/api/auth.types";
import type {
  GovernedPreEligibilityRequest,
  LegacyPreEligibilityOutcome,
  LegacyPreEligibilityRequest,
  GovernedPreEligibilityOutcome,
} from "@/lib/types/api/preEligibility.types";
import type {
  ApiErrorResponse,
  HealthResponse,
} from "@/lib/types/api/system.types";
import type {
  OrganizationList,
  WorkspaceList,
} from "@/lib/types/api/tenancy.types";
import type {
  CreateProjectRequest,
  ProjectList,
  ProjectRead,
  UpdateProjectRequest,
} from "@/lib/types/api/projects.types";

const API_PREFIX = "/api/afos";

export class AfosHttpError extends Error {
  constructor(
    readonly status: number,
    readonly payload?: ApiErrorResponse,
  ) {
    super(payload?.message ?? `AFOS API request failed (${status})`);
    this.name = "AfosHttpError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_PREFIX}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      Accept: "application/json",
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => undefined);
    throw new AfosHttpError(
      response.status,
      payload as ApiErrorResponse | undefined,
    );
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

function post<T>(path: string, payload?: object) {
  return request<T>(path, {
    method: "POST",
    body: payload ? JSON.stringify(payload) : undefined,
  });
}

function patch<T>(path: string, payload: object) {
  return request<T>(path, { method: "PATCH", body: JSON.stringify(payload) });
}

function remove(path: string) {
  return request<void>(path, { method: "DELETE" });
}

function listPath(path: string, cursor?: string) {
  if (!cursor) return path;
  return `${path}?${new URLSearchParams({ cursor })}`;
}

export const afosApi = {
  health: () => request<HealthResponse>("/health"),
  auth: {
    register: (payload: RegistrationRequest) =>
      post<UserRead>("/v1/auth/register", payload),
    login: (payload: LoginRequest) =>
      post<LoginResponse>("/v1/auth/login", payload),
    logout: () => post<void>("/v1/auth/logout"),
    me: () => request<UserRead>("/v1/auth/me"),
  },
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
    create: (organizationId: string, workspaceId: string, payload: CreateProjectRequest) =>
      post<ProjectRead>(
        `/v1/organizations/${organizationId}/workspaces/${workspaceId}/projects`,
        payload,
      ),
    read: (organizationId: string, workspaceId: string, projectId: string) =>
      request<ProjectRead>(
        `/v1/organizations/${organizationId}/workspaces/${workspaceId}/projects/${projectId}`,
      ),
    update: (
      organizationId: string,
      workspaceId: string,
      projectId: string,
      payload: UpdateProjectRequest,
    ) =>
      patch<ProjectRead>(
        `/v1/organizations/${organizationId}/workspaces/${workspaceId}/projects/${projectId}`,
        payload,
      ),
    archive: (organizationId: string, workspaceId: string, projectId: string) =>
      remove(
        `/v1/organizations/${organizationId}/workspaces/${workspaceId}/projects/${projectId}`,
      ),
  },
  preEligibility: {
    legacy: (payload: LegacyPreEligibilityRequest) =>
      post<LegacyPreEligibilityOutcome>(
        "/v1/pre-eligibility/dossiers",
        payload,
      ),
    governed: (payload: GovernedPreEligibilityRequest) =>
      post<GovernedPreEligibilityOutcome>(
        "/v2/pre-eligibility/dossiers",
        payload,
      ),
  },
};
