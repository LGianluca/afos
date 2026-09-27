"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { afosApi, toMutationErrorState, type MutationErrorState } from "@/lib/api/afosApiClient";
import { MutationAlert } from "@/lib/components/mutationAlert/mutationAlert";
import type { DossierList } from "@/lib/types/api/intake.types";
import type { ConversationDocumentScope, EvaluationValueType } from "@/lib/types/api/conversationEvaluation.types";
import styles from "./conversationWorkspace.module.scss";

type Scope = readonly [string, string, string];
export type DocumentDraft = { document_id: string; page: string; value: string; quote: string; human_verified: boolean };
export const emptyDocumentDraft = (): DocumentDraft => ({ document_id: "", page: "", value: "", quote: "", human_verified: false });
export const documentDraftReady = (value: DocumentDraft) => Boolean(value.document_id && value.value.trim() && value.quote.trim() && value.human_verified && /^\d{1,6}$/.test(value.page) && Number(value.page) >= 1 && Number(value.page) <= 100000);

export function EvaluationDossierPicker({ scope, projectId, active, value, disabled, onChange }: {
  scope: Scope; projectId: string; active: boolean; value: string; disabled: boolean; onChange: (value: string) => void;
}) {
  const [page, setPage] = useState<DossierList | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MutationErrorState | null>(null);
  const [reload, setReload] = useState(0);
  const reads = useRef(0);
  const [o, w] = scope;
  useEffect(() => {
    if (!active) return;
    const id = ++reads.current; setBusy(true); setError(null);
    void afosApi.intake.listDossiers(o, w, projectId)
      .then(next => { if (reads.current === id) setPage(next); })
      .catch(e => { if (reads.current === id) setError(toMutationErrorState(e)); })
      .finally(() => { if (reads.current === id) setBusy(false); });
    return () => { reads.current += 1; };
  }, [o, w, projectId, active, reload]);
  const options = page?.items.filter(item => item.status === "ACTIVE") ?? [];
  return <div className={styles.factForm}>
    <label>Dossier del progetto da cui usare i PDF<select value={value} disabled={disabled || busy} onChange={event => onChange(event.target.value)}>
      <option value="">Senza documenti</option>
      {value && !options.some(item => item.dossier_id === value) && <option value={value}>Dossier selezionato: ricarica per verificarne lo stato</option>}
      {options.map(item => <option key={item.dossier_id} value={item.dossier_id}>{item.display_name}</option>)}
    </select></label>
    {busy && <p role="status">Lettura dei dossier…</p>}
    <MutationAlert error={error} />
    <div className={styles.factActions}>
      <button type="button" disabled={disabled || busy} onClick={() => setReload(current => current + 1)}>Aggiorna elenco dossier</button>
      {page?.next_cursor && <button type="button" disabled={disabled || busy} onClick={async () => {
        const id = ++reads.current; setBusy(true); setError(null);
        try { const next = await afosApi.intake.listDossiers(o, w, projectId, page.next_cursor!);
          if (reads.current === id) setPage(current => ({ ...next, items: [...(current?.items ?? []), ...next.items] }));
        } catch (e) { if (reads.current === id) setError(toMutationErrorState(e)); }
        finally { if (reads.current === id) setBusy(false); }
      }}>Altri dossier</button>}
      <Link href={`/projects/${projectId}/dossiers`} target="_blank" rel="noopener noreferrer">Gestisci dossier e carica PDF</Link>
    </div>
  </div>;
}

export function DocumentEvidenceEditor({ scope, projectId, documentScope, valueType, value, disabled, onChange }: {
  scope: Scope; projectId: string; documentScope: ConversationDocumentScope | null;
  valueType: EvaluationValueType; value?: DocumentDraft; disabled: boolean;
  onChange: (patch: Partial<DocumentDraft> | null) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MutationErrorState | null>(null);
  const [link, setLink] = useState<{ url: string; expires: string } | null>(null);
  const reads = useRef(0);
  const document = documentScope?.documents.find(item => item.document_id === value?.document_id);
  const [o, w] = scope;
  useEffect(() => {
    reads.current += 1; setLink(null); setError(null); setBusy(false);
    return () => { reads.current += 1; };
  }, [o, w, projectId, document?.document_id, document?.revision, document?.sha256_digest]);
  function update(patch: Partial<DocumentDraft>) { onChange({ ...patch, human_verified: false }); }
  async function prepareDownload() {
    if (!document || !documentScope || busy) return;
    const id = ++reads.current; setBusy(true); setError(null); setLink(null);
    try {
      const result = await afosApi.intake.downloadDocument(o, w, projectId, documentScope.dossier_id, document.document_id);
      if (reads.current !== id) return;
      if (result.document.document_id !== document.document_id || result.document.status !== "AVAILABLE" ||
          result.document.dossier_id !== documentScope.dossier_id || result.document.revision !== document.revision ||
          result.document.sha256_digest !== document.sha256_digest) {
        onChange({ human_verified: false });
        setError({ kind: "CONFLICT", message: "Il documento è cambiato. Ricarica i dati della valutazione.", retryable: false });
        return;
      }
      if (!["https:", "http:"].includes(new URL(result.download_url).protocol)) throw new Error();
      setLink({ url: result.download_url, expires: result.download_expires_at });
    } catch (e) { if (reads.current === id) setError(toMutationErrorState(e)); }
    finally { if (reads.current === id) setBusy(false); }
  }
  if (!value) return <button type="button" disabled={disabled || !documentScope?.documents.length} onClick={() => onChange(emptyDocumentDraft())}>Usa un PDF verificato</button>;
  return <div className={styles.factForm}>
    <label>PDF da usare<select value={value.document_id} required onChange={event => update({ document_id: event.target.value, page: "", value: "", quote: "" })} disabled={disabled}>
      <option value="">Seleziona un PDF</option>{documentScope?.documents.map(item => <option key={item.document_id} value={item.document_id}>{item.display_name}</option>)}
    </select></label>
    {document && <>
      <button type="button" disabled={disabled || busy} onClick={() => void prepareDownload()}>{busy ? "Preparazione apertura…" : "Prepara apertura PDF"}</button>
      {link && <a href={link.url} target="_blank" rel="noopener noreferrer">Apri PDF · link valido fino alle {new Date(link.expires).toLocaleTimeString("it-IT", { timeZone: "Europe/Rome" })}</a>}
      <details><summary>Identità del documento</summary><p>{document.display_name} · revisione registrazione {document.revision}</p><p>SHA-256: {document.sha256_digest}</p></details>
    </>}
    <MutationAlert error={error} />
    <label>Pagina del PDF<input type="number" min="1" max="100000" step="1" required value={value.page} disabled={disabled} onChange={event => update({ page: event.target.value })} /></label>
    <label>Estratto verificato alla pagina indicata<textarea rows={3} maxLength={1600} required value={value.quote} disabled={disabled} onChange={event => update({ quote: event.target.value })} /></label>
    <label>Valore per questo requisito{valueType === "boolean" ? <select value={value.value} required disabled={disabled} onChange={event => update({ value: event.target.value })}><option value="">Seleziona</option><option value="true">Sì</option><option value="false">No</option></select>
      : <input type={valueType === "date" ? "date" : "text"} maxLength={1600} required value={value.value} disabled={disabled} onChange={event => update({ value: event.target.value })} />}</label>
    {valueType === "decimal" && <p>Usa il punto decimale e verifica valuta, unità e trattamento IVA richiesti dalla regola.</p>}
    <p>Pagina, estratto e corrispondenza del valore sono verificati da te. AFOS conserva la tua verifica e i riferimenti, senza estrarre o confrontare automaticamente il testo del PDF.</p>
    <label className={styles.factCheck}><input type="checkbox" checked={value.human_verified} disabled={disabled || !document || !value.page || !value.quote.trim() || !value.value.trim()} onChange={event => onChange({ human_verified: event.target.checked })} />Ho aperto questo PDF e verificato pagina, estratto e valore.</label>
    <button type="button" disabled={disabled} onClick={() => onChange(null)}>Non fornire questo fatto</button>
  </div>;
}
