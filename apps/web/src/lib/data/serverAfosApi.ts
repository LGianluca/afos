import { cookies, headers } from "next/headers";
import { AfosHttpError } from "@/lib/api/afosApiClient";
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

function originFromRequest(requestHeaders: Headers) {
  const host = requestHeaders.get("x-forwarded-host") ?? requestHeaders.get("host");
  if (!host) throw new Error("AFOS BFF origin is unavailable");
  const protocol = requestHeaders.get("x-forwarded-proto") ?? "http";
  return `${protocol}://${host}`;
}

async function request<T>(path: string): Promise<T> {
  const requestHeaders = await headers();
  const session = (await cookies()).get("afos_session")?.value;
  const response = await fetch(`${originFromRequest(requestHeaders)}/api/afos${path}`, {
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
};
