"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { afosApi, AfosHttpError, toMutationErrorState, type MutationErrorState } from "@/lib/api/afosApiClient";
import { MutationAlert } from "@/lib/components/mutationAlert/mutationAlert";
import type { ConversationDossierRelease, ConversationDossierReleases, ReleaseConversationDossierRequest } from "@/lib/types/api/conversationDossierRelease.types";
import styles from "./conversationWorkspace.module.scss";

type Scope = readonly [string, string, string];
const date = (value: string) => new Date(value).toLocaleString("it-IT", { timeZone: "Europe/Rome" });

export function DossierRelease({ scope, evaluationId, reviewRevision, blocked }: {
  scope: Scope; evaluationId: string; reviewRevision: number; blocked: boolean;
}) {
  const [page, setPage] = useState<ConversationDossierReleases | null>(null);
  const [loading, setLoading] = useState(false); const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MutationErrorState | null>(null); const [stale, setStale] = useState(false);
  const [notes, setNotes] = useState(""); const [confirmed, setConfirmed] = useState(false);
  const [pending, setPending] = useState<ReleaseConversationDossierRequest | null>(null);
  const [saved, setSaved] = useState<ConversationDossierRelease | null>(null);
  const [download, setDownload] = useState<string | null>(null); const [reload, setReload] = useState(0);
  const reads = useRef(0); const downloads = useRef(0); const inFlight = useRef(false); const mounted = useRef(true);
  const unresolved = useRef(false);
  const [o, w, c] = scope;
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; reads.current += 1; downloads.current += 1; }; }, []);
  useEffect(() => {
    downloads.current += 1; setDownload(null);
    if (unresolved.current || inFlight.current) return;
    const id = ++reads.current; setLoading(true); setError(null); setStale(true); setConfirmed(false);
    void afosApi.conversations.dossierReleases(o, w, c, evaluationId)
      .then(value => { if (mounted.current && reads.current === id) { setPage(value); setNotes(""); setStale(false); } })
      .catch(e => { if (mounted.current && reads.current === id) setError(toMutationErrorState(e)); })
      .finally(() => { if (mounted.current && reads.current === id) setLoading(false); });
    return () => { reads.current += 1; };
  }, [o, w, c, evaluationId, reviewRevision, reload]);
  const disabled = blocked || loading || busy || pending !== null || stale || !page?.can_release;

  async function release() {
    if (inFlight.current || loading || (!pending && (disabled || !page?.review_id || !notes.trim() || !confirmed))) return;
    const payload: ReleaseConversationDossierRequest = pending ?? {
      idempotency_key: crypto.randomUUID(), review_id: page!.review_id!,
      content_sha256: page!.content_sha256, notes, human_confirmed: true,
    };
    inFlight.current = true; unresolved.current = true; setBusy(true); setPending(payload); setError(null); setSaved(null);
    try {
      const result = await afosApi.conversations.releaseDossier(...scope, evaluationId, payload);
      unresolved.current = false;
      if (mounted.current) { setSaved(result); setPending(null); setConfirmed(false); setStale(true); }
    } catch (e) {
      if (mounted.current) {
        if (e instanceof AfosHttpError && [400, 401, 403, 404, 409, 413, 415].includes(e.status)) {
          unresolved.current = false;
          setPending(null); setConfirmed(false); setStale(true);
        }
        setError(toMutationErrorState(e));
      }
    } finally { inFlight.current = false; if (mounted.current) setBusy(false); }
  }

  async function downloadFile(item: ConversationDossierRelease) {
    if (download !== null || blocked || loading || busy || pending || stale) return;
    const id = ++downloads.current; setDownload(item.release_id); setError(null);
    try {
      const file = await afosApi.conversations.dossierFile(...scope, evaluationId, item.release_id);
      if (!mounted.current || downloads.current !== id) return;
      const bytes = new TextEncoder().encode(file.content);
      const digest = await crypto.subtle.digest("SHA-256", bytes);
      if (!mounted.current || downloads.current !== id) return;
      const hash = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
      if (hash !== file.export_sha256 || hash !== item.export_sha256 || file.filename !== `AFOS-dossier-${item.release_id}.html` || file.media_type !== "text/html;charset=utf-8") throw new Error();
      const url = URL.createObjectURL(new Blob([bytes], { type: file.media_type }));
      const link = document.createElement("a"); link.href = url; link.download = file.filename;
      document.body.appendChild(link); link.click(); link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      if (mounted.current && downloads.current === id) { setError(toMutationErrorState(e)); setStale(true); }
    } finally { if (mounted.current && downloads.current === id) setDownload(null); }
  }
  function submit(event: FormEvent) { event.preventDefault(); void release(); }

  return <section className={styles.factCard} aria-label="Rilascio e copia esportabile">
    <h4>Rilascio e copia esportabile</h4><MutationAlert error={error} />
    {loading && <p role="status">Lettura dello stato dei rilasci…</p>}
    <p>Il rilascio produce una copia HTML autonoma. Dopo il download puoi aprirla nel browser e usare Stampa → Salva come PDF. AFOS non invia il documento a destinatari esterni.</p>
    <p>Ogni rilascio richiede una revisione interna completata. Una nuova revisione o l'archiviazione del progetto impedisce nuovi download della copia precedente; i file già scaricati restano in possesso di chi li ha ricevuti.</p>
    <form className={styles.factForm} onSubmit={submit}>
      <label>Note e finalità del rilascio<textarea rows={3} maxLength={2000} value={notes} required disabled={disabled} onChange={event => { setNotes(event.target.value); setConfirmed(false); }} /></label>
      <label className={styles.factCheck}><input type="checkbox" checked={confirmed} disabled={disabled} onChange={event => setConfirmed(event.target.checked)} />Ho verificato il dossier e la revisione completata. Autorizzo la produzione della copia per uso esterno, mantenendo esito e limiti riportati.</label>
      <button type="submit" disabled={disabled || !notes.trim() || !confirmed}>{busy ? "Registrazione rilascio…" : "Rilascia e prepara copia"}</button>
    </form>
    {page && !page.can_release && <p>Per un nuovo rilascio servono progetto attivo, permessi di modifica e una revisione completata per cui non sia già stata prodotta una copia.</p>}
    {saved && <p role="status">Rilascio registrato da {saved.actor_display_name} il {date(saved.created_at)}. Aggiorna lo stato per scaricare la copia.</p>}
    {pending && !busy && <><p>Salvataggio non confermato. Riprova la stessa richiesta; se lasci la pagina, consulta lo storico prima di creare un nuovo rilascio.</p><button type="button" onClick={() => void release()}>Riprova lo stesso rilascio</button></>}
    <button type="button" disabled={loading || busy || pending !== null} onClick={() => setReload(value => value + 1)}>Aggiorna stato e rilasci</button>
    {stale && !pending && <p>Ricarica lo stato prima di proseguire.</p>}
    <h5>Copie rilasciate</h5>
    {page?.items.length === 0 && <p>Nessuna copia rilasciata.</p>}
    {page?.items.map(item => <article className={styles.factRevision} key={item.release_id}>
      <p>Revisione {item.review_revision} · rilascio del {date(item.created_at)} da {item.actor_display_name}</p><p>{item.notes}</p>
      <button type="button" disabled={!item.download_available || blocked || busy || pending !== null || stale || loading || download !== null} onClick={() => void downloadFile(item)}>{download === item.release_id ? "Preparazione download…" : "Scarica copia HTML"}</button>
      {!item.download_available && <p>Copia storica: download non disponibile nello stato corrente della revisione o del progetto.</p>}
      <details><summary>Tracciabilità della copia</summary><p>Rilascio: {item.release_id}</p><p>Revisione: {item.review_id}</p><p>Hash contenuto: {item.content_sha256}</p><p>SHA-256 file: {item.export_sha256}</p></details>
    </article>)}
    {page?.next_cursor && <button type="button" disabled={loading || busy || pending !== null || stale} onClick={async () => {
      const id = ++reads.current; setLoading(true); setError(null);
      try { const next = await afosApi.conversations.dossierReleases(...scope, evaluationId, page.next_cursor!);
        if (mounted.current && reads.current === id) {
          if (page.review_id !== next.review_id || page.content_sha256 !== next.content_sha256 || page.can_release !== next.can_release) {
            setStale(true); setConfirmed(false);
          } else setPage(current => ({ ...next, items: [...(current?.items ?? []), ...next.items] }));
        }
      } catch (e) { if (mounted.current && reads.current === id) setError(toMutationErrorState(e)); }
      finally { if (mounted.current && reads.current === id) setLoading(false); }
    }}>Rilasci precedenti</button>}
  </section>;
}
