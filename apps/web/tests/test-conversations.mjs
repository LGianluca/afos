// Browser acceptance with a synthetic HTTP backend. Never calls an LLM provider.
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdir } from "node:fs/promises";
import { createRequire } from "node:module";
import { chromium } from "@playwright/test";

const require = createRequire(import.meta.url);
const id = (n) => `00000000-0000-0000-0000-${String(n).padStart(12, "0")}`;
const now = "2026-09-05T12:00:00Z";
const project = { project_id: id(3), organization_id: id(1), workspace_id: id(2), display_name: "Progetto sintetico", status: "ACTIVE", created_at: now, updated_at: now, created_by_user_id: id(4) };
const conversation = { ...project, conversation_id: id(5) };
const messages = [];
let turn;
let sends = 0;
let generations = 0;
let failSend = true;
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
  if (path.endsWith("/turns") && req.method === "GET") return reply({ ...pageOf(turn ? [turn] : []), generation_available: true });
  if (path.endsWith("/turns") && req.method === "POST") {
    sendKeys.push(payload.idempotency_key);
    if (failSend) { failSend = false; return reply({ message: "synthetic failure" }, 503); }
    sends++;
    messages.push({ message_id: id(6), conversation_id: id(5), sequence: 1, role: "user", content: payload.content, created_at: now, created_by_user_id: id(4) });
    turn = { turn_id: id(7), conversation_id: id(5), input_message_id: id(6), input_sequence: 1, status: "PENDING", attempt_count: 0, created_at: now, updated_at: now, deadline_at: "2099-01-01T00:00:00Z", error_code: null };
    return reply(turn, 201);
  }
  if (path.endsWith("/attempts")) {
    generations++;
    turn.status = "RUNNING";
    await new Promise((resolve) => setTimeout(resolve, 400));
    turn.attempt_count++;
    turn.status = generations === 1 ? "FAILED" : "SUCCEEDED";
    turn.error_code = generations === 1 ? "timeout" : null;
    if (generations > 1) messages.push({ message_id: id(8), conversation_id: id(5), sequence: 2, role: "assistant", content: "Risposta sintetica per il test UI. Non è una valutazione di ammissibilità.", created_at: now, created_by_user_id: null });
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
  await page.getByLabel("Messaggio", { exact: true }).fill("Vorrei descrivere il mio progetto digitale.");
  await page.getByRole("button", { name: "Invia messaggio", exact: true }).click();
  await page.getByRole("button", { name: "Riprova invio", exact: true }).waitFor();
  assert.equal(await page.getByLabel("Messaggio", { exact: true }).inputValue(), "Vorrei descrivere il mio progetto digitale.");
  await page.getByRole("button", { name: "Riprova invio", exact: true }).click();
  await page.getByRole("button", { name: "Riprova risposta", exact: true }).waitFor();
  assert.equal(sends, 1);
  assert.equal(new Set(sendKeys).size, 1);
  await page.reload();
  await page.getByRole("button", { name: "Riprova risposta", exact: true }).click();
  await page.getByText("Risposta sintetica per il test UI.", { exact: false }).waitFor();
  assert.equal(sends, 1);
  assert.equal(generations, 2);
  await page.reload();
  await page.getByText("Risposta sintetica per il test UI.", { exact: false }).waitFor();
  assert.equal(generations, 2, "reload must not generate");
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
  console.log("Conversation UI: creation, send failure, stable retry key, persisted failure, reload, explicit retry, project resume, desktop/mobile passed. Synthetic backend only.");
} catch (error) { console.error(output); throw error; } finally {
  await browser?.close();
  next?.kill();
  if (next && next.exitCode === null) await Promise.race([once(next, "exit"), new Promise((resolve) => setTimeout(resolve, 5000))]);
  backend.closeAllConnections();
  await new Promise((resolve) => backend.close(resolve));
}
