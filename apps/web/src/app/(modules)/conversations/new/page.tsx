import { NewConversation } from "@/lib/components/conversationWorkspace/conversationWorkspace";
import { resolveServerTenantContext } from "@/lib/data/serverTenantContext";

export default async function NewConversationPage() {
  const tenant = await resolveServerTenantContext();
  if (tenant.kind !== "ready") return <section><h1>Nuova conversazione</h1><p>Per iniziare serve un workspace accessibile. Contatta il responsabile del tuo team.</p></section>;
  return <section><h1>Nuova conversazione</h1><p>Inizia dal tuo progetto. Non serve un dossier per conversare.</p>
    <NewConversation organizationId={tenant.organization.organization_id} workspaceId={tenant.workspace.workspace_id} />
  </section>;
}
