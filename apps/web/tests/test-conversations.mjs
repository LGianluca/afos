// Browser acceptance with a synthetic HTTP backend. Never calls an LLM provider.
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdir } from "node:fs/promises";
import { createRequire } from "node:module";
import { chromium, expect } from "@playwright/test";
import { verifyConversationScroll } from "./conversation-scroll.mjs";

const require = createRequire(import.meta.url);
const id = (n) => `00000000-0000-0000-0000-${String(n).padStart(12, "0")}`;
const now = "2026-09-05T12:00:00Z";
const project = { project_id: id(3), organization_id: id(1), workspace_id: id(2), display_name: "Progetto sintetico", status: "ACTIVE", created_at: now, updated_at: now, created_by_user_id: id(4) };
const conversation = { ...project, conversation_id: id(5) };
const messages = [];
const turnHistory = [];
const reports = new Map();
let turn;
let sends = 0;
let generations = 0;
let failSend = true;
let budgetBlocked = false;
const sendKeys = [];
const pageOf = (items) => ({ items, next_cursor: null });

async function listen(server) {
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  return server.address().port;
}

const backend = createServer(async (req, res) => {
  let raw = "";
  for await (const chunk of req) raw += chunk;
  const payload = raw ? JSON.parse(raw) : {};
  const path = new URL(req.url, "http://localhost").pathname;
  const reply = (value, status = 200) => { res.writeHead(status, { "content-type": "application/json" }); res.end(JSON.stringify(value)); };
  if (path === "/health") return reply({ status: "ok" });
  if (path === "/v1/auth/me") return reply({ user_id: id(4), display_name: "Test", status: "ACTIVE", created_at: now, updated_at: now });
  if (path === "/v1/organizations") return reply(pageOf([{ organization_id: id(1), display_name: "Team test", status: "ACTIVE" }]));
  if (path.endsWith("/workspaces")) return reply(pageOf([{ workspace_id: id(2), organization_id: id(1), display_name: "Test", status: "ACTIVE" }]));
  if (path.endsWith("/projects")) return reply(pageOf([project]));
  if (path.endsWith(`/projects/${id(3)}`)) return reply(project);
  if (path.endsWith("/conversations")) return reply(req.method === "POST" ? conversation : pageOf([conversation]));
  if (path.endsWith(`/conversations/${id(5)}`)) return reply(conversation);
  if (path.endsWith("/messages")) return reply(pageOf(messages));
  if (path.endsWith("/report")) return reply(reports.get(path.split("/").at(-2)) ?? {}, reports.has(path.split("/").at(-2)) ? 200 : 404);
  if (path.endsWith("/turns") && req.method === "GET") return reply({ ...pageOf(turnHistory), generation_available: !budgetBlocked, research_available: !budgetBlocked, generation_blocked_by_budget: budgetBlocked, research_blocked_by_budget: budgetBlocked });
  if (path.endsWith("/turns") && req.method === "POST") {
    sendKeys.push(payload.idempotency_key);
    if (failSend) { failSend = false; return reply({ message: "synthetic failure" }, 503); }
    sends++;
    messages.push({ message_id: id(10 * sends + 6), conversation_id: id(5), sequence: messages.length + 1, role: "user", content: payload.content, created_at: now, created_by_user_id: id(4) });
    turn = { turn_id: id(10 * sends + 7), conversation_id: id(5), input_message_id: id(10 * sends + 6), input_sequence: messages.length, intent: payload.intent ?? "conversation", report_available: false, status: "PENDING", attempt_count: 0, created_at: now, updated_at: now, deadline_at: "2099-01-01T00:00:00Z", error_code: null };
    turnHistory.unshift(turn);
    return reply(turn, 201);
  }
  if (path.endsWith("/attempts")) {
    generations++;
    turn.status = "RUNNING";
    await new Promise((resolve) => setTimeout(resolve, 400));
    turn.attempt_count++;
    turn.status = generations === 1 ? "FAILED" : "SUCCEEDED";
    turn.error_code = generations === 1 ? "rate_limited" : null;
    if (turn.intent === "opportunity_research") {
      const missing = sends === 2;
      turn.report_available = true;
      reports.set(turn.turn_id, {
        schema_version: "afos.opportunity-research/v0", status: missing ? "NEEDS_INFORMATION" : "PARTIAL",
        profile: { facts: [] }, started_at: now, finished_at: now,
        missing_information: missing ? ["In quale regione si trova l’investimento?"] : [],
        opportunities: missing ? [] : [{ temporal_status: "OPEN", questions: ["Verificare dimensione azienda."], claims: [
          { field: "measure", text: "Voucher sintetico UI", nature: "SOURCE_FACT", evidence: [{ source_id: "s1", anchor: "page:1", quote: "Domande aperte per PMI." }] },
        ] }],
        hits: [], sources: missing ? [] : [{ source_id: "s1", title: "Avviso sintetico", status: "PARTIAL", requested_url: "https://authority.example/voucher", final_url: "https://authority.example/voucher", acquired_at: now, official_basis: "Ente sintetico", limitation: "Allegato non acquisito.", passages: [{ anchor: "page:1", text: "Domande aperte per PMI. <script>window.injected=true</script>" }] }],
        limitations: ["Copertura sintetica limitata."], notice: "Ricerca assistita, non ammissibilità deterministica.",
      });
    }
    if (generations > 1) messages.push({ message_id: id(10 * sends + 8), conversation_id: id(5), sequence: messages.length + 1, role: "assistant", content: turn.intent === "opportunity_research" ? "Report sintetico salvato." : "Risposta sintetica per il test UI. Non è una valutazione di ammissibilità.", created_at: now, created_by_user_id: null });
    return reply(turn);
  }
  reply({}, 404);
});

let next, browser;
let output = "";
try {
  const backendPort = await listen(backend);
  const reservation = createServer();
  const port = await listen(reservation);
  await new Promise((resolve) => reservation.close(resolve));
  const origin = `http://127.0.0.1:${port}`;
  next = spawn(process.execPath, [require.resolve("next/dist/bin/next"), "start", "-p", String(port)], {
    cwd: new URL("..", import.meta.url), windowsHide: true,
    env: { ...process.env, AFOS_API_BASE_URL: `http://127.0.0.1:${backendPort}` }, stdio: ["ignore", "pipe", "pipe"],
  });
  next.stdout.on("data", (data) => { output += data; });
  next.stderr.on("data", (data) => { output += data; });
  const deadline = Date.now() + 60000;
  while (true) {
    try { if ((await fetch(`${origin}/api/afos/health`)).ok) break; } catch {}
    if (Date.now() > deadline || next.exitCode !== null) throw new Error(output);
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  browser = await chromium.launch({ headless: true, ...(process.env.AFOS_BROWSER_EXECUTABLE ? { executablePath: process.env.AFOS_BROWSER_EXECUTABLE } : {}) });
  const page = await browser.newPage({ viewport: { width: 1365, height: 1000 }, reducedMotion: "reduce" });
  await page.context().addCookies([{ name: "afos_session", value: "synthetic-ui-token", url: origin }]);
  page.on("pageerror", (error) => console.error("UI error", error.message));
  page.on("response", (response) => { if (response.status() >= 400) console.error("HTTP", response.status(), response.url()); });
  await page.goto(`${origin}/conversations/new`);
  await page.getByRole("button", { name: "Nuova conversazione", exact: true }).click();
  await page.waitForURL(`**/projects/${id(3)}/conversations/${id(5)}`);
  await page.clock.install({ time: new Date(now) });
  await page.getByLabel("Messaggio", { exact: true }).fill("Vorrei descrivere il mio progetto digitale.");
  await page.getByRole("button", { name: "Invia messaggio", exact: true }).click();
  await page.getByRole("button", { name: "Riprova invio", exact: true }).waitFor();
  assert.equal(await page.getByLabel("Messaggio", { exact: true }).inputValue(), "Vorrei descrivere il mio progetto digitale.");
  await page.getByRole("button", { name: "Riprova invio", exact: true }).click();
  await page.getByText("Messaggio salvato. Generazione in corso…", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Riprova risposta", exact: true }).waitFor();
  assert.equal(sends, 1);
  assert.equal(new Set(sendKeys).size, 1);
  await page.getByText("Generazione fallita per una limitazione del provider.", { exact: false }).waitFor();
  await page.getByText("Non ci sarà un nuovo tentativo automatico.", { exact: false }).waitFor();
  await page.clock.runFor(1000);
  await expect(page.getByRole("button", { name: "Riprova risposta", exact: true })).toBeDisabled();
  assert.equal(generations, 1);
  await page.reload();
  await page.getByText("Generazione fallita per una limitazione del provider.", { exact: false }).waitFor();
  await page.clock.runFor(1000);
  await expect(page.getByRole("button", { name: "Riprova risposta", exact: true })).toBeDisabled();
  assert.equal(generations, 1, "reload during cooldown must not retry");
  await page.clock.fastForward(31000);
  await page.getByText("Cooldown locale terminato:", { exact: false }).waitFor();
  await expect(page.getByRole("button", { name: "Riprova risposta", exact: true })).toBeEnabled();
  assert.equal(generations, 1, "elapsed cooldown must not generate");
  assert.equal(messages.length, 1, "failed generation preserves the original user message");
  assert.equal(turnHistory.length, 1, "failed generation preserves the original turn");
  await page.getByRole("button", { name: "Riprova risposta", exact: true }).click();
  await page.getByText("Risposta sintetica per il test UI.", { exact: false }).waitFor();
  assert.equal(sends, 1);
  assert.equal(generations, 2);
  await page.reload();
  await page.getByText("Risposta sintetica per il test UI.", { exact: false }).waitFor();
  assert.equal(generations, 2, "reload must not generate");
  await page.getByLabel("Attività", { exact: true }).selectOption("opportunity_research");
  await page.getByLabel("Messaggio", { exact: true }).fill("Cerco bandi per la mia azienda.");
  await page.getByRole("button", { name: "Invia messaggio", exact: true }).click();
  await page.getByText("In quale regione si trova l’investimento?", { exact: true }).waitFor();
  await page.reload();
  assert.equal(await page.getByLabel("Attività", { exact: true }).inputValue(), "opportunity_research");
  await page.getByLabel("Messaggio", { exact: true }).fill("Piemonte, PMI manifatturiera, investimento software.");
  await page.getByRole("button", { name: "Invia messaggio", exact: true }).click();
  await page.getByRole("heading", { name: "Voucher sintetico UI", exact: true }).waitFor();
  assert.equal(generations, 4);
  await page.reload();
  await page.getByRole("heading", { name: "Voucher sintetico UI", exact: true }).waitFor();
  assert.equal(generations, 4, "research reload must not call provider");
  await page.getByRole("link", { name: "Fonte s1, page:1" }).click();
  const citedPassage = page.locator('details[id$="-s1-passage-page:1"]');
  await expect(citedPassage).toHaveAttribute("open", "");
  await expect(citedPassage).toBeFocused();
  await expect(citedPassage.getByText("Domande aperte per PMI.", { exact: false })).toBeVisible();
  assert.equal(generations, 4, "opening a saved citation must not generate a response");
  assert.equal(await page.evaluate(() => window.injected), undefined);
  assert.equal(await page.getByRole("region", { name: "Report ricerca opportunità" }).count(), 2);
  assert.ok(await page.getByLabel("Attività", { exact: true }).evaluate(el => el.getBoundingClientRect().height >= 44), "select text must not be clipped by global input height");
  const artifacts = new URL("../../../artifacts/conversation-ui/", import.meta.url);
  await mkdir(artifacts, { recursive: true });
  await page.screenshot({ path: new URL("desktop.png", artifacts).pathname.replace(/^\/(\w:)/, "$1"), fullPage: true });
  await page.evaluate(() => document.documentElement.classList.add("dark"));
  await page.screenshot({ path: new URL("desktop-dark.png", artifacts).pathname.replace(/^\/(\w:)/, "$1"), fullPage: true });
  await page.evaluate(() => document.documentElement.classList.remove("dark"));
  await page.setViewportSize({ width: 390, height: 844 });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.screenshot({ path: new URL("mobile.png", artifacts).pathname.replace(/^\/(\w:)/, "$1"), fullPage: true });
  await page.getByRole("link", { name: "Progetto e conversazioni", exact: false }).click();
  await page.getByRole("link", { name: "Conversazione del", exact: false }).click();
  await page.getByText("Risposta sintetica per il test UI.", { exact: false }).waitFor();
  await page.clock.resume();
  await verifyConversationScroll(page);
  assert.equal(generations, 4, "scroll and refresh must not generate");
  const researchTurn = turn.turn_id;
  await page.getByLabel("Attività", { exact: true }).selectOption("conversation");
  await page.getByText("La risposta usa i messaggi e gli estratti", { exact: false }).waitFor();
  await page.getByLabel("Messaggio", { exact: true }).fill("Approfondisci documenti e tempi del Voucher sintetico UI.");
  await page.getByRole("button", { name: "Invia messaggio", exact: true }).click();
  await expect.poll(() => generations).toBe(5);
  await expect(page.getByLabel("Messaggio", { exact: true })).toBeEnabled();
  assert.equal(turn.intent, "conversation");
  assert.notEqual(turn.turn_id, researchTurn);
  assert.equal(turn.attempt_count, 1);
  assert.equal(reports.size, 2, "follow-up preserves saved research reports");
  await page.reload();
  await page.getByText("La risposta usa i messaggi e gli estratti", { exact: false }).waitFor();
  assert.equal(generations, 5, "follow-up reload must not generate or duplicate");
  assert.equal(messages.length, 8);
  budgetBlocked = true;
  // Historical exhausted turn remains exhausted; UI must not suggest another
  // send into the same budget block. This is synthetic backend state only.
  turn.status = "FAILED"; turn.attempt_count = 3; turn.error_code = "unavailable";
  await page.getByRole("button", { name: "Aggiorna cronologia e stato", exact: true }).click();
  await page.getByText("Budget operativo insufficiente", { exact: false }).waitFor();
  await page.getByText("Tentativi esauriti per l’ultimo messaggio", { exact: false }).waitFor();
  assert.equal(await page.getByText("Puoi inviare un nuovo messaggio", { exact: false }).count(), 0);
  await page.getByLabel("Messaggio", { exact: true }).fill("Bozza conservata durante il blocco budget");
  await expect(page.getByRole("button", { name: "Invia messaggio", exact: true })).toBeDisabled();
  assert.equal(await page.getByRole("button", { name: "Riprova risposta", exact: true }).count(), 0);
  await page.getByRole("button", { name: "Aggiorna cronologia e stato", exact: true }).click();
  await expect(page.getByLabel("Messaggio", { exact: true })).toHaveValue("Bozza conservata durante il blocco budget");
  assert.equal(generations, 5);
  console.log("Conversation UI: creation, retry, research intent, missing profile, persistent partial report, citations, reload without generation, project resume, desktop/mobile passed. Synthetic backend only.");
} catch (error) { console.error(output); throw error; } finally {
  await browser?.close();
  next?.kill();
  if (next && next.exitCode === null) await Promise.race([once(next, "exit"), new Promise((resolve) => setTimeout(resolve, 5000))]);
  backend.closeAllConnections();
  await new Promise((resolve) => backend.close(resolve));
}
