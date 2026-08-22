import { ChatWorkspace } from "@/lib/components/chatWorkspace/chatWorkspace";
import { getAfosRepository } from "@/lib/data";
import { copy } from "@/lib/i18n";

export default async function ChatPage({
  params,
  searchParams,
}: {
  params: Promise<{ chatId: string }>;
  searchParams: Promise<{ request?: string }>;
}) {
  const { chatId } = await params;
  const { request } = await searchParams;
  const repository = getAfosRepository();
  const chat = await repository.getChat(chatId);
  const project = chat?.projectId
    ? await repository.getProject(chat.projectId)
    : undefined;
  const demoChat = request
    ? {
        id: "demo",
        title: request,
        createdAt: copy.chatRoute.now,
        conversation: [
          {
            role: "user" as const,
            messages: [{ kind: "text" as const, text: request }],
          },
        ],
      }
    : undefined;
  return (
    <ChatWorkspace
      chat={chat ?? demoChat}
      project={
        project
          ? { name: project.name, href: `/projects/${project.id}` }
          : undefined
      }
      title={chat?.title ?? request ?? copy.chatRoute.newConversation}
      subtitle={
        project
          ? `${project.company} · ${project.measure}`
          : copy.chatRoute.orchestrator
      }
      intro={copy.chatRoute.intro}
      prompts={copy.chatRoute.prompts}
    />
  );
}
