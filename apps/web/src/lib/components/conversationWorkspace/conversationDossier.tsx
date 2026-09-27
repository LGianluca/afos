"use client";

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { afosApi, AfosHttpError, toMutationErrorState, type MutationErrorState } from "@/lib/api/afosApiClient";
import { MutationAlert } from "@/lib/components/mutationAlert/mutationAlert";
import type { ConversationDossierContent, ConversationDossierRead, ConversationDossierReview, ConversationDossierReviewHistory, DossierReviewDecision, ReviewConversationDossierRequest } from "@/lib/types/api/conversationDossier.types";
import type { ConversationEvidenceDocument } from "@/lib/types/api/conversationEvaluation.types";
import styles from "./conversationWorkspace.module.scss";
import { DossierRelease } from "./conversationDossierRelease";

type Scope = readonly [string, string, string];
const date = (value: string) => new Date(value).toLocaleString("it-IT", { timeZone: "Europe/Rome" });
const reviewLabels = { UNREVIEWED: "Da revisionare", REVIEWED: "Revisione interna completata", CHANGES_REQUESTED: "Correzioni richieste" };
const outcomes = { ELIGIBLE: "Compatibile con le regole valutate", NOT_ELIGIBLE: "Requisiti non soddisfatti", NOT_DETERMINABLE: "Non determinabile con questi dati" };
const classifications = { SATISFIED: "Soddisfatto", NOT_SATISFIED: "Non soddisfatto", INFORMATION_REQUIRED: "Informazioni necessarie", CONFLICT_REQUIRES_REVIEW: "Conflitto da esaminare", NOT_APPLICABLE: "Non applicabile" };
const actions = { ACQUIRE_MISSING_INFORMATION: "Acquisire le informazioni mancanti", RESOLVE_CONFLICTING_EVIDENCE: "Chiarire le prove in conflitto", VERIFY_UNSATISFIED_REQUIREMENT: "Verificare il requisito non soddisfatto" };

function ReviewCard({ review }: { review: ConversationDossierReview }) {
  return <div className={styles.factRevision}>
    <p><strong>{reviewLabels[review.decision]}</strong> · revisione {review.revision}</p>
    <p>{review.actor_display_name} · {date(review.created_at)}</p><p>{review.notes}</p>
    <details><summary>Riferimento della revisione</summary><p>ID: {review.review_id}</p><p>Hash contenuto esaminato: {review.content_sha256}</p></details>
  </div>;
}

function SavedDocumentLink({ scope, projectId, source }: { scope: Scope; projectId: string; source: ConversationEvidenceDocument }) {
  const [busy, setBusy] = useState(false); const [error, setError] = useState<MutationErrorState | null>(null);
  const [link, setLink] = useState<{ url: string; expires: string } | null>(null);
  const reads = useRef(0);
  useEffect(() => () => { reads.current += 1; }, []);
  async function prepare() {
    if (busy) return;
    const id = ++reads.current; setBusy(true); setError(null); setLink(null);
    try {
      const result = await afosApi.intake.downloadDocument(scope[0], scope[1], projectId, source.dossier_id, source.document_id);
      if (reads.current !== id) return;
      if (result.document.document_id !== source.document_id || result.document.dossier_id !== source.dossier_id ||
          result.document.status !== "AVAILABLE" || result.document.revision !== source.revision ||
          result.document.sha256_digest !== source.sha256_digest) {
        setError({ kind: "CONFLICT", message: "Il documento corrente è diverso dalla registrazione nello snapshot. Il riferimento storico resta consultabile.", retryable: false });
        return;
      }
      if (!["https:", "http:"].includes(new URL(result.download_url).protocol)) throw new Error();
      setLink({ url: result.download_url, expires: result.download_expires_at });
    } catch (e) { if (reads.current === id) setError(toMutationErrorState(e)); }
    finally { if (reads.current === id) setBusy(false); }
  }
  return <div className={styles.factForm}>
    <button type="button" disabled={busy} onClick={() => void prepare()}>{busy ? "Preparazione apertura…" : "Prepara apertura PDF originale"}</button>
    {link && <a href={link.url} target="_blank" rel="noopener noreferrer">Apri PDF · link valido fino alle {new Date(link.expires).toLocaleTimeString("it-IT", { timeZone: "Europe/Rome" })}</a>}
    <MutationAlert error={error} />
  </div>;
}

function DossierContents({ content, scope }: { content: ConversationDossierContent; scope: Scope }) {
  const prefix = useId();
  const evaluation = content.evaluation;
  const anchor = (id: string) => `${prefix}-evidence-${content.evidence_inventory.findIndex(item => item.evidence_id === id)}`;
  return <>
    <h3>Dossier interno di pre-ammissibilità</h3>
    <p><strong>{outcomes[evaluation.outcome]}</strong></p>
    <p>Misura: {evaluation.pack.measure_id} · {evaluation.pack.measure_version}. Rule Pack: {evaluation.pack.rule_pack_id} · {evaluation.pack.rule_pack_version}.</p>
    <p>Valutazione del {date(evaluation.created_at)}, richiesta da {evaluation.actor_display_name}. Data di riferimento delle regole: {content.as_of}.</p>
    <p>Questo dossier descrive lo snapshot salvato. La revisione interna non modifica l'esito né autorizza il rilascio esterno.</p>
    <section className={styles.factCard} aria-label="Requisiti del dossier"><h4>Requisiti ({content.requirements.length})</h4>
      {content.requirements.map(rule => <details key={rule.rule_id} className={styles.factCard}>
        <summary>{classifications[rule.operational_classification]} · {rule.title}</summary>
        <p>{rule.message}</p><p>Regola {rule.rule_id}, versione {rule.rule_version} · {rule.state} · {rule.reason_code}</p>
        <p>Dato richiesto: {rule.fact_path}</p>
        <h5>Riferimenti normativi del Rule Pack</h5><ul>{rule.normative_references.map((ref, index) => <li key={index}>{ref.source_id} · {ref.source_version} · {ref.locator}</li>)}</ul>
        <h5>Evidenze usate</h5>
        {rule.used_evidence_ids.length ? <ul>{rule.used_evidence_ids.map(id => {
          const item = content.evidence_inventory.find(evidence => evidence.evidence_id === id);
          return <li key={id}><a href={`#${anchor(id)}`}>{item?.fact_path ?? id}</a>
            {rule.applicability_evidence_ids.includes(id) && " · applicabilità"}
            {rule.conflicting_evidence_ids.includes(id) && " · in conflitto"}</li>;
        })}</ul> : <p>Nessuna evidenza usata per questa regola.</p>}
      </details>)}
    </section>
    <section className={styles.factCard} aria-label="Azioni e dati mancanti"><h4>Punti da approfondire</h4>
      {content.actions.length ? <ul>{content.actions.map(item => <li key={item.rule_id}>{actions[item.action_type]}: {item.fact_path} ({item.rule_id}).</li>)}</ul>
        : <p>Il motore non segnala azioni per le regole modellate.</p>}
      {!!evaluation.missing_fact_paths.length && <><h5>Fatti non forniti</h5><ul>{evaluation.missing_fact_paths.map(path => <li key={path}>{path}</li>)}</ul></>}
    </section>
    <section className={styles.factCard} aria-label="Prove del dossier"><h4>Prove disponibili nello snapshot ({content.evidence_inventory.length})</h4>
      {!content.evidence_inventory.length && <p>Nessuna prova fornita nella valutazione.</p>}
      {content.evidence_inventory.map(item => {
        const document = evaluation.document_mappings.find(mapping => mapping.fact_id === item.fact_path && mapping.source.document_id === item.document_id);
        const declaration = evaluation.mappings.find(mapping => mapping.fact_id === item.fact_path);
        return <article key={item.evidence_id} id={anchor(item.evidence_id)} tabIndex={-1} className={styles.factRevision}>
          <h5>{item.fact_path}</h5>
          {document ? <><p>Valore utilizzato: <strong>{document.value}</strong></p>
            <p>{document.source.display_name} · pagina {document.page} · revisione registrazione {document.source.revision}</p>
            <blockquote>{document.quote}</blockquote><p>Verifica dichiarata da {document.verified_by_name} il {date(document.verified_at)}.</p>
            <details><summary>Identità del PDF</summary><p>ID: {document.source.document_id} · versione contenuto {item.document_version}</p><p>SHA-256: {document.source.sha256_digest}</p></details>
            <SavedDocumentLink key={`${document.source.document_id}:${document.source.revision}:${document.source.sha256_digest}`} scope={scope} projectId={content.project_id} source={document.source} /></>
            : declaration ? <><p>Valore utilizzato: <strong>{declaration.value}</strong></p><p>Dichiarazione originale: {declaration.source.value}</p>
              <p>Confermata da {declaration.source.actor_display_name}, revisione {declaration.source.revision}, il {date(declaration.source.created_at)}.</p>
              {declaration.source.provenance.quote && <blockquote>{declaration.source.provenance.quote}</blockquote>}
              <p>Interpretazione per la valutazione: {evaluation.actor_display_name}.</p></>
              : <p>Riferimento conservato: {item.evidence_id}</p>}
          <p>Provenienza: {item.source_type} · {item.extraction_method}</p>
        </article>;
      })}
    </section>
    <section className={styles.factCard} aria-label="Limiti del dossier"><h4>Ambito e limiti</h4><ul>{content.limitations.map(item => <li key={item}>{item}</li>)}</ul></section>
    <details><summary>Identità e tracciabilità</summary><p>Dossier: {content.dossier_id}</p><p>Progetto: {content.project_id}</p><p>Valutazione: {evaluation.evaluation_id}</p><p>Snapshot: {evaluation.snapshot_sha256}</p><p>Hash dossier del motore: {content.dossier_sha256}</p>
      {evaluation.document_scope && <p>Catalogo documentale esaminato: {evaluation.document_scope.display_name}, {evaluation.document_scope.documents.length} PDF{evaluation.document_scope.truncated ? " (catalogo limitato ai primi 100)" : ""}.</p>}
    </details>
  </>;
}

function ReviewHistory({ scope, evaluationId, version }: { scope: Scope; evaluationId: string; version: number }) {
  const [page, setPage] = useState<ConversationDossierReviewHistory | null>(null);
  const [busy, setBusy] = useState(false); const [error, setError] = useState<MutationErrorState | null>(null);
  const [reload, setReload] = useState(0); const reads = useRef(0); const [o, w, c] = scope;
  useEffect(() => {
    const id = ++reads.current; setBusy(true); setError(null); setPage(null);
    void afosApi.conversations.dossierReviews(o, w, c, evaluationId)
      .then(value => { if (reads.current === id) setPage(value); })
      .catch(e => { if (reads.current === id) setError(toMutationErrorState(e)); })
      .finally(() => { if (reads.current === id) setBusy(false); });
    return () => { reads.current += 1; };
  }, [o, w, c, evaluationId, version, reload]);
  return <details className={styles.factCard}><summary>Storico delle revisioni umane</summary>
    <MutationAlert error={error} />{busy && <p role="status">Caricamento revisioni…</p>}
    {page?.items.length === 0 && <p>Nessuna revisione registrata.</p>}
    {page?.items.map(item => <ReviewCard key={item.review_id} review={item} />)}
    {page?.next_cursor && <button type="button" disabled={busy} onClick={async () => {
      const id = ++reads.current; setBusy(true); setError(null);
      try { const next = await afosApi.conversations.dossierReviews(...scope, evaluationId, page.next_cursor!);
        if (reads.current === id) setPage(current => ({ ...next, items: [...(current?.items ?? []), ...next.items] }));
      } catch (e) { if (reads.current === id) setError(toMutationErrorState(e)); }
      finally { if (reads.current === id) setBusy(false); }
    }}>Revisioni precedenti</button>}
    <button type="button" disabled={busy} onClick={() => setReload(value => value + 1)}>Aggiorna storico</button>
  </details>;
}

export function ConversationDossier({ scope, evaluationId }: { scope: Scope; evaluationId: string }) {
  const [dossier, setDossier] = useState<ConversationDossierRead | null>(null);
  const [loading, setLoading] = useState(false); const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MutationErrorState | null>(null); const [stale, setStale] = useState(false);
  const [decision, setDecision] = useState<DossierReviewDecision | "">(""); const [notes, setNotes] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [pending, setPending] = useState<ReviewConversationDossierRequest | null>(null);
  const [saved, setSaved] = useState<ConversationDossierReview | null>(null);
  const mounted = useRef(true); const reads = useRef(0); const inFlight = useRef(false);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; reads.current += 1; }; }, []);
  const disabled = busy || loading || pending !== null || stale || !dossier?.can_review;

  async function loadDossier() {
    if (inFlight.current || pending || loading) return;
    const id = ++reads.current; setLoading(true); setError(null); setConfirmed(false); setStale(true);
    try { const value = await afosApi.conversations.dossier(...scope, evaluationId);
      if (mounted.current && reads.current === id) {
        setDossier(value); setStale(false); setDecision(""); setNotes(""); setSaved(null);
      }
    } catch (e) { if (mounted.current && reads.current === id) setError(toMutationErrorState(e)); }
    finally { if (mounted.current && reads.current === id) setLoading(false); }
  }

  async function saveReview() {
    if (inFlight.current || loading || (!pending && (disabled || !dossier || !decision || !notes.trim() || !confirmed))) return;
    const payload: ReviewConversationDossierRequest = pending ?? {
      idempotency_key: crypto.randomUUID(), expected_revision: dossier!.revision,
      content_sha256: dossier!.content_sha256, decision: decision as DossierReviewDecision,
      notes, human_confirmed: true,
    };
    inFlight.current = true; setBusy(true); setPending(payload); setError(null); setSaved(null);
    try {
      const result = await afosApi.conversations.reviewDossier(...scope, evaluationId, payload);
      if (mounted.current) {
        setSaved(result); setPending(null); setConfirmed(false); setStale(true);
        setDossier(current => current ? { ...current, revision: result.revision,
          review_state: result.content_sha256 === current.content_sha256 ? result.decision : "UNREVIEWED",
          latest_review: result } : current);
      }
    } catch (e) {
      if (mounted.current) {
        if (e instanceof AfosHttpError && [400, 401, 403, 404, 409, 413, 415].includes(e.status)) {
          setPending(null); setConfirmed(false); if (e.status === 409) setStale(true);
        }
        setError(toMutationErrorState(e));
      }
    } finally { inFlight.current = false; if (mounted.current) setBusy(false); }
  }
  function submit(event: FormEvent) { event.preventDefault(); void saveReview(); }

  return <section className={styles.factCard} aria-label="Dossier interno e revisione">
    <button type="button" disabled={loading || busy || pending !== null} onClick={() => void loadDossier()}>{dossier ? "Ricarica dossier e stato revisione" : "Apri dossier interno e revisione"}</button>
    {loading && <p role="status">Lettura del dossier salvato…</p>}<MutationAlert error={error} />
    {dossier && <>
      <p><strong>{reviewLabels[dossier.review_state]}</strong>{dossier.revision > 0 && ` · revisione ${dossier.revision}`}</p>
      <DossierContents content={dossier.content} scope={scope} />
      {dossier.latest_review && <><h4>Ultima revisione caricata</h4><ReviewCard review={dossier.latest_review} />
        {dossier.latest_review.content_sha256 !== dossier.content_sha256 && <p>Questa revisione riguarda una versione diversa del contenuto. Occorre una nuova revisione.</p>}</>}
      {!dossier.can_review && <p>Il tuo accesso o lo stato del progetto consentono soltanto la consultazione.</p>}
      <form className={styles.factForm} onSubmit={submit}>
        <h4>Registra una revisione interna</h4>
        <label>Esito della revisione<select value={decision} disabled={disabled} required onChange={event => { setDecision(event.target.value as DossierReviewDecision | ""); setConfirmed(false); }}>
          <option value="">Seleziona</option><option value="REVIEWED">Revisione interna completata</option><option value="CHANGES_REQUESTED">Correzioni richieste</option>
        </select></label>
        <label>Note e motivazione<textarea rows={4} maxLength={2000} required disabled={disabled} value={notes} onChange={event => { setNotes(event.target.value); setConfirmed(false); }} /></label>
        <label className={styles.factCheck}><input type="checkbox" checked={confirmed} disabled={disabled} onChange={event => setConfirmed(event.target.checked)} />Ho esaminato requisiti, prove, dati mancanti e limiti di questo dossier. Registro la mia revisione interna.</label>
        <p>La revisione completata non equivale ad ammissibilità né a rilascio. Eventuali correzioni dei dati richiedono una nuova valutazione; questo dossier conserva il risultato originale.</p>
        <button type="submit" disabled={disabled || !decision || !notes.trim() || !confirmed}>{busy ? "Salvataggio revisione…" : "Salva revisione interna"}</button>
      </form>
      {stale && <p>Ricarica il dossier e lo stato delle revisioni prima di registrarne un'altra.</p>}
      {saved && <p role="status">Revisione {saved.revision} registrata: {reviewLabels[saved.decision]}.</p>}
      <ReviewHistory scope={scope} evaluationId={evaluationId} version={dossier.revision} />
      <DossierRelease key={[...scope, evaluationId].join(":")} scope={scope} evaluationId={evaluationId} reviewRevision={dossier.revision}
        blocked={busy || loading || pending !== null || stale} />
    </>}
    {pending && !busy && <><p>Il salvataggio non è confermato. Riprova la stessa richiesta per recuperare un'eventuale revisione già registrata. Se lasci la pagina, consulta lo storico prima di crearne una nuova.</p><button type="button" onClick={() => void saveReview()}>Riprova la stessa revisione</button></>}
  </section>;
}
