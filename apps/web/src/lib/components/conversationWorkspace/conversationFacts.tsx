"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { afosApi, AfosHttpError, toMutationErrorState, type MutationErrorState } from "@/lib/api/afosApiClient";
import { MutationAlert } from "@/lib/components/mutationAlert/mutationAlert";
import type { FactChange, FactField, FactHistory, FactProposal, FactRevision, FactSheet } from "@/lib/types/api/conversationFacts.types";
import styles from "./conversationWorkspace.module.scss";

type Scope = readonly [string, string, string];
const states: Record<FactField["state"], string> = {
  MISSING: "Da compilare", PROPOSED: "Da confermare", DIFFERING_PROPOSALS: "Proposte diverse",
  CONFIRMED: "Confermato", REVIEW: "Nuova proposta diversa: da rivedere",
};
const date = (value: string) => new Date(value).toLocaleString("it-IT", { timeZone: "Europe/Rome" });

function Provenance({ revision }: { revision: FactRevision }) {
  const source = revision.provenance;
  return <div>
    <p>{revision.action === "CONFIRM" ? "Confermato" : "Conferma revocata"} da {revision.actor_display_name} · {date(revision.created_at)}</p>
    {source.kind === "MANUAL" && <p>Dichiarazione inserita direttamente nella scheda.</p>}
    {source.quote && <details><summary>Provenienza del dato</summary>
      <p>{source.kind === "CORRECTED_PROFILE" ? "Proposta corretta prima della conferma" : "Proposta confermata"}: {source.proposal_value}</p>
      <p>{source.proposal_nature === "INFERRED" ? "La proposta iniziale era un'interpretazione AI." : "La proposta iniziale era classificata come dichiarata dall'utente."}</p>
      <p>Messaggio di {source.declared_by_name}{source.declared_at ? ` · ${date(source.declared_at)}` : ""}</p>
      <blockquote>{source.quote}</blockquote>
    </details>}
  </div>;
}

function History({ scope, field, version }: { scope: Scope; field: string; version: number }) {
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState<FactHistory | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MutationErrorState | null>(null);
  const [reload, setReload] = useState(0);
  const reads = useRef(0);
  const [o, w, c] = scope;
  useEffect(() => {
    if (!open) return;
    const read = ++reads.current;
    let active = true;
    setBusy(true); setError(null); setPage(null);
    void afosApi.conversations.factHistory(o, w, c, field)
      .then(value => { if (active && reads.current === read) setPage(value); })
      .catch(e => { if (active && reads.current === read) setError(toMutationErrorState(e)); })
      .finally(() => { if (active && reads.current === read) setBusy(false); });
    return () => { active = false; reads.current += 1; };
  }, [o, w, c, field, version, open, reload]);
  return <details open={open} onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>Storico delle conferme</summary>
    {busy && <p role="status">Caricamento storico…</p>}
    <MutationAlert error={error} />
    {error && <button type="button" disabled={busy} onClick={() => setReload(v => v + 1)}>Ricarica storico</button>}
    {page?.items.map(item => <div className={styles.factRevision} key={item.revision_id}>
      <p><strong>Revisione {item.revision}</strong>{item.value !== null ? ` · ${item.value}` : " · conferma revocata"}</p>
      <Provenance revision={item} />
    </div>)}
    {page?.next_cursor && <button type="button" disabled={busy} onClick={async () => {
      const read = ++reads.current;
      setBusy(true); setError(null);
      try {
        const next = await afosApi.conversations.factHistory(...scope, field, page.next_cursor!);
        if (reads.current === read) setPage(current => ({ ...next, items: [...(current?.items ?? []), ...next.items] }));
      } catch (e) { if (reads.current === read) setError(toMutationErrorState(e)); }
      finally { if (reads.current === read) setBusy(false); }
    }}>Revisioni precedenti</button>}
  </details>;
}

function FactEditor({ scope, field, sequence, canEdit, onApplied, refresh }: {
  scope: Scope; field: FactField; sequence: number; canEdit: boolean;
  onApplied: (revision: FactRevision) => void; refresh: () => Promise<void>;
}) {
  const [draft, setDraft] = useState<{ value: string; proposal: FactProposal | null; revision: number; sequence: number } | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const [pending, setPending] = useState<FactChange | null>(null);
  const [stale, setStale] = useState(false);
  const [error, setError] = useState<MutationErrorState | null>(null);
  const [notice, setNotice] = useState("");
  const locked = busy || pending !== null || !canEdit;

  function edit(proposal: FactProposal | null) {
    const initial = proposal?.value ?? field.current?.value ?? "";
    // Do not infer currency, VAT or decimal separators from natural-language amounts.
    const value = field.value_type === "decimal" && !/^(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,2})?$/.test(initial.trim()) ? "" : initial;
    setDraft({ value, proposal, revision: field.current?.revision ?? 0, sequence });
    setConfirmed(false); setStale(false); setError(null); setNotice("");
  }

  async function save(action: FactChange["action"]) {
    if (inFlight.current || (!pending && (stale || !canEdit))) return;
    if (!pending && action === "CONFIRM" && (!draft || !confirmed || !draft.value.trim())) return;
    const payload: FactChange = pending ?? {
      idempotency_key: crypto.randomUUID(), action,
      expected_revision: draft?.revision ?? field.current?.revision ?? 0,
      expected_message_sequence: draft?.sequence ?? sequence,
      value: action === "CONFIRM" ? draft!.value : null,
      proposal_report_turn_id: action === "CONFIRM" ? draft!.proposal?.report_turn_id ?? null : null,
      proposal_fact_index: action === "CONFIRM" ? draft!.proposal?.profile_fact_index ?? null : null,
    };
    inFlight.current = true; setBusy(true); setPending(payload); setError(null); setNotice("");
    try {
      const revision = await afosApi.conversations.changeFact(...scope, field.field_key, payload);
      setPending(null); setDraft(null); setConfirmed(false); setStale(false);
      onApplied(revision);
      setNotice(revision.action === "CONFIRM" ? "Conferma salvata." : "Revoca salvata nello storico.");
      await refresh().catch(() => {});
    } catch (e) {
      if (e instanceof AfosHttpError && [400, 401, 403, 404, 409, 413, 415].includes(e.status)) {
        setPending(null);
        if (e.status === 409) { setStale(draft !== null); await refresh().catch(() => {}); }
      }
      setError(toMutationErrorState(e));
    } finally { inFlight.current = false; setBusy(false); }
  }

  function submit(event: FormEvent) { event.preventDefault(); void save("CONFIRM"); }
  return <article className={styles.factCard}>
    <h3>{field.label}</h3>
    <p><strong>{states[field.state]}</strong></p>
    {field.current && <><p>{field.current.action === "CONFIRM" ? field.current.value : "Nessun valore attualmente confermato."}</p><Provenance revision={field.current} /></>}
    {!!field.proposals.length && <details><summary>Proposte dai messaggi ({field.proposals.length})</summary>
      <p>Una proposta può essere inesatta: confrontala con il messaggio prima di confermare.</p>
      {field.proposals.map(proposal => <div className={styles.factProposal} key={`${proposal.report_turn_id}-${proposal.profile_fact_index}`}>
        <p><strong>{proposal.value}</strong> · {proposal.nature === "INFERRED" ? "Interpretazione AI da verificare" : "Dato classificato come dichiarato dall'utente"}</p>
        <p>Messaggio di {proposal.declared_by_name} · {date(proposal.declared_at)}. Report del {date(proposal.report_finished_at)}.</p>
        <blockquote>{proposal.quote}</blockquote>
        <button type="button" disabled={locked} onClick={() => edit(proposal)}>Usa e rivedi questa proposta</button>
      </div>)}
      {field.omitted_proposals > 0 && <p>Altre {field.omitted_proposals} proposte non mostrate. Consulta i report per il dettaglio completo.</p>}
    </details>}
    {!draft && <div className={styles.factActions}>
      <button type="button" disabled={locked} onClick={() => edit(null)}>{field.current?.action === "CONFIRM" ? "Correggi o riconferma" : "Inserisci un dato"}</button>
      {field.current?.action === "CONFIRM" && <button type="button" disabled={locked} onClick={() => void save("REVOKE")}>Revoca conferma</button>}
    </div>}
    {draft && <form className={styles.factForm} onSubmit={submit}>
      {draft.proposal && <p>Proposta scelta: {draft.proposal.value}. La citazione originale sarà conservata anche se correggi il valore.</p>}
      <label htmlFor={`fact-${field.field_key}`}>Valore da confermare</label>
      {field.value_type === "decimal" ? <input id={`fact-${field.field_key}`} type="number" inputMode="decimal" min="0" max="999999999999.99" step="0.01" required
        value={draft.value} disabled={locked} onChange={e => { setDraft({ ...draft, value: e.target.value }); setConfirmed(false); }} />
        : <textarea id={`fact-${field.field_key}`} maxLength={1600} rows={2} required value={draft.value} disabled={locked}
          onChange={e => { setDraft({ ...draft, value: e.target.value }); setConfirmed(false); }} />}
      {field.value_type === "decimal" && <p>Importo in euro, senza simboli o separatori delle migliaia. Specifica il trattamento IVA nel campo delle spese.</p>}
      <label className={styles.factCheck}><input type="checkbox" checked={confirmed} disabled={locked}
        onChange={e => setConfirmed(e.target.checked)} />Ho riletto il valore e lo confermo come mia dichiarazione.</label>
      <div className={styles.factActions}>
        <button type="submit" disabled={locked || stale || !confirmed || !draft.value.trim()}>Salva conferma</button>
        <button type="button" disabled={busy || pending !== null} onClick={() => { setDraft(null); setStale(false); setError(null); }}>Chiudi modifica</button>
      </div>
    </form>}
    {stale && <p role="alert">La conversazione o questo dato sono cambiati. Chiudi la modifica, confronta i dati aggiornati e riapri la conferma. La tua bozza rimane qui finché non la chiudi.</p>}
    <MutationAlert error={error} />
    {notice && <p role="status">{notice}</p>}
    {pending && !busy && <><p>Salvataggio non confermato. Riprova con la stessa richiesta, senza duplicarla.</p>
      <button type="button" onClick={() => void save(pending.action)}>Riprova {pending.action === "CONFIRM" ? "conferma" : "revoca"}</button></>}
    {!!field.current && <History scope={scope} field={field.field_key} version={field.current.revision} />}
  </article>;
}

export function ConversationFacts({ scope, refreshToken, onChanged }: {
  scope: Scope; refreshToken: string; onChanged: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [sheet, setSheet] = useState<FactSheet | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<MutationErrorState | null>(null);
  const reads = useRef(0);
  const lastSnapshot = useRef<string | null>(null);
  const [o, w, c] = scope;
  async function refresh() {
    const read = ++reads.current;
    setLoading(true); setError(null);
    try {
      const value = await afosApi.conversations.facts(o, w, c);
      if (reads.current === read) {
        const snapshot = JSON.stringify(value);
        if (lastSnapshot.current !== null && lastSnapshot.current !== snapshot) onChanged();
        lastSnapshot.current = snapshot;
        setSheet(value);
      }
    } catch (e) {
      if (reads.current === read) setError(toMutationErrorState(e));
      throw e;
    } finally { if (reads.current === read) setLoading(false); }
  }
  useEffect(() => {
    if (open) void refresh().catch(() => {});
    return () => { reads.current += 1; };
    // The scoped workspace is remounted when the conversation changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [o, w, c, open, refreshToken]);
  function applied(revision: FactRevision) {
    reads.current += 1;
    onChanged();
    setSheet(current => current ? { ...current, fields: current.fields.map(field => field.field_key === revision.field_key && (!field.current || revision.revision >= field.current.revision)
      ? { ...field, current: revision, state: revision.action === "CONFIRM" ? "CONFIRMED" : field.proposals.length ? "PROPOSED" : "MISSING" } : field) } : current);
  }
  return <details className={styles.factSheet} open={open} onToggle={e => {
    if (e.target === e.currentTarget) setOpen(e.currentTarget.open);
  }}>
    <summary>Dati del progetto da confermare</summary>
    <p>Correggi e conferma i singoli dati. Le conferme sono dichiarazioni umane: non verifiche documentali o valutazioni di ammissibilità. Nella sezione successiva puoi associarle esplicitamente ai requisiti di un Rule Pack disponibile.</p>
    <p>Le proposte provengono dai profili dei cinque report più recenti e dai loro messaggi originali. Senza report puoi inserire direttamente i dati. Sede legale, sede operativa e sede dell'investimento restano distinte.</p>
    {loading && <p role="status">Aggiornamento scheda…</p>}
    <MutationAlert error={error} />
    {sheet?.reports_truncated && <p>Esistono report precedenti non inclusi nelle proposte mostrate.</p>}
    {!!sheet?.excluded_proposals && <p>Alcune proposte non sono mostrate perché non è stato possibile verificarne il riferimento al messaggio originale.</p>}
    {sheet && !sheet.can_edit && <p>La scheda è consultabile, ma il tuo accesso o lo stato del progetto non consentono modifiche.</p>}
    {sheet?.fields.map(field => <FactEditor key={field.field_key} scope={scope} field={field}
      sequence={sheet.message_sequence} canEdit={sheet.can_edit} onApplied={applied} refresh={refresh} />)}
    <button type="button" disabled={loading} onClick={() => void refresh().catch(() => {})}>Aggiorna scheda</button>
  </details>;
}
