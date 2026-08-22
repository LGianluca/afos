import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createServer } from "node:http";
import { once } from "node:events";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const nextBin = require.resolve("next/dist/bin/next", { paths: ["apps/web"] });
const webDir = new URL("..", import.meta.url);
const calls = [];

function listen(server) {
  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      server.off("error", reject);
      resolve(server.address().port);
    });
  });
}

function startNext(port, apiBaseUrl) {
  const env = { ...process.env };
  if (apiBaseUrl) env.AFOS_API_BASE_URL = apiBaseUrl;
  else delete env.AFOS_API_BASE_URL;
  const child = spawn(process.execPath, [nextBin, "dev", "-p", String(port)], {
    cwd: webDir,
    env,
    stdio: ["ignore", "pipe", "pipe"],
  });
  let output = "";
  child.stdout.on("data", (chunk) => { output += chunk; });
  child.stderr.on("data", (chunk) => { output += chunk; });
  return { child, output: () => output };
}

async function waitFor(url, processInfo) {
  const deadline = Date.now() + 30_000;
  while (Date.now() < deadline) {
    if (processInfo.child.exitCode !== null) {
      throw new Error(`Next exited before it was ready:\n${processInfo.output()}`);
    }
    try {
      const response = await fetch(url);
      if (response.status < 500 || response.status === 503) return;
    } catch {
      // Still starting.
    }
    await new Promise((resolve) => setTimeout(resolve, 150));
  }
  throw new Error(`Timed out waiting for Next:\n${processInfo.output()}`);
}

async function stop(child) {
  if (child.exitCode !== null) return;
  child.kill("SIGTERM");
  await Promise.race([
    once(child, "exit"),
    new Promise((resolve) => setTimeout(resolve, 5_000)),
  ]);
  if (child.exitCode === null) child.kill("SIGKILL");
}

const upstream = createServer(async (request, response) => {
  const body = [];
  for await (const chunk of request) body.push(chunk);
  calls.push({
    method: request.method,
    url: request.url,
    cookie: request.headers.cookie,
    body: Buffer.concat(body).toString(),
  });

  if (request.url === "/v1/auth/login") {
    response.writeHead(502, { "Content-Type": "application/json" });
    response.end('{"detail":"upstream-secret-do-not-leak"}');
    return;
  }
  response.writeHead(200, {
    "Content-Type": "application/json",
    "Set-Cookie": "afos_session=rotated; Path=/; HttpOnly; SameSite=Lax",
  });
  response.end('{"ok":true}');
});

const upstreamPort = await listen(upstream);
const nextPortServer = createServer();
const nextPort = await listen(nextPortServer);
await new Promise((resolve) => nextPortServer.close(resolve));
const origin = `http://127.0.0.1:${nextPort}`;
let next;

try {
  next = startNext(nextPort, `http://127.0.0.1:${upstreamPort}`);
  await waitFor(`${origin}/api/afos/health`, next);

  let response = await fetch(`${origin}/api/afos/health`, {
    headers: { Cookie: "afos_session=incoming-token" },
  });
  assert.equal(response.status, 200);
  assert.match(response.headers.get("set-cookie") ?? "", /afos_session=rotated/);
  assert.equal(calls.at(-1).cookie, "afos_session=incoming-token");

  response = await fetch(`${origin}/api/afos/health`, { method: "PATCH" });
  assert.equal(response.status, 404);
  response = await fetch(`${origin}/api/afos/not-allowed`);
  assert.equal(response.status, 404);

  response = await fetch(`${origin}/api/afos/v1/organizations?cursor=abc&limit=10`);
  assert.equal(response.status, 200);
  assert.equal(calls.at(-1).url, "/v1/organizations?cursor=abc&limit=10");
  response = await fetch(`${origin}/api/afos/v1/organizations?unexpected=1`);
  assert.equal(response.status, 400);
  response = await fetch(`${origin}/api/afos/v1/organizations/123e4567-e89b-12d3-a456-426614174000?cursor=abc`);
  assert.equal(response.status, 400);

  response = await fetch(`${origin}/api/afos/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: "test@example.com" }),
  });
  assert.equal(response.status, 502);
  const errorBody = await response.text();
  assert.doesNotMatch(errorBody, /upstream-secret|detail/);
  assert.match(errorBody, /UPSTREAM_ERROR/);

  const beforeOversize = calls.length;
  response = await fetch(`${origin}/api/afos/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream" },
    body: new Uint8Array(1_048_577),
  });
  assert.equal(response.status, 413);
  assert.equal(calls.length, beforeOversize);

  await stop(next.child);
  const unavailableServer = createServer();
  const unavailablePort = await listen(unavailableServer);
  await new Promise((resolve) => unavailableServer.close(resolve));
  next = startNext(nextPort, `http://127.0.0.1:${unavailablePort}`);
  await waitFor(`${origin}/api/afos/health`, next);
  response = await fetch(`${origin}/api/afos/health`);
  assert.equal(response.status, 503);
  assert.deepEqual(await response.json(), {
    schema_version: "afos.bff-error/v1",
    code: "SERVICE_UNAVAILABLE",
    message: "AFOS API is unavailable",
  });

  const runtimeSource = await import("node:fs/promises").then(({ readFile }) =>
    readFile(new URL("src/app/api/afos/[...path]/route.ts", webDir), "utf8"),
  );
  assert.doesNotMatch(runtimeSource, /\bmock\b/i);
  console.log("BFF integration checks passed");
} finally {
  if (next) await stop(next.child);
  await new Promise((resolve) => upstream.close(resolve));
}
