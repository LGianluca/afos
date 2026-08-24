import "server-only";

import { cache } from "react";
import { toProjectView } from "@/lib/adapters/projects.adapter";
import type { ProjectView } from "@/lib/types/viewModels.types";
import { serverAfosApi } from "./serverAfosApi";
import { listAllPages } from "./tenantContext";

/** Shared only within one React server render; no tenant data is persisted globally. */
export const loadServerProjects = cache(
  async (organizationId: string, workspaceId: string): Promise<ProjectView[]> =>
    (
      await listAllPages((cursor) =>
        serverAfosApi.projects.list(organizationId, workspaceId, cursor),
      )
    ).map(toProjectView),
);
