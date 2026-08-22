import { CollectionPage } from "@/lib/components/collectionPage/collectionPage";
import { getAfosRepository } from "@/lib/data";
import { copy } from "@/lib/i18n";

export default async function ProjectsPage() {
  const projects = await getAfosRepository().listProjects();
  return (
    <CollectionPage
      eyebrow={copy.projectsPage.eyebrow}
      title={copy.projectsPage.title}
      lede={copy.projectsPage.lede}
      items={projects.map((project) => ({
        id: project.id,
        href: `/projects/${project.id}`,
        title: project.name,
        label: project.status,
        description: project.company,
        detail: project.measure,
        metadata: copy.projectsPage.metadata(
          project.documentCount,
          project.chatCount,
          project.lastActivity,
        ),
      }))}
    />
  );
}
