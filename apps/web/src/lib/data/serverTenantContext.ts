import "server-only";

import { cache } from "react";
import { serverAfosApi } from "./serverAfosApi";
import { resolveTenantContext } from "./tenantContext";

/** React scopes this memoization to the current server render/request. */
export const resolveServerTenantContext = cache(() =>
  resolveTenantContext(serverAfosApi),
);
