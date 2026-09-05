import { notFound } from "next/navigation";
import { ConversationWorkspace } from "@/lib/components/conversationWorkspace/conversationWorkspace";
import { resolveServerTenantContext } from "@/lib/data/serverTenantContext";
import { serverAfosApi } from "@/lib/data/serverAfosApi";

export default async function ConversationPage({ params }: {
  params: Promise<{ projectId: string; conversationId: string }>;
}) {
  const { projectId, conversationId } = await params;
  const tenant = await resolveServerTenantContext();
  if (tenant.kind !== "ready") notFound();
  const scope = [tenant.organization.organization_id, tenant.workspace.workspace_id, conversationId] as const;
  const conversation = await serverAfosApi.conversations.read(...scope);
  if (conversation.project_id !== projectId) notFound();
  const [messages, turns] = await Promise.all([
    serverAfosApi.conversations.messages(...scope), serverAfosApi.conversations.turns(...scope),
  ]);
  return <ConversationWorkspace key={conversationId} organizationId={scope[0]} workspaceId={scope[1]}
    conversation={conversation} initialMessages={messages} initialTurns={turns} />;
}
