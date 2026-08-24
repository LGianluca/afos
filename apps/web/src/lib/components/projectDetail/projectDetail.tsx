"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { afosApi, type MutationErrorState } from "@/lib/api/afosApiClient";
import { createMutationController } from "@/lib/api/mutationController";
import { MutationAlert } from "@/lib/components/mutationAlert/mutationAlert";
import Link from "next/link";
import type { ProjectView } from "@/lib/types/viewModels.types";

export function ProjectDetail({
  organizationId,
  workspaceId,
  project,
}: {
  organizationId: string;
  workspaceId: string;
  project: ProjectView;
}) {
  const router = useRouter();
  const [name, setName] = useState(project.name);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<MutationErrorState | null>(null);
  const [retry, setRetry] = useState<(() => Promise<void>) | null>(null);
  const [mutationController] = useState(() =>
    createMutationController({
      onBusy: setSaving,
      onError: setError,
      onRetry: (action) => setRetry(action ? () => action : null),
      onUnauthorized: () => router.push("/landing"),
    }),
  );

  async function runMutation(action: () => Promise<void>) {
    await mutationController.run(action);
  }

  async function rename(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const displayName = name.trim();
    if (!displayName) return;
    await runMutation(async () => {
      await afosApi.projects.update(organizationId, workspaceId, project.id, { display_name: displayName });
      router.refresh();
    });
  }

  async function archive() {
    await runMutation(async () => {
      await afosApi.projects.archive(organizationId, workspaceId, project.id);
      router.push("/projects");
      router.refresh();
    });
  }

  return (
    <section id="main-content">
      <p>{project.status}</p>
      <h1>{project.name}</h1>
      <p>Aggiornato {new Date(project.updatedAt).toLocaleString("it-IT")}</p>
      <Link href={`/projects/${project.id}/dossiers`}>Apri dossier</Link>
      <form onSubmit={rename}>
        <label htmlFor="project-display-name">Nome progetto</label>
        <input
          id="project-display-name"
          value={name}
          maxLength={200}
          onChange={(event) => setName(event.target.value)}
          required
        />
        <button type="submit" disabled={saving}>Rinomina</button>
      </form>
      <button type="button" onClick={archive} disabled={saving}>
        Archivia progetto
      </button>
      <MutationAlert error={error} onRetry={retry ?? undefined} />
    </section>
  );
}
