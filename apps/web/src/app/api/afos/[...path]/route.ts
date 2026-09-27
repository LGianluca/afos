import { NextRequest, NextResponse } from "next/server";
import { attemptTimeoutMs, GENERATION_INTENT_HEADER } from "@/lib/api/attemptTimeout";
import {
  AfosServerConfigurationError,
  getAfosApiBaseUrl,
} from "@/lib/data/serverAfosConfig";

const MAX_REQUEST_BYTES = 1_048_576;
const SESSION_COOKIE_NAME = "afos_session";
const SESSION_MAX_AGE_SECONDS = "2592000";
const UUID_SEGMENT = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}";
const FACT_FIELD_SEGMENT = "(?:company_name|activity|company_size|registered_office|operating_site|investment_location|territory_context|investment_description|expense_description|investment_amount|timing)";
const COOKIE_OCTETS = /^[\x21\x23-\x2B\x2D-\x3A\x3C-\x5B\x5D-\x7E]+$/;
const HTTP_DATE = /^(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun), [0-9]{2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) [0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2} GMT$/;

type RouteRule = {
  method: string;
  pattern: RegExp;
  allowsListQuery?: boolean;
  allowsDossierQuery?: boolean;
};

function route(pattern: string, method: string, allowsListQuery = false, allowsDossierQuery = false): RouteRule {
  return { method, pattern: new RegExp(`^${pattern}$`), allowsListQuery, allowsDossierQuery };
}

const allowedRoutes: readonly RouteRule[] = [
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/evaluations/${UUID_SEGMENT}/dossier/releases`, "POST"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/evaluations/${UUID_SEGMENT}/dossier/releases`, "GET", true),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/evaluations/${UUID_SEGMENT}/dossier/releases/${UUID_SEGMENT}/file`, "GET"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/evaluations/${UUID_SEGMENT}/dossier`, "GET"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/evaluations/${UUID_SEGMENT}/dossier/reviews`, "POST"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/evaluations/${UUID_SEGMENT}/dossier/reviews`, "GET", true),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/evaluation/form`, "GET", false, true),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/evaluations`, "POST"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/evaluations`, "GET", true),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/evaluations/${UUID_SEGMENT}`, "GET"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/facts`, "GET"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/facts/${FACT_FIELD_SEGMENT}/revisions`, "POST"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/facts/${FACT_FIELD_SEGMENT}/history`, "GET", true),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/turns`, "POST"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/turns`, "GET", true),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/turns/${UUID_SEGMENT}/attempts`, "POST"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/turns/${UUID_SEGMENT}/report`, "GET"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations`, "POST"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/conversations`, "GET", true),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}`, "GET"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/messages`, "POST"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/conversations/${UUID_SEGMENT}/messages`, "GET", true),
  route("health", "GET"),
  route("v1/auth/register", "POST"),
  route("v1/auth/login", "POST"),
  route("v1/auth/logout", "POST"),
  route("v1/auth/me", "GET"),
  route("v1/organizations", "GET", true),
  route("v1/organizations", "POST"),
  route(`v1/organizations/${UUID_SEGMENT}`, "GET"),
  route(`v1/organizations/${UUID_SEGMENT}/members`, "GET", true),
  route(`v1/organizations/${UUID_SEGMENT}/members`, "POST"),
  route(`v1/organizations/${UUID_SEGMENT}/members/${UUID_SEGMENT}`, "PATCH"),
  route(`v1/organizations/${UUID_SEGMENT}/members/${UUID_SEGMENT}`, "DELETE"),

  route(`v1/organizations/${UUID_SEGMENT}/workspaces`, "GET", true),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces`, "POST"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}`, "GET"),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/members`,
    "GET",
    true,
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/members/${UUID_SEGMENT}`,
    "PUT",
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/members/${UUID_SEGMENT}`,
    "DELETE",
  ),

  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects`,
    "GET",
    true,
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects`,
    "POST",
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}`,
    "GET",
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}`,
    "PATCH",
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}`,
    "DELETE",
  ),

  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers`,
    "GET",
    true,
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers`,
    "POST",
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers/${UUID_SEGMENT}`,
    "GET",
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers/${UUID_SEGMENT}`,
    "PATCH",
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers/${UUID_SEGMENT}`,
    "DELETE",
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers/${UUID_SEGMENT}/documents`,
    "GET",
    true,
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers/${UUID_SEGMENT}/documents/uploads`,
    "POST",
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers/${UUID_SEGMENT}/documents/uploads/${UUID_SEGMENT}/complete`,
    "POST",
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers/${UUID_SEGMENT}/documents/${UUID_SEGMENT}`,
    "GET",
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers/${UUID_SEGMENT}/documents/${UUID_SEGMENT}/download`,
    "GET",
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers/${UUID_SEGMENT}/documents/${UUID_SEGMENT}`,
    "DELETE",
  ),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers/${UUID_SEGMENT}/governed-evaluation/form`, "GET"),
  route(`v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers/${UUID_SEGMENT}/governed-evaluations`, "POST"),
];

function errorResponse(
  status: number,
  code: string,
  message: string,
  sessionCookie?: string,
) {
  const headers = new Headers({
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
  });
  if (sessionCookie) headers.set("Set-Cookie", sessionCookie);
  return NextResponse.json(
    { schema_version: "afos.bff-error/v1", code, message },
    { status, headers },
  );
}

function upstreamSetCookies(headers: Headers): string[] {
  const extended = headers as Headers & { getSetCookie?: () => string[] };
  const values = extended.getSetCookie?.();
  if (values) return values;
  const single = headers.get("set-cookie");
  return single ? [single] : [];
}

function isCookieValue(value: string, allowEmpty = false) {
  return (allowEmpty && value === "") || COOKIE_OCTETS.test(value);
}

function isCanonicalHttpDate(value: string) {
  if (!HTTP_DATE.test(value)) return false;
  const timestamp = Date.parse(value);
  return !Number.isNaN(timestamp) && new Date(timestamp).toUTCString() === value;
}

function sessionCookiePairCount(cookieHeader: string | null) {
  if (!cookieHeader) return 0;
  return cookieHeader
    .split(";")
    .map((pair) => pair.trim())
    .filter((pair) => pair.startsWith(`${SESSION_COOKIE_NAME}=`)).length;
}

function governedSessionCookie(
  upstream: Response,
  routePath: string,
  method: string,
): string | undefined {
  if (
    method !== "POST" ||
    (routePath !== "v1/auth/login" && routePath !== "v1/auth/logout")
  ) {
    return undefined;
  }

  const values = upstreamSetCookies(upstream.headers);
  if (values.length !== 1) return undefined;
  const cookie = values[0];
  const segments = cookie.split(";").map((segment) => segment.trim());
  const [pair, ...rawAttributes] = segments;
  const separator = pair.indexOf("=");
  if (separator < 1 || pair.slice(0, separator) !== SESSION_COOKIE_NAME) return undefined;

  const value = pair.slice(separator + 1);
  const deletion = routePath === "v1/auth/logout";
  if (!isCookieValue(value, deletion) || (deletion ? value !== "" : value === "")) {
    return undefined;
  }

  const attributes = new Map<string, string | true>();
  for (const rawAttribute of rawAttributes) {
    const attributeSeparator = rawAttribute.indexOf("=");
    const name = (attributeSeparator < 0
      ? rawAttribute
      : rawAttribute.slice(0, attributeSeparator)
    ).toLowerCase();
    const value = attributeSeparator < 0 ? true : rawAttribute.slice(attributeSeparator + 1);
    if (
      attributes.has(name) ||
      !["path", "httponly", "samesite", "secure", "max-age", "expires"].includes(name)
    ) {
      return undefined;
    }
    attributes.set(name, value);
  }

  if (
    attributes.get("path") !== "/" ||
    attributes.get("httponly") !== true ||
    String(attributes.get("samesite")).toLowerCase() !== "lax" ||
    (attributes.has("secure") && attributes.get("secure") !== true)
  ) {
    return undefined;
  }
  const maxAge = attributes.get("max-age");
  const expires = attributes.get("expires");
  if (
    maxAge !== (deletion ? "0" : SESSION_MAX_AGE_SECONDS) ||
    (deletion
      ? typeof expires !== "string" || !isCanonicalHttpDate(expires)
      : attributes.has("expires"))
  ) {
    return undefined;
  }

  const canonical = [
    `${SESSION_COOKIE_NAME}=${value}`,
    "Path=/",
    "HttpOnly",
    "SameSite=Lax",
    `Max-Age=${maxAge}`,
  ];
  if (expires) canonical.push(`Expires=${expires}`);
  if (attributes.has("secure")) canonical.push("Secure");
  return canonical.join("; ");
}

function hasStrictListQuery(searchParams: URLSearchParams) {
  const keys = [...searchParams.keys()];
  if (keys.some((key) => key !== "limit" && key !== "cursor")) return false;
  if (searchParams.getAll("limit").length > 1 || searchParams.getAll("cursor").length > 1) {
    return false;
  }
  const limit = searchParams.get("limit");
  if (limit !== null && !/^(?:[1-9]|[1-9][0-9]|100)$/.test(limit)) return false;
  const cursor = searchParams.get("cursor");
  if (
    cursor !== null &&
    !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(cursor)
  ) {
    return false;
  }
  return true;
}

async function boundedBody(request: NextRequest) {
  const contentLength = request.headers.get("content-length");
  if (contentLength && !/^\d+$/.test(contentLength)) {
    return { error: errorResponse(400, "INVALID_REQUEST", "invalid request") };
  }
  if (contentLength && Number(contentLength) > MAX_REQUEST_BYTES) {
    return {
      error: errorResponse(
        413,
        "REQUEST_TOO_LARGE",
        "request body exceeds the size limit",
      ),
    };
  }
  if (!request.body) return { body: new Uint8Array() };

  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.byteLength;
    if (total > MAX_REQUEST_BYTES) {
      await reader.cancel();
      return {
        error: errorResponse(
          413,
          "REQUEST_TOO_LARGE",
          "request body exceeds the size limit",
        ),
      };
    }
    chunks.push(value);
  }

  const body = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return { body };
}

function hasDuplicateJsonKeys(source: string): boolean {
  // Streaming parser: duplicate names are rejected in every object, without
  // normalising, parsing, or forwarding ambiguous JSON to the API.
  let index = 0;
  const whitespace = () => { while (/\s/.test(source[index] ?? "")) index += 1; };
  const string = (): string | null => {
    if (source[index++] !== '"') return null;
    let value = "";
    while (index < source.length) {
      const character = source[index++];
      if (character === '"') return value;
      if (character === "\\") {
        const escaped = source[index++];
        if (!escaped) return null;
        value += `\\${escaped}`;
      } else value += character;
    }
    return null;
  };
  const value = (): boolean => {
    whitespace();
    if (source[index] === '"') return string() !== null;
    if (source[index] === "{") {
      index += 1; whitespace(); const keys = new Set<string>();
      if (source[index] === "}") { index += 1; return true; }
      while (index < source.length) {
        whitespace(); const key = string(); if (key === null) return false;
        if (keys.has(key)) return false; keys.add(key); whitespace();
        if (source[index++] !== ":" || !value()) return false; whitespace();
        if (source[index] === "}") { index += 1; return true; }
        if (source[index++] !== ",") return false;
      }
      return false;
    }
    if (source[index] === "[") {
      index += 1; whitespace(); if (source[index] === "]") { index += 1; return true; }
      while (index < source.length) { if (!value()) return false; whitespace(); if (source[index] === "]") { index += 1; return true; } if (source[index++] !== ",") return false; }
      return false;
    }
    const token = source.slice(index).match(/^(?:true|false|null|-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?)/)?.[0];
    if (!token) return false; index += token.length; return true;
  };
  const valid = value(); whitespace(); return !valid || index !== source.length;
}

async function proxy(request: NextRequest, path: string[]) {
  const route = path.join("/");
  if (request.nextUrl.pathname.includes("%")) {
    return errorResponse(404, "NOT_FOUND", "not found");
  }
  const matchedRoute = allowedRoutes.find(
    (candidate) => candidate.method === request.method && candidate.pattern.test(route),
  );
  if (!matchedRoute) {
    return errorResponse(404, "NOT_FOUND", "not found");
  }
  const queryKeys = [...request.nextUrl.searchParams.keys()];
  const dossierQuery = request.nextUrl.searchParams.get("dossier_id");
  if (matchedRoute.allowsDossierQuery ? (
      queryKeys.some(key => key !== "dossier_id") || request.nextUrl.searchParams.getAll("dossier_id").length > 1 ||
      (dossierQuery !== null && !new RegExp(`^${UUID_SEGMENT}$`).test(dossierQuery))
    ) : ((!matchedRoute.allowsListQuery && queryKeys.length > 0) ||
      (matchedRoute.allowsListQuery && !hasStrictListQuery(request.nextUrl.searchParams)))) {
    return errorResponse(400, "INVALID_REQUEST", "query parameters are not allowed");
  }

  let baseUrl: URL;
  try {
    baseUrl = getAfosApiBaseUrl();
  } catch (error) {
    if (!(error instanceof AfosServerConfigurationError)) throw error;
    return errorResponse(
      503,
      "SERVICE_UNAVAILABLE",
      "AFOS API is not configured",
    );
  }

  const headers = new Headers({ Accept: "application/json" });
  const sessionCookies = request.cookies.getAll(SESSION_COOKIE_NAME);
  const session = sessionCookies[0]?.value;
  if (
    sessionCookies.length > 1 ||
    sessionCookiePairCount(request.headers.get("cookie")) > 1 ||
    (session !== undefined && !isCookieValue(session))
  ) {
    return errorResponse(400, "INVALID_REQUEST", "invalid session cookie");
  }
  const contentType = request.headers.get("content-type");
  if (session) headers.set("Cookie", `${SESSION_COOKIE_NAME}=${encodeURIComponent(session)}`);
  if (contentType) headers.set("Content-Type", contentType);

  const bodyResult =
    request.method === "GET" ? { body: undefined } : await boundedBody(request);
  if ("error" in bodyResult) return bodyResult.error;
  if (route.endsWith("/governed-evaluations")) {
    const contentType = request.headers.get("content-type");
    if (contentType !== "application/json") return errorResponse(415, "UNSUPPORTED_MEDIA_TYPE", "content type must be application/json");
    let text: string;
    try { text = new TextDecoder("utf-8", { fatal: true }).decode(bodyResult.body); }
    catch { return errorResponse(400, "INVALID_JSON", "request body is not valid JSON"); }
    try { JSON.parse(text); } catch { return errorResponse(400, "INVALID_JSON", "request body is not valid JSON"); }
    if (hasDuplicateJsonKeys(text)) return errorResponse(400, "INVALID_REQUEST", "invalid request");
  }

  if (request.method === "POST" && route.includes("/conversations")) {
    let payload: Record<string, unknown>;
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(bodyResult.body);
      if (hasDuplicateJsonKeys(text)) throw new Error();
      payload = JSON.parse(text);
      if (!payload || Array.isArray(payload) || typeof payload !== "object") throw new Error();
      const isMessage = route.endsWith("/messages") || route.endsWith("/turns");
      const isFact = route.endsWith("/revisions") && route.includes("/facts/");
      const isEvaluation = route.endsWith("/evaluations");
      const isDossierReview = route.endsWith("/dossier/reviews");
      const isDossierRelease = route.endsWith("/dossier/releases");
      const allowed = isDossierRelease ? ["idempotency_key", "review_id", "content_sha256", "notes", "human_confirmed"] : isDossierReview ? ["idempotency_key", "expected_revision", "content_sha256", "decision", "notes", "human_confirmed"] : isEvaluation ? ["idempotency_key", "pack_sha256", "context_sha256", "human_confirmed", "mappings", "dossier_id", "document_mappings"] : isFact ? ["idempotency_key", "expected_revision", "expected_message_sequence", "action", "value", "proposal_report_turn_id", "proposal_fact_index"] : route.endsWith("/turns") ? ["idempotency_key", "content", "intent", "research_report_turn_id", "research_opportunity_index"] : isMessage ? ["idempotency_key", "content"] : route.endsWith("/attempts") ? ["idempotency_key"] : ["idempotency_key", "project_id"];
      if (payload.intent !== undefined && payload.intent !== "conversation" && payload.intent !== "opportunity_research") throw new Error();
      const uuid = new RegExp(`^${UUID_SEGMENT}$`);
      if (Object.keys(payload).some((key) => !allowed.includes(key)) ||
          typeof payload.idempotency_key !== "string" || !uuid.test(payload.idempotency_key)) throw new Error();
      if (isDossierRelease) {
        if (typeof payload.review_id !== "string" || !uuid.test(payload.review_id) ||
            typeof payload.content_sha256 !== "string" || !/^[0-9a-f]{64}$/.test(payload.content_sha256) ||
            payload.human_confirmed !== true || typeof payload.notes !== "string" || !payload.notes.trim() ||
            [...payload.notes].length > 2000 || payload.notes.includes("\u0000") ||
            new TextEncoder().encode(payload.notes).length > 8000) throw new Error();
      }
      if (isDossierReview) {
        if (typeof payload.expected_revision !== "number" || !Number.isSafeInteger(payload.expected_revision) ||
            payload.expected_revision < 0 || payload.expected_revision > 2147483646 ||
            typeof payload.content_sha256 !== "string" || !/^[0-9a-f]{64}$/.test(payload.content_sha256) ||
            typeof payload.decision !== "string" || !["REVIEWED", "CHANGES_REQUESTED"].includes(payload.decision) ||
            payload.human_confirmed !== true ||
            typeof payload.notes !== "string" || !payload.notes.trim() || [...payload.notes].length > 2000 ||
            payload.notes.includes("\u0000") || new TextEncoder().encode(payload.notes).length > 8000) throw new Error();
      }
      if (isEvaluation) {
        if (payload.human_confirmed !== true || typeof payload.pack_sha256 !== "string" ||
            !/^[0-9a-f]{64}$/.test(payload.pack_sha256) || typeof payload.context_sha256 !== "string" ||
            !/^[0-9a-f]{64}$/.test(payload.context_sha256) || !Array.isArray(payload.mappings) ||
            payload.mappings.length > 100) throw new Error();
        const factIds = new Set<string>();
        for (const item of payload.mappings) {
          if (!item || Array.isArray(item) || typeof item !== "object" ||
              Object.keys(item).some(key => !["fact_id", "field_key", "revision_id", "value"].includes(key)) ||
              typeof item.fact_id !== "string" || item.fact_id.length > 200 ||
              !/^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$/.test(item.fact_id) || factIds.has(item.fact_id) ||
              typeof item.field_key !== "string" || !new RegExp(`^${FACT_FIELD_SEGMENT}$`).test(item.field_key) ||
              typeof item.revision_id !== "string" || !uuid.test(item.revision_id) ||
              typeof item.value !== "string" || !item.value.trim() || [...item.value].length > 1600 ||
              item.value.includes("\u0000") || new TextEncoder().encode(item.value).length > 6400) throw new Error();
          factIds.add(item.fact_id);
        }
        const documentMappings = payload.document_mappings === undefined ? [] : payload.document_mappings;
        if (!Array.isArray(documentMappings) || payload.mappings.length + documentMappings.length > 100 ||
            (payload.dossier_id != null && (typeof payload.dossier_id !== "string" || !uuid.test(payload.dossier_id))) ||
            (documentMappings.length > 0 && payload.dossier_id == null)) throw new Error();
        for (const item of documentMappings) {
          if (!item || Array.isArray(item) || typeof item !== "object" ||
              Object.keys(item).some(key => !["fact_id", "document_id", "page", "value", "quote", "human_verified"].includes(key)) ||
              typeof item.fact_id !== "string" || item.fact_id.length > 200 ||
              !/^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$/.test(item.fact_id) || factIds.has(item.fact_id) ||
              typeof item.document_id !== "string" || !uuid.test(item.document_id) || item.human_verified !== true ||
              typeof item.page !== "number" || !Number.isInteger(item.page) || item.page < 1 || item.page > 100000 ||
              [item.value, item.quote].some(value => typeof value !== "string" || !value.trim() ||
                [...value].length > 1600 || value.includes("\u0000") || new TextEncoder().encode(value).length > 6400)) throw new Error();
          factIds.add(item.fact_id);
        }
      }
      if (isFact) {
        if (typeof payload.expected_revision !== "number" || !Number.isSafeInteger(payload.expected_revision) ||
            payload.expected_revision < 0 || payload.expected_revision > 2147483646 ||
            typeof payload.expected_message_sequence !== "number" || !Number.isSafeInteger(payload.expected_message_sequence) ||
            payload.expected_message_sequence < 0 || typeof payload.action !== "string" ||
            !["CONFIRM", "REVOKE"].includes(payload.action)) throw new Error();
        const source = payload.proposal_report_turn_id;
        const index = payload.proposal_fact_index;
        if ((source == null) !== (index == null) || (source != null &&
            (typeof source !== "string" || !uuid.test(source) || typeof index !== "number" ||
             !Number.isInteger(index) || index < 0 || index > 11))) throw new Error();
        if (payload.action === "REVOKE") {
          if (payload.value != null || source != null) throw new Error();
        } else if (typeof payload.value !== "string" || !payload.value.trim() ||
                   [...payload.value].length > 1600 || payload.value.includes("\u0000") ||
                   new TextEncoder().encode(payload.value).length > 6400) throw new Error();
      }
      const reportTurn = payload.research_report_turn_id;
      const opportunity = payload.research_opportunity_index;
      if (reportTurn !== undefined && reportTurn !== null &&
          (typeof reportTurn !== "string" || !uuid.test(reportTurn) ||
           (payload.intent !== undefined && payload.intent !== "conversation"))) throw new Error();
      if (opportunity !== undefined && opportunity !== null &&
          (reportTurn === undefined || reportTurn === null || typeof opportunity !== "number" ||
           !Number.isInteger(opportunity) || opportunity < 0 || opportunity > 2)) throw new Error();
      if (isMessage) {
        const content = payload.content;
        if (typeof content !== "string" || !content.trim() || [...content].length > 8000 ||
            content.includes("\u0000") || new TextEncoder().encode(content).length > 32000) throw new Error();
      } else if (payload.project_id !== undefined && payload.project_id !== null &&
                 (typeof payload.project_id !== "string" || !uuid.test(payload.project_id))) throw new Error();
    } catch { return errorResponse(400, "INVALID_REQUEST", "invalid request"); }
  }

  let upstream: Response;
  try {
    // Transport hint only: API executes the persisted turn intent and its own limits.
    // This header is never forwarded as an API capability/configuration override.
    const research = request.headers.get(GENERATION_INTENT_HEADER) === "opportunity_research";
    const upstreamUrl = new URL(route, baseUrl);
    upstreamUrl.search = request.nextUrl.search;
    upstream = await fetch(upstreamUrl, {
      method: request.method,
      headers,
      body: bodyResult.body,
      cache: "no-store",
      signal: route.endsWith("/attempts")
        ? AbortSignal.timeout(attemptTimeoutMs(research
          ? process.env.AFOS_BFF_RESEARCH_ATTEMPT_TIMEOUT_SECONDS
          : process.env.AFOS_BFF_ATTEMPT_TIMEOUT_SECONDS, research))
        : undefined,
    });
  } catch {
    return errorResponse(
      503,
      "SERVICE_UNAVAILABLE",
      "AFOS API is unavailable",
    );
  }

  // The upstream response body is an implementation detail. In particular, it
  // can contain validation internals, stack traces, or service-specific error
  // formats that must not become part of the browser-facing BFF contract.
  const sessionCookie = governedSessionCookie(upstream, route, request.method);
  if (!upstream.ok) {
    return errorResponse(
      upstream.status,
      "UPSTREAM_ERROR",
      "AFOS API request failed",
      sessionCookie,
    );
  }

  const responseHeaders = new Headers({
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
  });
  const responseContentType = upstream.headers.get("content-type");
  if (responseContentType) responseHeaders.set("Content-Type", responseContentType);
  if (sessionCookie) responseHeaders.set("Set-Cookie", sessionCookie);
  return new NextResponse(upstream.body, {
    status: upstream.status,
    headers: responseHeaders,
  });
}

type RouteContext = { params: Promise<{ path: string[] }> };

export async function GET(request: NextRequest, context: RouteContext) {
  return proxy(request, (await context.params).path);
}

export async function POST(request: NextRequest, context: RouteContext) {
  return proxy(request, (await context.params).path);
}

export async function PUT(request: NextRequest, context: RouteContext) {
  return proxy(request, (await context.params).path);
}

export async function PATCH(request: NextRequest, context: RouteContext) {
  return proxy(request, (await context.params).path);
}

export async function DELETE(request: NextRequest, context: RouteContext) {
  return proxy(request, (await context.params).path);
}
