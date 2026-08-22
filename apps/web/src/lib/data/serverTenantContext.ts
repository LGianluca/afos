import { cookies, headers } from "next/headers";
import { AfosHttpError } from "@/lib/api/afosApiClient";
import type { UserRead } from "@/lib/types/api/auth.types";
import type {
  OrganizationList,
  WorkspaceList,
} from "@/lib/types/api/tenancy.types";
import type { ApiErrorResponse } from "@/lib/types/api/system.types";
import { resolveTenantContext } from "./tenantContext";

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

/** Server-side BFF client; AFOS_API_BASE_URL remains private to the BFF. */
export function resolveServerTenantContext() {
  return resolveTenantContext({
    auth: { me: () => request<UserRead>("/v1/auth/me") },
    tenancy: {
      listOrganizations: (cursor) =>
        request<OrganizationList>(listPath("/v1/organizations", cursor)),
      listWorkspaces: (organizationId, cursor) =>
        request<WorkspaceList>(
          listPath(`/v1/organizations/${organizationId}/workspaces`, cursor),
        ),
    },
  });
}
