"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { afosApi, AfosHttpError, toMutationErrorState, type MutationErrorState } from "@/lib/api/afosApiClient";
import { createMutationController } from "@/lib/api/mutationController";
import { MutationAlert } from "@/lib/components/mutationAlert/mutationAlert";
import type { ConversationRead, MessageRead, Page, ResearchFocus, TurnList, TurnRead } from "@/lib/types/api/conversations.types";
import { copy } from "@/lib/i18n";
import styles from "./conversationWorkspace.module.scss";
import { ResearchArtifact, ResearchFocusSummary } from "./researchReport";
import { MessageContent } from "./messageContent";
import { ConversationFacts } from "./conversationFacts";
import { ConversationEvaluation } from "./conversationEvaluation";

type Scope = { organizationId: string; workspaceId: string };

export function NewConversation({ organizationId, workspaceId, projectId }: Scope & { projectId?: string }) {
  const router = useRouter();
  const key = useRef<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MutationErrorState | null>(null);
  const [controller] = useState(() => createMutationController({
    onBusy: setBusy, onError: setError, onRetry: () => {},
    onUnauthorized: () => router.push("/landing"),
  }));
  return <div className={styles.actions}>
    <button type="button" disabled={busy} onClick={() => void controller.run(async () => {
      key.current ??= crypto.randomUUID();
      const c = await afosApi.conversations.create(organizationId, workspaceId, key.current, projectId);
      router.push(`/projects/${c.project_id}/conversations/${c.conversation_id}`);
      router.refresh();
    })}>{busy ? copy.conversation.creating : error ? copy.conversation.retryCreate : copy.conversation.create}</button>
    <MutationAlert error={error} />
  </div>;
}

export function ConversationList({ organizationId, workspaceId, projectId, initial }: Scope & { projectId: string; initial: Page<ConversationRead> }) {
  const [page, setPage] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MutationErrorState | null>(null);
  return <section className={styles.list} aria-label="Conversazioni del progetto">
    <h2>Conversazioni</h2>
    <NewConversation organizationId={organizationId} workspaceId={workspaceId} projectId={projectId} />
    {!page.items.length && <p>Nessuna conversazione. Puoi iniziare senza creare un dossier.</p>}
    <ul>{page.items.map((c) => <li key={c.conversation_id}><Link href={`/projects/${projectId}/conversations/${c.conversation_id}`}>
      Conversazione del {new Date(c.created_at).toLocaleString("it-IT")}
    </Link></li>)}</ul>
    {page.next_cursor && <button disabled={busy} onClick={async () => {
      if (busy) return;
      setBusy(true);
      try {
        const next = await afosApi.conversations.list(organizationId, workspaceId, projectId, page.next_cursor!);
        setPage({ ...next, items: [...page.items, ...next.items] });
      } catch (e) { setError(toMutationErrorState(e)); } finally { setBusy(false); }
    }}>Altre conversazioni</button>}
    <MutationAlert error={error} />
  </section>;
}

export function ConversationWorkspace({ organizationId, workspaceId, conversation, initialMessages, initialTurns }: Scope & {
  conversation: ConversationRead; initialMessages: Page<MessageRead>; initialTurns: TurnList;
}) {
  const scope = [organizationId, workspaceId, conversation.conversation_id] as const;
  const [messages, setMessages] = useState(initialMessages);
  const [turns, setTurns] = useState(initialTurns);
  const [factsVersion, setFactsVersion] = useState(0);
  const factsChanged = useCallback(() => setFactsVersion(value => value + 1), []);
  const [draft, setDraft] = useState("");
  const [intent, setIntent] = useState<"conversation" | "opportunity_research">(initialTurns.items[0]?.intent ?? "conversation");
  const [researchFocus, setResearchFocus] = useState<ResearchFocus | null>(() => {
    const previous = initialTurns.items[0];
    return previous?.research_report_turn_id ? {
      research_report_turn_id: previous.research_report_turn_id,
      research_opportunity_index: previous.research_opportunity_index ?? null,
    } : null;
  });
  const composer = useRef<HTMLTextAreaElement>(null);
  const [phase, setPhase] = useState<"idle" | "sending" | "generating">("idle");
  const [cooldownNow, setCooldownNow] = useState<number | null>(null);
  const [error, setError] = useState<MutationErrorState | null>(null);
  const busy = useRef(false);
  const pending = useRef<{ key: string; content: string; intent: typeof intent; focus: ResearchFocus | null } | null>(null);
  const latest = turns.items[0];
  const messageSequence = messages.items.reduce((max, item) => Math.max(max, item.sequence), 0);
  const conversationVersion = `${latest?.turn_id ?? ""}:${latest?.updated_at ?? ""}:${messageSequence}`;
  const hasSavedReport = turns.items.some(t => t.report_available);
  const budgetBlocked = intent === "opportunity_research"
    ? turns.research_blocked_by_budget : turns.generation_blocked_by_budget;
  const latestBudgetBlocked = latest?.intent === "opportunity_research"
    ? turns.research_blocked_by_budget : turns.generation_blocked_by_budget;
  const active = latest?.status === "RUNNING" || latest?.status === "PENDING";
  const rateLimited = latest?.status === "FAILED" && latest.error_code === "rate_limited";
  const cooldownEnd = rateLimited ? Date.parse(latest.updated_at) + 30000 : 0;
  const cooldownRemaining = rateLimited
    ? cooldownNow === null || !Number.isFinite(cooldownEnd)
      ? null : Math.max(0, Math.ceil((cooldownEnd - cooldownNow) / 1000))
    : 0;

  useEffect(() => {
    if (!rateLimited) return;
    // Local clock only: the cooldown never starts a network request or a retry.
    const timer = setInterval(() => {
      const now = Date.now();
      setCooldownNow(now);
      if (now >= cooldownEnd) clearInterval(timer);
    }, 250);
    return () => clearInterval(timer);
  }, [rateLimited, cooldownEnd]);

  async function refresh() {
    const [m, t] = await Promise.all([afosApi.conversations.messages(...scope), afosApi.conversations.turns(...scope)]);
    setMessages(m); setTurns(t);
  }

  // GET only: reopening a browser never starts an external provider request.
  useEffect(() => {
    if (latest?.status !== "RUNNING" && latest?.status !== "PENDING") return;
    const timer = setInterval(() => { void refresh().catch((e) => setError(toMutationErrorState(e))); }, 4000);
    return () => clearInterval(timer);
    // Scope remains fixed because the workspace is keyed by conversation ID.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [latest?.status]);

  async function generate(turn: TurnRead) {
    setPhase("generating");
    const result = await afosApi.conversations.generate(...scope, turn.turn_id, crypto.randomUUID(), turn.intent);
    setTurns((current) => ({ ...current, items: [result, ...current.items.filter((t) => t.turn_id !== result.turn_id)] }));
    await refresh();
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    if (busy.current || !draft.trim() || (active && !pending.current)) return;
    busy.current = true; setPhase("sending"); setError(null);
    pending.current ??= { key: crypto.randomUUID(), content: draft, intent, focus: intent === "conversation" ? researchFocus : null };
    try {
      const turn = await afosApi.conversations.send(...scope, pending.current.key, pending.current.content, pending.current.intent, pending.current.focus);
      if (turn.intent === "opportunity_research") setResearchFocus(null);
      pending.current = null; setDraft("");
      await refresh();
      await generate(turn);
    } catch (e) {
      if (e instanceof AfosHttpError && [400, 401, 403, 404, 409, 413, 415].includes(e.status)) pending.current = null;
      setError(toMutationErrorState(e));
      await refresh().catch(() => {});
    } finally { busy.current = false; setPhase("idle"); }
  }

  async function retry() {
    if (!latest || busy.current || cooldownRemaining !== 0) return;
    busy.current = true; setError(null);
    try { await generate(latest); }
    catch (e) { setError(toMutationErrorState(e)); await refresh().catch(() => {}); }
    finally { busy.current = false; setPhase("idle"); }
  }

  const canRetry = latest && (latest.status === "FAILED" || latest.status === "PENDING") && latest.attempt_count < 3;
  const available = intent === "opportunity_research" ? turns.research_available : turns.generation_available;
  const retryAvailable = latest?.intent === "opportunity_research" ? turns.research_available : turns.generation_available;
  return <section className={styles.workspace} aria-labelledby="conversation-title" tabIndex={0}>
    <header><Link href={`/projects/${conversation.project_id}`}>← Progetto e conversazioni</Link>
      <h1 id="conversation-title">{copy.conversation.title}</h1>
      <p>{copy.conversation.notice}</p>
    </header>
    <ConversationFacts scope={scope} refreshToken={conversationVersion} onChanged={factsChanged} />
    <ConversationEvaluation scope={scope} projectId={conversation.project_id} refreshToken={`${conversationVersion}:${factsVersion}`} />
    <div className={styles.history} aria-label="Cronologia messaggi" aria-live="polite">
      {!messages.items.length && <p className={styles.empty}>Descrivi il tuo progetto o scrivi una domanda. La conversazione sarà salvata nel progetto.</p>}
      {messages.items.map((m) => <article key={m.message_id} className={m.role === "user" ? styles.user : styles.assistant}>
        <strong>{m.role === "user" ? "Tu / team" : "AFOS"}</strong>
        {m.role === "assistant"
          ? <MessageContent content={m.content} className={styles.markdown} tableClassName={styles.tableScroll} />
          : <p>{m.content}</p>}
      </article>)}
      {messages.next_cursor && <button disabled={phase !== "idle"} onClick={async () => {
        try {
          const next = await afosApi.conversations.messages(...scope, messages.next_cursor!);
          setMessages({ ...next, items: [...messages.items, ...next.items] });
        } catch (e) { setError(toMutationErrorState(e)); }
      }}>Carica messaggi successivi</button>}
    </div>
    {turns.items.filter(t => t.report_available).slice().reverse().map(t => <div key={t.turn_id}>
      <p>Report del messaggio inviato il {new Date(t.created_at).toLocaleString("it-IT")}</p>
      <ResearchArtifact scope={scope} turnId={t.turn_id}
        selectionDisabled={phase !== "idle" || Boolean(active) || Boolean(pending.current)}
        onSelect={focus => {
          setResearchFocus(focus); setIntent("conversation");
          composer.current?.focus();
        }} />
    </div>)}
    {turns.next_cursor && <button disabled={phase !== "idle"} onClick={async () => {
      try {
        const next = await afosApi.conversations.turns(...scope, turns.next_cursor!);
        setTurns(current => ({ ...next, items: [...current.items, ...next.items] }));
      } catch (e) { setError(toMutationErrorState(e)); }
    }}>Ricerche e turni precedenti</button>}
    <div role="status">
      {(phase === "generating" || latest?.status === "RUNNING") && latest?.intent === "opportunity_research" && <p>Ricerca in corso: profilo, discovery e lettura delle fonti. Il report sarà salvato qui.</p>}
      {budgetBlocked && <p>Budget operativo insufficiente per questa attività. Invio e retry sono bloccati: nuovi messaggi non ripristinano il budget. I messaggi e i report salvati restano consultabili. Serve un’autorizzazione operativa separata prima di riprendere.</p>}
      {intent === "opportunity_research" && !turns.research_available && !budgetBlocked && <p>Ricerca esterna non disponibile. Non è possibile fornire una ricerca aggiornata; i report salvati restano consultabili.</p>}
      {phase === "sending" && "Invio del messaggio…"}
      {(phase === "generating" || latest?.status === "RUNNING") && "Messaggio salvato. Generazione in corso…"}
      {phase === "idle" && latest?.status === "PENDING" && "Messaggio salvato. Avvia la risposta per continuare."}
      {phase === "idle" && latest?.status === "FAILED" && <p>
        {latestBudgetBlocked || latest.error_code === "budget_exhausted" ? "Risposta bloccata dal budget operativo."
          : rateLimited ? "Generazione fallita per una limitazione del provider."
          : latest.error_code === "invalid_output" && latest.intent === "conversation"
            ? "Risposta non pubblicata: il formato o i riferimenti alle fonti non hanno superato i controlli."
            : "Generazione fallita."}
        {" Il messaggio è conservato. Non ci sarà un nuovo tentativo automatico."}
      </p>}
      {intent === "conversation" && !turns.generation_available && !budgetBlocked && <p>La generazione è temporaneamente indisponibile. La cronologia resta accessibile.</p>}
      {phase === "idle" && rateLimited && canRetry && <p>
        {cooldownRemaining === null ? "Verifica del cooldown locale…"
          : cooldownRemaining > 0 ? `Retry manuale disponibile tra ${cooldownRemaining} secondi (cooldown locale). Attendere non avvia una risposta.`
          : "Cooldown locale terminato: puoi riprovare manualmente sullo stesso messaggio. La disponibilità del provider non è garantita."}
      </p>}
      {latest?.attempt_count === 3 && latest.status === "FAILED" && <p>Tentativi esauriti per l’ultimo messaggio inviato. I tre tentativi restano conservati.{!budgetBlocked && " Puoi inviare un nuovo messaggio, che avrà un turno distinto."}</p>}
    </div>
    {canRetry && <button disabled={phase !== "idle" || !retryAvailable || cooldownRemaining !== 0} onClick={() => void retry()}>
      {latest.status === "PENDING" ? copy.conversation.startResponse : copy.conversation.retryResponse}
    </button>}
    <MutationAlert error={error} />
    {pending.current && error && <p>Invio non confermato. Riprova invio recupera lo stesso messaggio senza duplicarlo.</p>}
    <form className={styles.composer} onSubmit={send}>
      <label htmlFor="conversation-intent">Attività</label>
      <select id="conversation-intent" value={intent} disabled={phase !== "idle" || Boolean(pending.current)} onChange={e => setIntent(e.target.value as typeof intent)}>
        <option value="conversation">{hasSavedReport ? "Conversazione · approfondisci le fonti salvate" : "Conversazione"}</option>
        <option value="opportunity_research">Cerca bandi e opportunità</option>
      </select>
      {intent === "opportunity_research" && <p>Descrivi azienda e investimento. Riutilizzo le informazioni della conversazione e chiedo solo quelle necessarie. Ogni invio avvia una nuova ricerca.</p>}
      {hasSavedReport && intent === "opportunity_research" && <p>Per approfondire un risultato salvato, usa “Approfondisci questo report” o “Approfondisci questo bando” nel report.</p>}
      {intent === "conversation" && researchFocus && <div className={styles.researchFocus} aria-live="polite">
        <ResearchFocusSummary key={researchFocus.research_report_turn_id} scope={scope} focus={researchFocus} />
        <button type="button" disabled={phase !== "idle" || Boolean(active) || Boolean(pending.current)}
          onClick={() => setResearchFocus(null)}>Usa l’ultimo report</button>
      </div>}
      {(hasSavedReport || researchFocus) && intent === "conversation" && <p>
        {researchFocus ? "La risposta usa il contesto selezionato e dà priorità agli estratti collegati al bando, quando indicato. "
          : "La risposta usa gli estratti dell’ultimo report salvato. Puoi scegliere un report o un bando da approfondire con i pulsanti nel report. "}
        Il contesto può includere solo parte degli estratti salvati. Nessuna nuova ricerca o lettura di allegati: le informazioni mancanti saranno dichiarate.
        {" La risposta distingue informazioni tratte dalle fonti, interpretazioni e dati mancanti; gli estratti citati sono riportati in fondo."}
      </p>}
      <label htmlFor="conversation-message">Messaggio</label>
      <textarea ref={composer} id="conversation-message" value={draft} maxLength={8000} rows={4} required
        disabled={phase !== "idle" || Boolean(pending.current)} onChange={(e) => setDraft(e.target.value)} />
      <button type="submit" disabled={phase !== "idle" || !draft.trim() || (Boolean(active) && !pending.current) || !available}>
        {pending.current ? copy.conversation.retrySend : copy.conversation.send}
      </button>
    </form>
    <button className={styles.refresh} disabled={phase !== "idle"} onClick={() => void refresh().catch((e) => setError(toMutationErrorState(e)))}>{copy.conversation.refresh}</button>
  </section>;
}
