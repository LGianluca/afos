import { NextRequest, NextResponse } from "next/server";

const MAX_REQUEST_BYTES = 1_048_576;
const SESSION_COOKIE_NAME = "afos_session";
const UUID_SEGMENT = "[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}";

type RouteRule = {
  method: string;
  pattern: RegExp;
  allowsListQuery?: boolean;
};

function route(pattern: string, method: string, allowsListQuery = false): RouteRule {
  return { method, pattern: new RegExp(`^${pattern}$`), allowsListQuery };
}

const allowedRoutes: readonly RouteRule[] = [
  route("health", "GET"),
  route("v1/auth/register", "POST"),
  route("v1/auth/login", "POST"),
  route("v1/auth/logout", "POST"),
  route("v1/auth/me", "GET"),
  route("v1/pre-eligibility/dossiers", "POST"),
  route("v2/pre-eligibility/dossiers", "POST"),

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
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers/${UUID_SEGMENT}/documents`,
    "POST",
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers/${UUID_SEGMENT}/documents/${UUID_SEGMENT}`,
    "GET",
  ),
  route(
    `v1/organizations/${UUID_SEGMENT}/workspaces/${UUID_SEGMENT}/projects/${UUID_SEGMENT}/dossiers/${UUID_SEGMENT}/documents/${UUID_SEGMENT}`,
    "DELETE",
  ),
];

function errorResponse(status: number, code: string, message: string) {
  return NextResponse.json(
    { schema_version: "afos.bff-error/v1", code, message },
    {
      status,
      headers: {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
      },
    },
  );
}

function upstreamBaseUrl() {
  const configured = process.env.AFOS_API_BASE_URL?.trim();
  if (!configured) return null;
  try {
    const url = new URL(configured.endsWith("/") ? configured : `${configured}/`);
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.username ||
      url.password ||
      url.search ||
      url.hash
    ) {
      return null;
    }
    return url;
  } catch {
    return null;
  }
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

async function proxy(request: NextRequest, path: string[]) {
  const route = path.join("/");
  const matchedRoute = allowedRoutes.find(
    (candidate) => candidate.method === request.method && candidate.pattern.test(route),
  );
  if (!matchedRoute) {
    return errorResponse(404, "NOT_FOUND", "not found");
  }
  const queryKeys = [...request.nextUrl.searchParams.keys()];
  if (
    (!matchedRoute.allowsListQuery && queryKeys.length > 0) ||
    queryKeys.some((key) => key !== "cursor" && key !== "limit")
  ) {
    return errorResponse(400, "INVALID_REQUEST", "query parameters are not allowed");
  }

  const baseUrl = upstreamBaseUrl();
  if (!baseUrl) {
    return errorResponse(
      503,
      "SERVICE_UNAVAILABLE",
      "AFOS API is not configured",
    );
  }

  const headers = new Headers({ Accept: "application/json" });
  const session = request.cookies.get(SESSION_COOKIE_NAME)?.value;
  const contentType = request.headers.get("content-type");
  if (session) headers.set("Cookie", `${SESSION_COOKIE_NAME}=${encodeURIComponent(session)}`);
  if (contentType) headers.set("Content-Type", contentType);

  const bodyResult =
    request.method === "GET" ? { body: undefined } : await boundedBody(request);
  if ("error" in bodyResult) return bodyResult.error;

  let upstream: Response;
  try {
    const upstreamUrl = new URL(route, baseUrl);
    upstreamUrl.search = request.nextUrl.search;
    upstream = await fetch(upstreamUrl, {
      method: request.method,
      headers,
      body: bodyResult.body,
      cache: "no-store",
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
  if (!upstream.ok) {
    return errorResponse(
      upstream.status,
      "UPSTREAM_ERROR",
      "AFOS API request failed",
    );
  }

  const responseHeaders = new Headers({
    "Cache-Control": upstream.headers.get("cache-control") ?? "no-store",
    "X-Content-Type-Options":
      upstream.headers.get("x-content-type-options") ?? "nosniff",
  });
  for (const name of [
    "content-type",
    "set-cookie",
    "content-security-policy",
    "permissions-policy",
    "referrer-policy",
    "strict-transport-security",
  ]) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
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
