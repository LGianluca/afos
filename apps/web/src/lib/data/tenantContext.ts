import type { UserRead } from "@/lib/types/api/auth.types";
import type {
  OrganizationList,
  OrganizationRead,
  WorkspaceList,
  WorkspaceRead,
} from "@/lib/types/api/tenancy.types";

export type TenantContext =
  | {
      kind: "ready";
      user: UserRead;
      organization: OrganizationRead;
      workspace: WorkspaceRead;
    }
  | { kind: "no-organization"; user: UserRead }
  | {
      kind: "no-workspace";
      user: UserRead;
      organization: OrganizationRead;
    };

export interface TenantContextApi {
  auth: { me(): Promise<UserRead> };
  tenancy: {
    listOrganizations(cursor?: string): Promise<OrganizationList>;
    listWorkspaces(
      organizationId: string,
      cursor?: string,
    ): Promise<WorkspaceList>;
  };
}

export async function listAllPages<T extends { items: unknown[]; next_cursor: string | null }>(
  listPage: (cursor?: string) => Promise<T>,
): Promise<T["items"]> {
  const items: T["items"][number][] = [];
  const seenCursors = new Set<string>();
  let cursor: string | undefined;

  do {
    const page = await listPage(cursor);
    items.push(...page.items);
    cursor = page.next_cursor ?? undefined;
    if (cursor && seenCursors.has(cursor)) {
      throw new Error("AFOS tenancy pagination returned a repeated cursor");
    }
    if (cursor) seenCursors.add(cursor);
  } while (cursor);

  return items as T["items"];
}

/** Deterministically selects the first accessible active tenant pair. */
export async function resolveTenantContext(
  api: TenantContextApi,
): Promise<TenantContext> {
  const user = await api.auth.me();
  const organizations = await listAllPages((cursor) => api.tenancy.listOrganizations(cursor));
  const organization = organizations.find((item) => item.status === "ACTIVE");
  if (!organization) return { kind: "no-organization", user };

  const workspaces = await listAllPages((cursor) =>
    api.tenancy.listWorkspaces(organization.organization_id, cursor),
  );
  const workspace = workspaces.find((item) => item.status === "ACTIVE");
  if (!workspace) return { kind: "no-workspace", user, organization };

  return { kind: "ready", user, organization, workspace };
}
