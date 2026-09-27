"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { afosApi, AfosHttpError, toMutationErrorState, type MutationErrorState } from "@/lib/api/afosApiClient";
import { MutationAlert } from "@/lib/components/mutationAlert/mutationAlert";
import type { ConversationEvaluationForm, ConversationEvaluationHistory, ConversationEvaluationRead, ConversationMapping, EvaluateConversationRequest, EvaluationValueType } from "@/lib/types/api/conversationEvaluation.types";
import styles from "./conversationWorkspace.module.scss";
import { DocumentEvidenceEditor, EvaluationDossierPicker, documentDraftReady, emptyDocumentDraft, type DocumentDraft } from "./conversationDocuments";
import { ConversationDossier } from "./conversationDossier";

type Scope = readonly [string, string, string];
const date = (value: string) => new Date(value).toLocaleString("it-IT", { timeZone: "Europe/Rome" });
const outcomes = { ELIGIBLE: "Compatibile con le regole valutate", NOT_ELIGIBLE: "Requisiti non soddisfatti", NOT_DETERMINABLE: "Non determinabile con questi dati" };
const types: Record<EvaluationValueType, string> = { string: "Testo", boolean: "Sì / No", integer: "Numero intero", decimal: "Numero decimale", date: "Data" };

function initialValue(type: EvaluationValueType, value: string) {
  if (type === "string") return value;
  if (type === "boolean") return ["true", "false"].includes(value) ? value : "";
  if (type === "date") return /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : "";
  const pattern = type === "integer" ? /^-?(?:0|[1-9]\d{0,15})$/ : /^-?(?:0|[1-9]\d{0,17})(?:\.\d{1,12})?$/;
  return pattern.test(value) ? value : "";
}

function EvaluationResult({ result, scope }: { result: ConversationEvaluationRead; scope: Scope }) {
  return <section className={styles.factCard} aria-label="Valutazione salvata">
    <h3>{outcomes[result.outcome]}</h3>
    <p>Valutazione interna del {date(result.created_at)}, richiesta da {result.actor_display_name}. Descrive lo snapshot salvato: successive modifiche ai dati richiedono una nuova valutazione.</p>
    <p>Misura: {result.pack.measure_id} · {result.pack.measure_version}. Rule Pack: {result.pack.rule_pack_id} · {result.pack.rule_pack_version}.</p>
    {!!result.missing_fact_paths.length && <details><summary>Fatti non forniti ({result.missing_fact_paths.length})</summary><ul>{result.missing_fact_paths.map(path => <li key={path}>{path}</li>)}</ul></details>}
    <details><summary>Regole valutate ({result.rule_results.length})</summary><ul>{result.rule_results.map(rule => <li key={rule.rule_id}><strong>{rule.state}</strong> · {rule.message} ({rule.rule_id}; {rule.reason_code})</li>)}</ul></details>
    <details><summary>Dati e revisioni utilizzati ({result.mappings.length})</summary>
      {result.mappings.map(mapping => <div className={styles.factRevision} key={mapping.fact_id}>
        <p><strong>{mapping.fact_id}</strong>: {mapping.value} ({types[mapping.value_type]})</p>
        <p>Dato originale: {mapping.source.value}. Revisione {mapping.source.revision}, confermata da {mapping.source.actor_display_name} il {date(mapping.source.created_at)}.</p>
        {mapping.source.provenance.quote && <blockquote>{mapping.source.provenance.quote}</blockquote>}
      </div>)}
    </details>
    {!!result.document_mappings.length && <details><summary>Evidenze documentali verificate ({result.document_mappings.length})</summary>
      <p>Dossier: {result.document_scope?.display_name}. I riferimenti descrivono i documenti al momento della valutazione.</p>
      {result.document_mappings.map(mapping => <div className={styles.factRevision} key={mapping.fact_id}>
        <p><strong>{mapping.fact_id}</strong>: {mapping.value} ({types[mapping.value_type]})</p>
        <p>{mapping.source.display_name} · pagina {mapping.page} · revisione registrazione {mapping.source.revision}</p>
        <blockquote>{mapping.quote}</blockquote>
        <p>Verifica dichiarata da {mapping.verified_by_name} il {date(mapping.verified_at)}.</p>
        <p>SHA-256 del documento: {mapping.source.sha256_digest}</p>
      </div>)}
    </details>}
    <details><summary>Riferimenti della valutazione</summary><p>ID: {result.evaluation_id}</p><p>Hash snapshot: {result.snapshot_sha256}</p><p>Codici esito: {result.reason_codes.join(", ") || "—"}</p></details>
    <ConversationDossier key={`${scope.join(":")}:${result.evaluation_id}`} scope={scope} evaluationId={result.evaluation_id} />
  </section>;
}

function EvaluationHistory({ scope, active, version }: { scope: Scope; active: boolean; version: string }) {
  const [page, setPage] = useState<ConversationEvaluationHistory | null>(null);
  const [detail, setDetail] = useState<ConversationEvaluationRead | null>(null);
  const [busy, setBusy] = useState(false);
  const [detailBusy, setDetailBusy] = useState(false);
  const [error, setError] = useState<MutationErrorState | null>(null);
  const [reload, setReload] = useState(0);
  const reads = useRef(0); const details = useRef(0);
  const [o, w, c] = scope;
  useEffect(() => {
    if (!active) return;
    const id = ++reads.current;
    setBusy(true); setError(null); setPage(null); setDetailBusy(false);
    void afosApi.conversations.evaluations(o, w, c)
      .then(value => { if (reads.current === id) setPage(value); })
      .catch(e => { if (reads.current === id) setError(toMutationErrorState(e)); })
      .finally(() => { if (reads.current === id) setBusy(false); });
    return () => { reads.current += 1; details.current += 1; };
  }, [o, w, c, active, version, reload]);
  async function readDetail(id: string) {
    const read = ++details.current; setError(null); setDetail(null); setDetailBusy(true);
    try { const result = await afosApi.conversations.evaluation(...scope, id); if (read === details.current) setDetail(result); }
    catch (e) { if (read === details.current) setError(toMutationErrorState(e)); }
    finally { if (read === details.current) setDetailBusy(false); }
  }
  return <section className={styles.factCard} aria-label="Storico valutazioni">
    <h3>Valutazioni salvate</h3><MutationAlert error={error} />
    {detailBusy && <p role="status">Caricamento valutazione…</p>}
    {busy && <p role="status">Caricamento storico…</p>}
    {page?.items.length === 0 && <p>Nessuna valutazione salvata.</p>}
    <ul>{page?.items.map(item => <li key={item.evaluation_id}><button type="button" onClick={() => void readDetail(item.evaluation_id)}>
      {date(item.created_at)} · {outcomes[item.outcome]} · {item.pack.rule_pack_id} {item.pack.rule_pack_version}
    </button></li>)}</ul>
    {page?.next_cursor && <button type="button" disabled={busy} onClick={async () => {
      const id = ++reads.current; setBusy(true); setError(null);
      try { const next = await afosApi.conversations.evaluations(...scope, page.next_cursor!);
        if (reads.current === id) setPage(current => ({ ...next, items: [...(current?.items ?? []), ...next.items] }));
      } catch (e) { if (reads.current === id) setError(toMutationErrorState(e)); }
      finally { if (reads.current === id) setBusy(false); }
    }}>Valutazioni precedenti</button>}
    <button type="button" disabled={busy} onClick={() => setReload(value => value + 1)}>Aggiorna storico</button>
    {detail && <><button type="button" onClick={() => { details.current += 1; setDetail(null); }}>Chiudi dettaglio</button><EvaluationResult result={detail} scope={scope} /></>}
  </section>;
}

export function ConversationEvaluation({ scope, projectId, refreshToken }: {
  scope: Scope; projectId: string; refreshToken: string;
}) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState<ConversationEvaluationForm | null>(null);
  const [formVersion, setFormVersion] = useState<string | null>(null);
  const [draft, setDraft] = useState<Record<string, ConversationMapping>>({});
  const [documentDraft, setDocumentDraft] = useState<Record<string, DocumentDraft>>({});
  const [dossierId, setDossierId] = useState("");
  const [packChosen, setPackChosen] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [stale, setStale] = useState(false);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<EvaluateConversationRequest | null>(null);
  const [result, setResult] = useState<ConversationEvaluationRead | null>(null);
  const [error, setError] = useState<MutationErrorState | null>(null);
  const inFlight = useRef(false); const reads = useRef(0); const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; reads.current += 1; }; }, []);
  useEffect(() => { setConfirmed(false); }, [refreshToken]);
  const contextChanged = formVersion !== null && formVersion !== refreshToken;
  const disabled = loading || busy || pending !== null || stale || contextChanged || !form?.fact_sheet.can_edit;
  const sources = form?.fact_sheet.fields.filter(field => field.state === "CONFIRMED" && field.current?.action === "CONFIRM") ?? [];
  const missing = form?.fields.filter(field => !draft[field.fact_id] && !documentDraft[field.fact_id]) ?? [];
  const incompleteDocuments = Object.values(documentDraft).some(value => !documentDraftReady(value));

  async function loadForm() {
    if (inFlight.current || pending) return;
    const id = ++reads.current; setLoading(true); setError(null); setConfirmed(false); setStale(true);
    try {
      const next = await afosApi.conversations.evaluationForm(...scope, dossierId || undefined);
      if (reads.current === id && mounted.current) {
        setForm(next); setFormVersion(refreshToken); setDraft({}); setDocumentDraft({}); setPackChosen(false); setStale(false);
      }
    } catch (e) { if (reads.current === id && mounted.current) setError(toMutationErrorState(e)); }
    finally { if (reads.current === id && mounted.current) setLoading(false); }
  }

  async function evaluate() {
    if (inFlight.current || loading || (!pending && (disabled || !packChosen || !confirmed || !form))) return;
    if (!pending && (Object.values(draft).some(mapping => !mapping.value.trim()) || incompleteDocuments)) return;
    const payload: EvaluateConversationRequest = pending ?? {
      idempotency_key: crypto.randomUUID(), pack_sha256: form!.pack.selection_sha256,
      context_sha256: form!.context_sha256, human_confirmed: true,
      mappings: Object.values(draft).map(mapping => ({ ...mapping })),
      dossier_id: form!.document_scope?.dossier_id ?? null,
      document_mappings: Object.entries(documentDraft).map(([fact_id, mapping]) => ({
        fact_id, document_id: mapping.document_id, page: Number(mapping.page),
        value: mapping.value, quote: mapping.quote, human_verified: true,
      })),
    };
    inFlight.current = true; setBusy(true); setPending(payload); setError(null);
    try {
      const saved = await afosApi.conversations.evaluate(...scope, payload);
      if (mounted.current) { setResult(saved); setPending(null); setConfirmed(false); setStale(true); }
    } catch (e) {
      if (mounted.current) {
        if (e instanceof AfosHttpError && [400, 401, 403, 404, 409, 413, 415].includes(e.status)) {
          setPending(null); setConfirmed(false); if (e.status === 409) setStale(true);
        }
        setError(toMutationErrorState(e));
      }
    } finally { inFlight.current = false; if (mounted.current) setBusy(false); }
  }
  function submit(event: FormEvent) { event.preventDefault(); void evaluate(); }
  function update(id: string, value: string) { setDraft(current => ({ ...current, [id]: { ...current[id], value } })); setConfirmed(false); }

  return <details className={styles.factSheet} open={open} onToggle={event => {
    if (event.target === event.currentTarget) setOpen(event.currentTarget.open);
  }}>
    <summary>Valutazione con Rule Pack</summary>
    <p>Scegli la misura disponibile e associa i dati confermati o le prove documentali verificate ai fatti richiesti dalle sue regole. Il bando discusso in chat non viene associato automaticamente alla misura.</p>
    <p>L'esito è una valutazione interna sullo snapshot: non costituisce un dossier revisionato o rilasciato, né una verifica completa dei documenti.</p>
    <EvaluationDossierPicker scope={scope} projectId={projectId} active={open} value={dossierId}
      disabled={loading || busy || pending !== null} onChange={value => {
        setDossierId(value); setStale(true); setPackChosen(false); setConfirmed(false);
      }} />
    <button type="button" disabled={loading || busy || pending !== null} onClick={() => void loadForm()}>{form ? "Ricarica dati e ricomincia" : "Prepara una valutazione"}</button>
    {loading && <p role="status">Lettura del Rule Pack e dei dati confermati…</p>}
    <MutationAlert error={error} />
    {error?.kind === "UNAVAILABLE" && <p>La valutazione richiede un Rule Pack governato attivo e disponibile nella configurazione del server.</p>}
    {form && <form onSubmit={submit} className={styles.factForm}>
      <p>Misura disponibile: <strong>{form.pack.measure_id} · {form.pack.measure_version}</strong>. Rule Pack {form.pack.rule_pack_id} · {form.pack.rule_pack_version}.</p>
      {form.document_scope && <p>Dossier selezionato: {form.document_scope.display_name}. PDF disponibili: {form.document_scope.documents.length}. Sono utilizzabili solo PDF caricati e disponibili.</p>}
      {form.document_scope?.truncated && <p>Il catalogo mostra i primi 100 PDF disponibili del dossier. Gli altri documenti non sono inclusi in questa preparazione.</p>}
      {!form.fact_sheet.can_edit && <p>Il tuo accesso o lo stato del progetto non consentono nuove valutazioni.</p>}
      <label className={styles.factCheck}><input type="checkbox" checked={packChosen} disabled={disabled} onChange={event => { setPackChosen(event.target.checked); setConfirmed(false); }} />Scelgo questa misura per la valutazione.</label>
      {packChosen && <>
        {!sources.length && <p>Non ci sono dichiarazioni confermate utilizzabili. Puoi compilare la scheda sopra oppure usare i PDF dove la regola lo consente.</p>}
        {form.fields.map(field => {
          const mapping = draft[field.fact_id]; const source = sources.find(item => item.field_key === mapping?.field_key);
          return <fieldset className={styles.factCard} key={field.fact_id} disabled={disabled}>
            <legend>{field.fact_id} · {types[field.value_type]}</legend>
            {field.conditions.map((condition, i) => <p key={i}>{condition}</p>)}
            {!field.accepts_declaration && !field.accepts_document && <p>Questo fatto richiede una provenienza non acquisibile in questo form. Resterà non fornito.</p>}
            {field.accepts_declaration && <>
              <label>Dato confermato da associare<select value={mapping?.field_key ?? ""} onChange={event => {
                const item = sources.find(value => value.field_key === event.target.value);
                setDraft(current => {
                  const next = { ...current }; delete next[field.fact_id];
                  if (item?.current?.value) next[field.fact_id] = { fact_id: field.fact_id, field_key: item.field_key,
                    revision_id: item.current.revision_id, value: initialValue(field.value_type, item.current.value) };
                  return next;
                });
                setDocumentDraft(current => { const next = { ...current }; delete next[field.fact_id]; return next; });
                setConfirmed(false);
              }}><option value="">Non fornito</option>{sources.map(item => <option key={item.field_key} value={item.field_key}>{item.label}: {item.current?.value}</option>)}</select></label>
              {mapping && <>
                <p>Originale: {source?.current?.value}. Confermato da {source?.current?.actor_display_name}, revisione {source?.current?.revision}.</p>
                <label>Valore interpretato per questo requisito ({types[field.value_type]})
                  {field.value_type === "boolean" ? <select value={mapping.value} required onChange={event => update(field.fact_id, event.target.value)}><option value="">Seleziona</option><option value="true">Sì</option><option value="false">No</option></select>
                    : <input type={field.value_type === "date" ? "date" : "text"} maxLength={1600} required value={mapping.value} onChange={event => update(field.fact_id, event.target.value)} />}
                </label>
                {field.value_type === "decimal" && <p>Usa il punto decimale, senza valuta o separatori delle migliaia; verifica l'unità richiesta dal requisito.</p>}
                <p>La tua interpretazione sarà conservata insieme al dato originale; non modifica la scheda.</p>
              </>}
            </>}
            {field.accepts_document && <>
              {!form.document_scope?.documents.length && <p>Per usare una prova documentale, seleziona un dossier con PDF disponibili e ricarica i dati.</p>}
              <DocumentEvidenceEditor scope={scope} projectId={projectId} documentScope={form.document_scope}
                valueType={field.value_type} value={documentDraft[field.fact_id]} disabled={disabled}
                onChange={patch => {
                  setDocumentDraft(current => {
                    const next = { ...current };
                    if (patch === null) delete next[field.fact_id];
                    else next[field.fact_id] = { ...(current[field.fact_id] ?? emptyDocumentDraft()), ...patch };
                    return next;
                  });
                  setDraft(current => { const next = { ...current }; delete next[field.fact_id]; return next; });
                  setConfirmed(false);
                }} />
            </>}
          </fieldset>;
        })}
        <details><summary>Fatti non forniti in questa valutazione ({missing.length})</summary><ul>{missing.map(field => <li key={field.fact_id}>{field.fact_id}</li>)}</ul></details>
        <label className={styles.factCheck}><input type="checkbox" checked={confirmed} disabled={disabled} onChange={event => setConfirmed(event.target.checked)} />Ho riletto le associazioni e i valori, e confermo la mia interpretazione. Ho preso visione dei fatti non forniti.</label>
        {incompleteDocuments && <p>Completa documento, pagina, estratto, valore e verifica delle prove documentali selezionate, oppure rimuovile.</p>}
        <button type="submit" disabled={disabled || !confirmed || incompleteDocuments || Object.values(draft).some(item => !item.value.trim())}>{busy ? "Valutazione in corso…" : "Valuta e salva snapshot"}</button>
      </>}
    </form>}
    {(stale || contextChanged) && form && <p role="status">I dati sono cambiati oppure la preparazione è da rinnovare. Ricarica i dati per preparare una nuova valutazione. Le modifiche alla scheda, ai report, ai documenti o al Rule Pack richiedono una nuova revisione delle associazioni.</p>}
    {pending && !busy && <><p>Esito del salvataggio non confermato. Riprova la stessa richiesta per recuperare un'eventuale valutazione già salvata.</p><button type="button" onClick={() => void evaluate()}>Riprova la stessa valutazione</button></>}
    {result && <><p role="status">Valutazione salvata.</p><EvaluationResult result={result} scope={scope} /></>}
    <EvaluationHistory scope={scope} active={open} version={result?.evaluation_id ?? ""} />
  </details>;
}
