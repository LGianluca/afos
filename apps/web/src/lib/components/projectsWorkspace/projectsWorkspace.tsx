"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { afosApi, type MutationErrorState } from "@/lib/api/afosApiClient";
import { createMutationController } from "@/lib/api/mutationController";
import { MutationAlert } from "@/lib/components/mutationAlert/mutationAlert";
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
  const [error, setError] = useState<MutationErrorState | null>(null);
  const [retry, setRetry] = useState<(() => Promise<void>) | null>(null);
  const [mutationController] = useState(() =>
    createMutationController({
      onBusy: setSubmitting,
      onError: setError,
      onRetry: (action) => setRetry(action ? () => action : null),
      onUnauthorized: () => router.push("/landing"),
    }),
  );

  async function performCreate(displayName: string) {
    await mutationController.run(async () => {
      const project = await afosApi.projects.create(organizationId, workspaceId, {
        display_name: displayName,
      });
      setName("");
      router.push(`/projects/${project.project_id}`);
      router.refresh();
    });
  }

  async function createProject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const displayName = name.trim();
    if (displayName) await performCreate(displayName);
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
      <MutationAlert error={error} onRetry={retry ?? undefined} />
      <CollectionPage
        eyebrow={copy.projectsPage.eyebrow}
        title={copy.projectsPage.title}
        lede={copy.projectsPage.lede}
        emptyMessage={copy.projectsPage.empty}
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
