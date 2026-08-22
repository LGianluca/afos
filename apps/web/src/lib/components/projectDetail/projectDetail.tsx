"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { afosApi } from "@/lib/api/afosApiClient";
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

  async function rename(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const displayName = name.trim();
    if (!displayName) return;
    setSaving(true);
    try {
      await afosApi.projects.update(organizationId, workspaceId, project.id, {
        display_name: displayName,
      });
      router.refresh();
    } finally {
      setSaving(false);
    }
  }

  async function archive() {
    setSaving(true);
    try {
      await afosApi.projects.archive(organizationId, workspaceId, project.id);
      router.push("/projects");
      router.refresh();
    } finally {
      setSaving(false);
    }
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
    </section>
  );
}
