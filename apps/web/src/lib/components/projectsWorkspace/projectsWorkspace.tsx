"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { afosApi } from "@/lib/api/afosApiClient";
import { CollectionPage } from "@/lib/components/collectionPage/collectionPage";
import type { ProjectView } from "@/lib/types/viewModels.types";
import { copy } from "@/lib/i18n";

export function ProjectsWorkspace({
  organizationId,
  workspaceId,
  initialProjects,
}: {
  organizationId: string;
  workspaceId: string;
  initialProjects: ProjectView[];
}) {
  const router = useRouter();
  const [name, setName] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function createProject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const displayName = name.trim();
    if (!displayName) return;
    setSubmitting(true);
    try {
      const project = await afosApi.projects.create(organizationId, workspaceId, {
        display_name: displayName,
      });
      setName("");
      router.push(`/projects/${project.project_id}`);
      router.refresh();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <form onSubmit={createProject}>
        <label htmlFor="project-name">Nuovo progetto</label>
        <input
          id="project-name"
          value={name}
          maxLength={200}
          onChange={(event) => setName(event.target.value)}
          required
        />
        <button type="submit" disabled={submitting}>
          Crea progetto
        </button>
      </form>
      <CollectionPage
        eyebrow={copy.projectsPage.eyebrow}
        title={copy.projectsPage.title}
        lede={copy.projectsPage.lede}
        items={initialProjects.map((project) => ({
          id: project.id,
          href: `/projects/${project.id}`,
          title: project.name,
          label: project.status,
          description: `Aggiornato ${new Date(project.updatedAt).toLocaleString("it-IT")}`,
        }))}
      />
    </>
  );
}
