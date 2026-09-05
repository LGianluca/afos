import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createServer } from "node:http";
import { once } from "node:events";
import { access, readFile } from "node:fs/promises";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const nextBin = require.resolve("next/dist/bin/next", { paths: ["apps/web"] });
const webDir = new URL("..", import.meta.url);
const calls = [];
const hostileCalls = [];
let authStatus = 200;
let logoutStatus = 204;
const deletionExpires = "Thu, 01 Jan 1970 00:00:00 GMT";
const validSessionCookie =
  "afos_session=session-token_URL-safe.123; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000";
let loginSetCookies = [validSessionCookie];
let logoutSetCookies = [
  `afos_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0; Expires=${deletionExpires}`,
];
let rawLoginCookie;

const ids = {
  organization: "123e4567-e89b-12d3-a456-426614174001",
  workspace: "123e4567-e89b-12d3-a456-426614174002",
  project: "123e4567-e89b-12d3-a456-426614174003",
  dossier: "123e4567-e89b-12d3-a456-426614174004",
  document: "123e4567-e89b-12d3-a456-426614174005",
};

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
      throw new Error(`Next exited before readiness:\n${processInfo.output()}`);
    }
    try {
      const response = await fetch(url);
      if (response.status < 500 || response.status === 503) return;
    } catch {
      // Server is still starting.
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

function hostileHeaders(extra = {}) {
  return {
    "Content-Type": "application/json",
    "Cache-Control": "public, max-age=86400",
    "X-Content-Type-Options": "unsafe-value",
    "Content-Security-Policy": "default-src https://hostile.invalid",
    "Permissions-Policy": "geolocation=*",
    "Referrer-Policy": "unsafe-url",
    "Strict-Transport-Security": "max-age=1",
    ...extra,
  };
}

function list(items) {
  return JSON.stringify({ items, next_cursor: null });
}

function projectRecord() {
  return {
    project_id: ids.project,
    organization_id: ids.organization,
    workspace_id: ids.workspace,
    display_name: "Project",
    status: "ACTIVE",
    created_by_user_id: "00000000-0000-0000-0000-000000000099",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  };
}

function dossierRecord() {
  return {
    dossier_id: ids.dossier,
    organization_id: ids.organization,
    workspace_id: ids.workspace,
    project_id: ids.project,
    display_name: "Dossier",
    status: "ACTIVE",
    created_by_user_id: "00000000-0000-0000-0000-000000000099",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  };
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
    if (rawLoginCookie !== undefined) {
      const prefix = Buffer.from(
        "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nSet-Cookie: ",
        "ascii",
      );
      const suffix = Buffer.from(
        "\r\nConnection: close\r\nContent-Length: 11\r\n\r\n{\"ok\":true}",
        "ascii",
      );
      response.socket.end(Buffer.concat([prefix, rawLoginCookie, suffix]));
      return;
    }
    response.writeHead(200, hostileHeaders({
      "Set-Cookie": loginSetCookies,
    }));
    response.end('{"user":{"user_id":"00000000-0000-0000-0000-000000000099"}}');
    return;
  }
  if (request.url === "/v1/auth/logout") {
    response.writeHead(logoutStatus, hostileHeaders({
      "Set-Cookie": logoutSetCookies,
    }));
    response.end(logoutStatus === 204 ? undefined : '{"detail":"logout-secret"}');
    return;
  }
  if (request.url === "/v1/auth/me") {
    response.writeHead(authStatus, hostileHeaders());
    response.end(authStatus === 200
      ? '{"user_id":"00000000-0000-0000-0000-000000000099","email":"user@example.test","display_name":"User","status":"ACTIVE","created_at":"2026-01-01T00:00:00Z","updated_at":"2026-01-01T00:00:00Z"}'
      : '{"detail":"auth-secret"}');
    return;
  }
  if (request.url === "/v1/organizations") {
    response.writeHead(200, hostileHeaders({ "Set-Cookie": "afos_session=forbidden; Path=/" }));
    response.end(list([{ organization_id: ids.organization, display_name: "Org", status: "ACTIVE" }]));
    return;
  }
  if (request.url === `/v1/organizations/${ids.organization}/workspaces`) {
    response.writeHead(200, hostileHeaders({ "Set-Cookie": "other_cookie=forbidden; Path=/" }));
    response.end(list([{ workspace_id: ids.workspace, organization_id: ids.organization, display_name: "Workspace", status: "ACTIVE" }]));
    return;
  }
  if (request.url === `/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects`) {
    response.writeHead(200, hostileHeaders({ "Set-Cookie": "afos_session=forbidden; Path=/" }));
    response.end(list([]));
    return;
  }
  if (
    request.url === `/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects/${ids.project}` &&
    request.method === "GET"
  ) {
    response.writeHead(200, hostileHeaders({ "Set-Cookie": "afos_session=forbidden; Path=/" }));
    response.end(JSON.stringify(projectRecord()));
    return;
  }
  const dossiersPath = `/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects/${ids.project}/dossiers`;
  if (request.url === dossiersPath && request.method === "GET") {
    response.writeHead(200, hostileHeaders({ "Set-Cookie": "afos_session=forbidden; Path=/" }));
    response.end(list([]));
    return;
  }
  if (request.url === `${dossiersPath}/${ids.dossier}` && request.method === "GET") {
    response.writeHead(200, hostileHeaders({ "Set-Cookie": "afos_session=forbidden; Path=/" }));
    response.end(JSON.stringify(dossierRecord()));
    return;
  }
  if (request.url === `${dossiersPath}/${ids.dossier}/documents` && request.method === "GET") {
    response.writeHead(200, hostileHeaders({ "Set-Cookie": "afos_session=forbidden; Path=/" }));
    response.end(list([]));
    return;
  }
  const governedBase = `${dossiersPath}/${ids.dossier}`;
  if (request.url === `${governedBase}/governed-evaluation/form` && request.method === "GET") {
    response.writeHead(200, hostileHeaders({ "Set-Cookie": "afos_session=forbidden; Path=/" }));
    response.end(JSON.stringify({ measure_id: "measure", measure_version: "1.0.0", rule_pack_id: "pack", rule_pack_version: "1.0.0", fields: [] }));
    return;
  }
  if (request.url === `${governedBase}/governed-evaluations` && request.method === "POST") {
    response.writeHead(200, hostileHeaders({ "Set-Cookie": "afos_session=forbidden; Path=/" }));
    response.end(JSON.stringify({ snapshot_id: ids.dossier, snapshot_sha256: "a".repeat(64), measure_id: "measure", measure_version: "1.0.0", rule_pack_id: "pack", rule_pack_version: "1.0.0", outcome: "ELIGIBLE", reason_codes: [], missing_fact_paths: [] }));
    return;
  }
  if (request.method === "DELETE") {
    response.writeHead(204, hostileHeaders({ "Set-Cookie": "afos_session=forbidden; Path=/" }));
    response.end();
    return;
  }
  response.writeHead(200, hostileHeaders({ "Set-Cookie": "other_cookie=forbidden; Path=/" }));
  response.end('{"ok":true}');
});

const upstreamPort = await listen(upstream);
const hostile = createServer((request, response) => {
  hostileCalls.push({ url: request.url, cookie: request.headers.cookie });
  response.writeHead(500);
  response.end();
});
const hostilePort = await listen(hostile);
const portReservation = createServer();
const nextPort = await listen(portReservation);
await new Promise((resolve) => portReservation.close(resolve));
const origin = `http://127.0.0.1:${nextPort}`;
let next;

function assertGovernedHeaders(response) {
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.equal(response.headers.get("x-content-type-options"), "nosniff");
  for (const name of [
    "content-security-policy",
    "permissions-policy",
    "referrer-policy",
    "strict-transport-security",
  ]) {
    assert.equal(response.headers.get(name), null, `${name} leaked from upstream`);
  }
}

async function login() {
  return fetch(`${origin}/api/afos/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: '{"email":"user@example.test","password":"secret"}',
  });
}

function assertNoCookie(response, label) {
  assert.equal(response.headers.get("set-cookie"), null, `${label}: cookie forwarded`);
  assertGovernedHeaders(response);
}

try {
  next = startNext(nextPort, `http://127.0.0.1:${upstreamPort}`);
  await waitFor(`${origin}/api/afos/health`, next);

  let response = await fetch(`${origin}/api/afos/health`, {
    headers: { Cookie: "afos_session=incoming-token" },
  });
  assert.equal(response.status, 200);
  assert.equal(calls.at(-1).cookie, "afos_session=incoming-token");
  assert.equal(response.headers.get("set-cookie"), null);
  assertGovernedHeaders(response);

  const invalidIncomingCookies = [
    ["space", "afos_session=bad value"],
    ["comma", "afos_session=bad,value"],
    ["semicolon", 'afos_session="bad;value"'],
    ["backslash", "afos_session=bad\\value"],
    ["double quote", 'afos_session=bad"value'],
    ["non-ASCII", "afos_session=badèvalue"],
    ["empty", "afos_session="],
    ["duplicate", "afos_session=first; afos_session=second"],
  ];
  for (const [label, cookie] of invalidIncomingCookies) {
    const before = calls.length;
    response = await fetch(`${origin}/api/afos/health`, { headers: { Cookie: cookie } });
    assert.equal(response.status, 400, label);
    assert.equal(calls.length, before, `${label}: invalid browser cookie reached upstream`);
    assertNoCookie(response, `${label} incoming`);
    const body = await response.text();
    assert.match(body, /INVALID_REQUEST/);
    assert.doesNotMatch(body, /bad|first|second|value/i, label);
  }

  response = await login();
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("set-cookie"), validSessionCookie);
  assertGovernedHeaders(response);

  loginSetCookies = [`${validSessionCookie}; Secure`];
  response = await login();
  assert.equal(response.headers.get("set-cookie"), `${validSessionCookie}; Secure`);
  loginSetCookies = [validSessionCookie];

  const invalidLoginCookies = [
    ["space", validSessionCookie.replace("session-token_URL-safe.123", "bad value")],
    ["comma", validSessionCookie.replace("session-token_URL-safe.123", "bad,value")],
    ["semicolon", validSessionCookie.replace("session-token_URL-safe.123", "bad;value")],
    ["backslash", validSessionCookie.replace("session-token_URL-safe.123", "bad\\value")],
    ["double quote", validSessionCookie.replace("session-token_URL-safe.123", 'bad"value')],
    ["non-ASCII", validSessionCookie.replace("session-token_URL-safe.123", "badèvalue")],
    ["wrong name", validSessionCookie.replace("afos_session", "unexpected_cookie")],
    ["combined", `${validSessionCookie}, attacker=value; Path=/`],
    ["Domain", `${validSessionCookie}; Domain=example.test`],
    ["wrong Path", validSessionCookie.replace("Path=/", "Path=/other")],
    ["wrong SameSite", validSessionCookie.replace("SameSite=Lax", "SameSite=None")],
    ["missing HttpOnly", validSessionCookie.replace("; HttpOnly", "")],
    ["duplicate", `${validSessionCookie}; Path=/`],
    ["unknown", `${validSessionCookie}; Priority=High`],
    ["wrong Max-Age", validSessionCookie.replace("2592000", "3600")],
    ["login Expires", `${validSessionCookie}; Expires=${deletionExpires}`],
    ["empty login", validSessionCookie.replace("session-token_URL-safe.123", "")],
  ];
  for (const [label, cookie] of invalidLoginCookies) {
    loginSetCookies = [cookie];
    response = await login();
    assert.equal(response.status, 200, label);
    assertNoCookie(response, label);
    assert.doesNotMatch(await response.text(), /bad(?:%20|[ ,;\\"è])?value|attacker/i, label);
  }

  loginSetCookies = [validSessionCookie, validSessionCookie.replace("session-token_URL-safe.123", "second")];
  response = await login();
  assertNoCookie(response, "two Set-Cookie fields");
  loginSetCookies = [validSessionCookie];

  for (const [label, bytes] of [
    ["control", Buffer.from("afos_session=bad\x01value; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000", "latin1")],
    ["CRLF", Buffer.from("afos_session=bad\r\nSet-Cookie: attacker=value", "latin1")],
  ]) {
    rawLoginCookie = bytes;
    response = await login();
    assert.ok([200, 503].includes(response.status), `${label}: ${response.status}`);
    assertNoCookie(response, label);
    assert.doesNotMatch(await response.text(), /bad|attacker|value/i, label);
  }
  rawLoginCookie = undefined;

  response = await fetch(`${origin}/api/afos/v1/auth/logout`, { method: "POST" });
  assert.equal(response.status, 204);
  assert.equal(await response.text(), "");
  assert.equal(
    response.headers.get("set-cookie"),
    `afos_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0; Expires=${deletionExpires}`,
  );

  logoutSetCookies = [
    `afos_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0; Expires=${deletionExpires}; Secure`,
  ];
  response = await fetch(`${origin}/api/afos/v1/auth/logout`, { method: "POST" });
  assert.match(response.headers.get("set-cookie") ?? "", /; Secure$/);
  logoutSetCookies = [
    `afos_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0; Expires=${deletionExpires}`,
  ];

  const invalidLogoutCookies = [
    ["non-empty deletion", logoutSetCookies[0].replace("afos_session=;", "afos_session=token;")],
    ["invalid Expires", logoutSetCookies[0].replace(deletionExpires, "yesterday")],
    ["missing Expires", logoutSetCookies[0].replace(`; Expires=${deletionExpires}`, "")],
    ["wrong deletion Max-Age", logoutSetCookies[0].replace("Max-Age=0", "Max-Age=1")],
  ];
  for (const [label, cookie] of invalidLogoutCookies) {
    logoutSetCookies = [cookie];
    response = await fetch(`${origin}/api/afos/v1/auth/logout`, { method: "POST" });
    assertNoCookie(response, label);
  }
  logoutSetCookies = [
    `afos_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0; Expires=${deletionExpires}`,
  ];

  logoutStatus = 401;
  response = await fetch(`${origin}/api/afos/v1/auth/logout`, { method: "POST" });
  assert.equal(response.status, 401);
  assert.match(response.headers.get("set-cookie") ?? "", /Max-Age=0/);
  assert.doesNotMatch(await response.text(), /logout-secret|detail/);
  logoutStatus = 204;

  const nonAuthRoutes = [
    "/health",
    "/v1/organizations",
    `/v1/organizations/${ids.organization}/workspaces`,
    `/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects`,
    `/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects/${ids.project}/dossiers`,
    `/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects/${ids.project}/dossiers/${ids.dossier}/documents`,
  ];
  for (const route of nonAuthRoutes) {
    response = await fetch(`${origin}/api/afos${route}`);
    assert.equal(response.status, 200, route);
    assert.equal(response.headers.get("set-cookie"), null, `${route} forwarded a cookie`);
    assertGovernedHeaders(response);
  }

  const conversationBase = `/v1/organizations/${ids.organization}/workspaces/${ids.workspace}`;
  const conversationItem = `${conversationBase}/conversations/${ids.document}`;
  for (const [method, path, body] of [
    ["POST", `${conversationBase}/conversations`, { idempotency_key: ids.document }],
    ["POST", `${conversationBase}/conversations`, { idempotency_key: ids.document, project_id: ids.project }],
    ["GET", `${conversationBase}/projects/${ids.project}/conversations?limit=1`, undefined],
    ["GET", conversationItem, undefined],
    ["GET", `${conversationItem}/messages?cursor=${ids.document}&limit=2`, undefined],
    ["POST", `${conversationItem}/messages`, { idempotency_key: ids.document, content: "test message" }],
    ["POST", `${conversationItem}/turns`, { idempotency_key: ids.document, content: "test turn" }],
    ["GET", `${conversationItem}/turns?limit=2`, undefined],
    ["POST", `${conversationItem}/turns/${ids.document}/attempts`, { idempotency_key: ids.document }],
  ]) {
    const before = calls.length;
    response = await fetch(`${origin}/api/afos${path}`, {
      method, headers: { "Content-Type": "application/json", Cookie: "afos_session=test-session" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    assert.equal(calls.length, before + 1, `${method} ${path} must reach upstream`);
    assert.equal(calls.at(-1).url, path);
    assert.equal(calls.at(-1).cookie, "afos_session=test-session");
    assert.equal(response.status, 200);
    if (body !== undefined) assert.equal(calls.at(-1).body, JSON.stringify(body));
    assertGovernedHeaders(response);
  }
  for (const extra of [{ role: "assistant" }, { role: "system" }, { role: "tool" },
                       { created_by_user_id: ids.document }, { content: "x".repeat(8001) }]) {
    const before = calls.length;
    response = await fetch(`${origin}/api/afos${conversationItem}/messages`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ idempotency_key: ids.document, content: "test", ...extra }),
    });
    assert.equal(response.status, 400);
    assert.equal(calls.length, before);
  }
  for (const [method, path, status] of [
    ["DELETE", conversationItem, 404], ["PATCH", conversationItem, 404],
    ["GET", `${conversationBase}/conversations`, 404],
    ["GET", `${conversationItem}/turns?limit=101`, 400],
    ["POST", `${conversationItem}/turns/${ids.document}/attempts`, 400],
    ["POST", `${conversationItem}/assistant`, 404],
    ["GET", `${conversationItem}/messages?limit=101`, 400],
    ["GET", `${conversationItem}/messages?cursor=bad`, 400],
    ["GET", `${conversationItem}/messages?role=assistant`, 400],
  ]) {
    const before = calls.length;
    response = await fetch(`${origin}/api/afos${path}`, { method });
    assert.equal(response.status, status);
    assert.equal(calls.length, before);
  }

  const governedBase = `/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects/${ids.project}/dossiers/${ids.dossier}`;
  response = await fetch(`${origin}/api/afos${governedBase}/governed-evaluation/form`);
  assert.equal(response.status, 200);
  assertNoCookie(response, "governed form");
  response = await fetch(`${origin}/api/afos${governedBase}/governed-evaluations`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: '{"facts":[]}',
  });
  assert.equal(response.status, 200);
  assertNoCookie(response, "governed command");
  for (const body of ['{"facts":[],"facts":[]}', '{"facts":[]} trailing']) {
    const before = calls.length;
    response = await fetch(`${origin}/api/afos${governedBase}/governed-evaluations`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body,
    });
    assert.equal(response.status, 400);
    assert.equal(calls.length, before, "ambiguous governed JSON reached upstream");
  }
  response = await fetch(`${origin}/api/afos${governedBase}/governed-evaluations?unexpected=1`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: '{"facts":[]}',
  });
  assert.equal(response.status, 400);

  response = await fetch(
    `${origin}/api/afos/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects/${ids.project}`,
    { method: "DELETE" },
  );
  assert.equal(response.status, 204);
  assert.equal(await response.text(), "");
  assert.equal(response.headers.get("set-cookie"), null);

  response = await fetch(`${origin}/api/afos/health`, { method: "PATCH" });
  assert.equal(response.status, 404);
  response = await fetch(`${origin}/api/afos/not-allowed`);
  assert.equal(response.status, 404);

  for (const version of ["v1", "v2"]) {
    const before = calls.length;
    response = await fetch(`${origin}/api/afos/${version}/pre-eligibility/dossiers`, {
      method: "POST",
      body: "{}",
    });
    assert.equal(response.status, 404);
    assert.equal(calls.length, before);
  }

  const invalidPathIds = [
    ids.organization.toUpperCase(),
    ids.organization.replaceAll("-", ""),
    `{${ids.organization}}`,
    `%20${ids.organization}`,
    `%30${ids.organization.slice(1)}`,
    ids.organization.slice(0, -1),
    `${ids.organization}0`,
    ids.organization.replace(/.$/, "z"),
  ];
  for (const invalidId of invalidPathIds) {
    const before = calls.length;
    response = await fetch(`${origin}/api/afos/v1/organizations/${invalidId}`);
    assert.equal(response.status, 404, invalidId);
    assert.equal(calls.length, before, `${invalidId} reached upstream`);
  }

  const listRoutes = [
    "/v1/organizations",
    `/v1/organizations/${ids.organization}/members`,
    `/v1/organizations/${ids.organization}/workspaces`,
    `/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/members`,
    `/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects`,
    `/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects/${ids.project}/dossiers`,
    `/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects/${ids.project}/dossiers/${ids.dossier}/documents`,
  ];
  const invalidQueries = [
    "limit=1&limit=2", `cursor=${ids.organization}&cursor=${ids.organization}`,
    "unexpected=1", "Limit=1", "limit=", "limit=0", "limit=01", "limit=%2B1",
    "limit=%201", "limit=1.0", "limit=true", "limit=101", "cursor=",
    `cursor=${ids.organization.toUpperCase()}`, "cursor=abc",
  ];
  for (const route of listRoutes) {
    for (const query of invalidQueries) {
      const before = calls.length;
      response = await fetch(`${origin}/api/afos${route}?${query}`);
      assert.equal(response.status, 400, `${route}?${query}`);
      assert.equal(calls.length, before, `${route}?${query} reached upstream`);
    }
  }

  const beforeOversize = calls.length;
  response = await fetch(`${origin}/api/afos/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream" },
    body: new Uint8Array(1_048_577),
  });
  assert.equal(response.status, 413);
  assert.equal(calls.length, beforeOversize);

  const beforeRender = calls.length;
  response = await fetch(`${origin}/projects`, {
    redirect: "manual",
    headers: {
      Cookie: "afos_session=server-render-token",
      Host: `127.0.0.1:${hostilePort}`,
      "X-Forwarded-Host": `127.0.0.1:${hostilePort}`,
      "X-Forwarded-Proto": "http",
    },
  });
  const renderBody = await response.text();
  assert.equal(response.status, 200, `${renderBody}\n${next.output()}`);
  assert.equal(hostileCalls.length, 0);
  const renderCalls = calls.slice(beforeRender);
  const count = (url) => renderCalls.filter((call) => call.url === url).length;
  assert.equal(count("/v1/auth/me"), 1, "auth/me calls per /projects render");
  assert.equal(count("/v1/organizations"), 1, "organization list calls per render");
  assert.equal(count(`/v1/organizations/${ids.organization}/workspaces`), 1, "workspace list calls per render");
  assert.equal(count(`/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects`), 1, "project list calls per /projects render");

  const renderCases = [
    {
      path: `/projects/${ids.project}`,
      specific: [`/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects/${ids.project}`],
    },
    {
      path: `/projects/${ids.project}/dossiers`,
      specific: [`/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects/${ids.project}/dossiers`],
    },
    {
      path: `/projects/${ids.project}/dossiers/${ids.dossier}`,
      specific: [
        `/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects/${ids.project}/dossiers/${ids.dossier}`,
        `/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects/${ids.project}/dossiers/${ids.dossier}/documents`,
      ],
    },
  ];
  for (const renderCase of renderCases) {
    const beforeCase = calls.length;
    response = await fetch(`${origin}${renderCase.path}`, {
      headers: { Cookie: `afos_session=${encodeURIComponent(renderCase.path)}` },
    });
    assert.equal(response.status, 200, `${renderCase.path}: ${await response.text()}`);
    const caseCalls = calls.slice(beforeCase);
    const caseCount = (url) => caseCalls.filter((call) => call.url === url).length;
    assert.equal(caseCount("/v1/auth/me"), 1, `${renderCase.path}: auth/me`);
    assert.equal(caseCount("/v1/organizations"), 1, `${renderCase.path}: organizations`);
    assert.equal(caseCount(`/v1/organizations/${ids.organization}/workspaces`), 1, `${renderCase.path}: workspaces`);
    assert.equal(caseCount(`/v1/organizations/${ids.organization}/workspaces/${ids.workspace}/projects`), 1, `${renderCase.path}: project list`);
    for (const url of renderCase.specific) {
      assert.equal(caseCount(url), 1, `${renderCase.path}: ${url}`);
    }
  }

  authStatus = 401;
  response = await fetch(`${origin}/`, {
    redirect: "manual",
    headers: { Cookie: "afos_session=expired" },
  });
  assert.ok([307, 308].includes(response.status));
  assert.equal(new URL(response.headers.get("location"), origin).pathname, "/landing");
  authStatus = 200;

  const removedRuntimeModules = [
    "src/app/(modules)/chat/[chatId]/page.tsx",
    "src/app/(modules)/folders/page.tsx",
    "src/app/(modules)/folders/[folderId]/page.tsx",
    "src/lib/utils/chat.utils.ts",
    "src/lib/components/chatWorkspace/chatWorkspace.tsx",
    "src/lib/data/apiAfosRepository.ts",
  ];
  for (const relativePath of removedRuntimeModules) {
    await assert.rejects(access(new URL(relativePath, webDir)), { code: "ENOENT" });
  }
  for (const relativePath of [
    "src/lib/components/navbar/navbar.tsx",
    "src/lib/components/sidebar/sidebar.tsx",
    "src/lib/i18n/locales/it.ts",
    "src/lib/api/afosApiClient.ts",
  ]) {
    const source = await readFile(new URL(relativePath, webDir), "utf8");
    assert.doesNotMatch(source, /modalit[aà] demo|dati demo|fallback|\/chat\/|\/folders\//i, relativePath);
    assert.doesNotMatch(source, /preEligibility\s*:|pre-eligibility\/dossiers/i, relativePath);
  }

  await stop(next.child);
  const unavailableServer = createServer();
  const unavailablePort = await listen(unavailableServer);
  await new Promise((resolve) => unavailableServer.close(resolve));
  next = startNext(nextPort, `http://127.0.0.1:${unavailablePort}`);
  await waitFor(`${origin}/api/afos/health`, next);
  response = await fetch(`${origin}/`);
  assert.equal(response.status, 200);
  assert.match(await response.text(), /Servizio temporaneamente non disponibile/);

  const invalidConfigurations = [
    undefined,
    "ftp://invalid.example.test",
    "http://user:password@invalid.example.test",
    "http://invalid.example.test?query=1",
    "http://invalid.example.test#fragment",
  ];
  for (const configuration of invalidConfigurations) {
    await stop(next.child);
    next = startNext(nextPort, configuration);
    await waitFor(`${origin}/api/afos/health`, next);
    response = await fetch(`${origin}/api/afos/health`);
    assert.equal(response.status, 503, String(configuration));
    assert.equal(response.headers.get("set-cookie"), null);
  }

  console.log("BFF integration and request memoization checks passed");
} finally {
  if (next) await stop(next.child);
  await new Promise((resolve) => upstream.close(resolve));
  await new Promise((resolve) => hostile.close(resolve));
}
