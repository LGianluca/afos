"use client";

import { useEffect, useState } from "react";
import { afosApi } from "@/lib/api/afosApiClient";
import type { ResearchReport } from "@/lib/types/api/conversations.types";
import styles from "./conversationWorkspace.module.scss";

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

function safeLink(url: string): string | undefined {
  try { const u = new URL(url); return u.protocol === "https:" && !u.username && !u.password ? u.href : undefined; }
  catch { return undefined; }
}

export function ResearchArtifact({ scope, turnId }: { scope: readonly [string, string, string]; turnId: string }) {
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
    <details><summary>Profilo utilizzato</summary><ul>{report.profile.facts.map((f, i) => <li key={i}>
      {labels[f.field]}: {f.value} — {labels[f.nature]}<blockquote>{f.quote}</blockquote>
    </li>)}</ul></details>
    {!!report.missing_information.length && <ul>{report.missing_information.map(q => <li key={q}>{q}</li>)}</ul>}
    {report.opportunities.map((op, i) => <article key={i}>
      <h3>{op.claims.find(cl => cl.field === "measure")?.text ?? `Opportunità ${i + 1}`}</h3>
      <p><strong>{labels[op.temporal_status]}</strong></p>
      {op.claims.map((cl, j) => <div key={j}><p><strong>{labels[cl.field]}</strong> · {labels[cl.nature]}<br />{cl.text}</p>
        {cl.evidence.map((e, k) => <blockquote key={k}>{e.quote} <a href={`#${turnId}-${e.source_id}`}>Fonte {e.source_id}, {e.anchor}</a></blockquote>)}
      </div>)}
      {!!op.questions.length && <><h4>Da approfondire</h4><ul>{op.questions.map(q => <li key={q}>{q}</li>)}</ul></>}
    </article>)}
    {report.status !== "NEEDS_INFORMATION" && !report.opportunities.length && <p>{report.status === "PARTIAL" ? "Nessun confronto concluso. Le fonti disponibili richiedono approfondimento." : "Nessuna opportunità individuata nelle fonti consultate; non dimostra che non ne esistano."}</p>}
    {!!report.sources.length && <><h3>Fonti e acquisizione</h3>{report.sources.map(s => <details key={s.source_id} id={`${turnId}-${s.source_id}`}>
      <summary>{s.title} · {labels[s.status]}</summary>
      <p><a href={safeLink(s.final_url)} target="_blank" rel="noopener noreferrer">{s.final_url}</a></p>
      <p>Consultata il {new Date(s.acquired_at).toLocaleString("it-IT", { timeZone: "Europe/Rome" })}. {s.official_basis || "Ufficialità non qualificata"}. {s.limitation}</p>
      {s.passages.map(p => <details key={p.anchor}><summary>Estratto {p.anchor}</summary><p>{p.text}</p></details>)}
    </details>)}</>}
    {!!report.hits.length && <details><summary>Piste di ricerca (non equivalgono a fonti lette)</summary><ul>{report.hits.map((h, i) => <li key={i}><a href={safeLink(h.url)} target="_blank" rel="noopener noreferrer">{h.title}</a></li>)}</ul></details>}
    <h3>Limiti</h3><ul>{report.limitations.map(l => <li key={l}>{l}</li>)}</ul>
  </section>;
}
