"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { afosApi, type MutationErrorState } from "@/lib/api/afosApiClient";
import { createMutationController, type RetryAction } from "@/lib/api/mutationController";
import { MutationAlert } from "@/lib/components/mutationAlert/mutationAlert";
import type { DossierView, DocumentMetadataView } from "@/lib/types/viewModels.types";

export function DossierWorkspace({ o, w, p, dossier, documents }: {
  o: string;
  w: string;
  p: string;
  dossier: DossierView;
  documents: DocumentMetadataView[];
}) {
  const router = useRouter();
  const [name, setName] = useState(dossier.name);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MutationErrorState | null>(null);
  const [retry, setRetry] = useState<RetryAction | null>(null);
  const [mutationController] = useState(() =>
    createMutationController({
      onBusy: setBusy,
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
    const action = async () => {
      await afosApi.intake.updateDossier(o, w, p, dossier.id, { display_name: name.trim() });
      router.refresh();
    };
    await runMutation(action);
  }

  async function archiveDossier() {
    const action = async () => {
      await afosApi.intake.archiveDossier(o, w, p, dossier.id);
      router.push(`/projects/${p}/dossiers`);
      router.refresh();
    };
    await runMutation(action);
  }

  async function register(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const payload = {
      display_name: String(data.get("name")),
      media_type: String(data.get("mediaType")),
      byte_size: Number(data.get("byteSize")),
      sha256_digest: String(data.get("sha256")),
    };
    const action = async () => {
      await afosApi.intake.registerDocument(o, w, p, dossier.id, payload);
      form.reset();
      router.refresh();
    };
    await runMutation(action);
  }

  async function archiveDocument(documentId: string) {
    const action = async () => {
      await afosApi.intake.archiveDocument(o, w, p, dossier.id, documentId);
      router.refresh();
    };
    await runMutation(action);
  }

  return (
    <section id="main-content">
      <h1>{dossier.name}</h1>
      <form onSubmit={rename}>
        <label>Nome <input value={name} onChange={(event) => setName(event.target.value)} required maxLength={200} /></label>
        <button disabled={busy}>Rinomina</button>
      </form>
      <button type="button" onClick={archiveDossier} disabled={busy}>Archivia dossier</button>
      <MutationAlert error={error} onRetry={retry ?? undefined} />

      <h2>Valutazione di pre-ammissibilità</h2>
      <p role="status">
        Valutazione non disponibile: il backend non espone ancora la preparazione server-controlled dello snapshot governed.
      </p>

      <h2>Metadati documenti</h2>
      <form onSubmit={register}>
        <label>Nome <input name="name" required maxLength={200} /></label>
        <label>Media type <input name="mediaType" required /></label>
        <label>Byte <input name="byteSize" type="number" min="0" required /></label>
        <label>SHA-256 <input name="sha256" pattern="[0-9a-f]{64}" required /></label>
        <button disabled={busy}>Registra metadati</button>
      </form>
      {documents.length ? <ul>
        {documents.map((document) => (
          <li key={document.id}>
            {document.name} · {document.mediaType} · {document.byteSize} bytes{" "}
            <button type="button" disabled={busy} onClick={() => archiveDocument(document.id)}>Archivia</button>
          </li>
        ))}
      </ul> : <p role="status">Non sono presenti metadati documentali per questo dossier.</p>}
    </section>
  );
}
