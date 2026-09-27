"use client";

import { useEffect, useState } from "react";
import { afosApi } from "@/lib/api/afosApiClient";
import type { ResearchFocus, ResearchReport } from "@/lib/types/api/conversations.types";
import styles from "./conversationWorkspace.module.scss";
import { safeExternalHref } from "./messageContent";

const labels: Record<string, string> = {
  OPEN: "Aperto secondo le fonti", OFFICIALLY_ANNOUNCED: "Apertura ufficialmente annunciata",
  CLOSED: "Chiuso", UNKNOWN: "Stato non verificato", CONFLICT: "Fonti discordanti",
  SOURCE_FACT: "Fatto da fonte", INFERENCE: "Inferenza di pertinenza", UNVERIFIED: "Non verificato",
  USER_DECLARED: "Dichiarato dall’utente", INFERRED: "Inferito, da confermare",
  READ: "Testo acquisito", PARTIAL: "Acquisizione parziale", INACCESSIBLE: "Non accessibile",
  UNSUPPORTED: "Non leggibile", ERROR: "Acquisizione non riuscita",
  territory: "Sede/territorio", activity: "Attività", size: "Dimensione", investment: "Investimento",
  amount: "Importo", timing: "Tempi", measure: "Misura", authority: "Ente", dates: "Date",
  beneficiaries: "Beneficiari", support: "Agevolazione", amounts: "Importi", conditions: "Condizioni",
  relevance: "Pertinenza", temporal_status: "Stato temporale",
};

function passageId(turnId: string, sourceId: string, anchor: string): string {
  return `${turnId}-${sourceId}-passage-${anchor}`;
}

function revealEvidence(id: string) {
  const target = document.getElementById(id);
  if (!target) return;
  // Expand the passage and its enclosing source before native hash navigation.
  let element: HTMLElement | null = target;
  while (element) {
    if (element instanceof HTMLDetailsElement) element.open = true;
    element = element.parentElement;
  }
  target.focus({ preventScroll: true });
}

function SourceLink({ url, label }: { url: string; label: string }) {
  const href = safeExternalHref(url);
  return href ? <a href={href} target="_blank" rel="noopener noreferrer">{label}</a> : <span>{label}</span>;
}

export function ResearchFocusSummary({ scope, focus }: {
  scope: readonly [string, string, string]; focus: ResearchFocus;
}) {
  const [report, setReport] = useState<ResearchReport | null>(null);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const [o, w, c] = scope;
  const turnId = focus.research_report_turn_id;
  useEffect(() => {
    let active = true;
    setReport(null); setFailed(false);
    void afosApi.conversations.report(o, w, c, turnId)
      .then(value => { if (active) setReport(value); })
      .catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [o, w, c, turnId, retry]);
  if (failed) return <p role="alert">Il report selezionato non è visualizzabile al momento.
    {" "}<button type="button" onClick={() => setRetry(v => v + 1)}>Ricarica il riepilogo</button></p>;
  if (!report) return <p role="status">Caricamento del contesto selezionato…</p>;
  const index = focus.research_opportunity_index;
  const opportunity = index === null ? null : report.opportunities[index];
  return <p><strong>{index === null ? "Report selezionato" : opportunity?.claims.find(c => c.field === "measure")?.text ?? `Opportunità ${index + 1}`}</strong>
    <br />Report del {new Date(report.finished_at).toLocaleString("it-IT", { timeZone: "Europe/Rome" })}</p>;
}

export function ResearchArtifact({ scope, turnId, onSelect, selectionDisabled = false }: {
  scope: readonly [string, string, string]; turnId: string;
  onSelect?: (focus: ResearchFocus) => void; selectionDisabled?: boolean;
}) {
  const [report, setReport] = useState<ResearchReport | null>(null);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const [o, w, c] = scope;
  useEffect(() => {
    let active = true;
    setFailed(false);
    void afosApi.conversations.report(o, w, c, turnId).then(r => { if (active) setReport(r); })
      .catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [o, w, c, turnId, retry]);
  if (failed) return <p role="alert">Report non caricato. <button onClick={() => setRetry(v => v + 1)}>Ricarica report</button></p>;
  if (!report) return <p role="status">Caricamento report salvato…</p>;
  return <section className={styles.report} aria-label="Report ricerca opportunità">
    <h2>Ricerca opportunità</h2>
    <p>{new Date(report.finished_at).toLocaleString("it-IT", { timeZone: "Europe/Rome" })} · {report.status === "PARTIAL" ? "Risultato parziale" : report.status === "NEEDS_INFORMATION" ? "Informazioni da completare" : "Ricerca conclusa entro i limiti indicati"}</p>
    <p>{report.notice}</p>
    {onSelect && !!report.sources.length && <button type="button" disabled={selectionDisabled}
      onClick={() => onSelect({ research_report_turn_id: turnId, research_opportunity_index: null })}>
      Approfondisci questo report
    </button>}
    <details><summary>Profilo utilizzato</summary><ul>{report.profile.facts.map((f, i) => <li key={i}>
      {labels[f.field]}: {f.value} — {labels[f.nature]}<blockquote>{f.quote}</blockquote>
    </li>)}</ul></details>
    {!!report.missing_information.length && <ul>{report.missing_information.map(q => <li key={q}>{q}</li>)}</ul>}
    {report.opportunities.map((op, i) => <article key={i}>
      <h3>{op.claims.find(cl => cl.field === "measure")?.text ?? `Opportunità ${i + 1}`}</h3>
      {onSelect && <button type="button" disabled={selectionDisabled}
        onClick={() => onSelect({ research_report_turn_id: turnId, research_opportunity_index: i })}>
        Approfondisci questo bando
      </button>}
      <p><strong>{labels[op.temporal_status]}</strong></p>
      {op.claims.map((cl, j) => <div key={j}><p><strong>{labels[cl.field]}</strong> · {labels[cl.nature]}<br />{cl.text}</p>
        {cl.evidence.map((e, k) => {
          const source = report.sources.find(s => s.source_id === e.source_id);
          const id = source?.passages.some(p => p.anchor === e.anchor)
            ? passageId(turnId, e.source_id, e.anchor) : source ? `${turnId}-${e.source_id}` : null;
          return <blockquote key={k}>{e.quote}{" "}{id
            ? <a href={`#${encodeURIComponent(id)}`} onClick={event => {
              if (!event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) revealEvidence(id);
            }}>Fonte {e.source_id}, {e.anchor}</a>
            : <span>Fonte {e.source_id}, {e.anchor}</span>}</blockquote>;
        })}
      </div>)}
      {!!op.questions.length && <><h4>Da approfondire</h4><ul>{op.questions.map(q => <li key={q}>{q}</li>)}</ul></>}
    </article>)}
    {report.status !== "NEEDS_INFORMATION" && !report.opportunities.length && <p>{report.status === "PARTIAL" ? "Nessun confronto concluso. Le fonti disponibili richiedono approfondimento." : "Nessuna opportunità individuata nelle fonti consultate; non dimostra che non ne esistano."}</p>}
    {!!report.sources.length && <><h3>Fonti e acquisizione</h3>{report.sources.map(s => <details key={s.source_id} id={`${turnId}-${s.source_id}`} tabIndex={-1}>
      <summary>{s.title} · {labels[s.status]}</summary>
      <p><SourceLink url={s.final_url} label={s.final_url} /></p>
      <p>Consultata il {new Date(s.acquired_at).toLocaleString("it-IT", { timeZone: "Europe/Rome" })}. {s.official_basis || "Ufficialità non qualificata"}. {s.limitation}</p>
      {s.passages.map(p => <details key={p.anchor} id={passageId(turnId, s.source_id, p.anchor)} tabIndex={-1}>
        <summary>Estratto {p.anchor}</summary><p>{p.text}</p>
      </details>)}
    </details>)}</>}
    {!!report.hits.length && <details><summary>Piste di ricerca (non equivalgono a fonti lette)</summary><ul>{report.hits.map((h, i) => <li key={i}><SourceLink url={h.url} label={h.title} /></li>)}</ul></details>}
    <h3>Limiti</h3><ul>{report.limitations.map(l => <li key={l}>{l}</li>)}</ul>
  </section>;
}
