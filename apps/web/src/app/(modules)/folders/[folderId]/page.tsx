import { ChatWorkspace } from "@/lib/components/chatWorkspace/chatWorkspace";
import { copy, findOperationalFolder } from "@/lib/i18n";
import { notFound } from "next/navigation";

export default async function FolderPage({
  params,
}: {
  params: Promise<{ folderId: string }>;
}) {
  const { folderId } = await params;
  const folder = findOperationalFolder(folderId);
  if (!folder) notFound();
  return (
    <ChatWorkspace
      title={folder.name}
      subtitle={copy.folders.subtitle}
      intro={folder.intro}
      prompts={folder.prompts}
    />
  );
}
