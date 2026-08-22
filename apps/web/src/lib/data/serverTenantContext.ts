import { serverAfosApi } from "./serverAfosApi";
import { resolveTenantContext } from "./tenantContext";

/** Server-side BFF client; AFOS_API_BASE_URL remains private to the BFF. */
export function resolveServerTenantContext() {
  return resolveTenantContext(serverAfosApi);
}
