import { ChatWorkspace } from "@/lib/components/chatWorkspace/chatWorkspace";
import { getAfosRepository } from "@/lib/data";
import { copy } from "@/lib/i18n";
import { notFound } from "next/navigation";

export default async function ProjectPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  const repository = getAfosRepository();
  const project = await repository.getProject(projectId);
  if (!project) notFound();
  const chat = project.chatId
    ? await repository.getChat(project.chatId)
    : undefined;
  return (
    <ChatWorkspace
      chat={chat}
      project={{ name: project.name, href: `/projects/${project.id}` }}
      title={project.name}
      subtitle={`${project.company} · ${project.measure} · ${project.status}`}
      intro={copy.projectRoute.intro}
      prompts={copy.projectRoute.prompts}
    />
  );
}
