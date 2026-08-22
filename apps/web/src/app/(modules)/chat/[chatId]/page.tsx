import { ChatWorkspace } from "@/lib/components/chatWorkspace/chatWorkspace";
import { copy } from "@/lib/i18n";

export default async function ChatPage({
  params,
}: {
  params: Promise<{ chatId: string }>;
}) {
  await params;
  return (
    <ChatWorkspace
      title={copy.chatRoute.newConversation}
      subtitle={copy.chatRoute.orchestrator}
      intro={copy.chatRoute.intro}
      prompts={copy.chatRoute.prompts}
    />
  );
}
