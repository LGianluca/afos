"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { afosApi, type MutationErrorState } from "@/lib/api/afosApiClient";
import { createMutationController } from "@/lib/api/mutationController";
import { MutationAlert } from "@/lib/components/mutationAlert/mutationAlert";

export function NewDossier({ o, w, p }: { o: string; w: string; p: string }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MutationErrorState | null>(null);
  const [retry, setRetry] = useState<(() => Promise<void>) | null>(null);
  const router = useRouter();
  const [mutationController] = useState(() =>
    createMutationController({
      onBusy: setBusy,
      onError: setError,
      onRetry: (action) => setRetry(action ? () => action : null),
      onUnauthorized: () => router.push("/landing"),
    }),
  );

  async function performCreate(displayName: string) {
    await mutationController.run(async () => {
      const dossier = await afosApi.intake.createDossier(o, w, p, { display_name: displayName });
      router.push(`/projects/${p}/dossiers/${dossier.dossier_id}`);
      router.refresh();
    });
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await performCreate(name.trim());
  }

  return (
    <section id="main-content">
      <form onSubmit={submit}>
        <h1>Nuovo dossier</h1>
        <label>Nome <input value={name} onChange={(event) => setName(event.target.value)} required maxLength={200} /></label>
        <button disabled={busy}>Crea</button>
      </form>
      <MutationAlert error={error} onRetry={retry ?? undefined} />
    </section>
  );
}
