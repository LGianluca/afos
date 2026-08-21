import { NextRequest, NextResponse } from "next/server";

const allowedRoutes = new Set([
  "GET health",
  "POST v1/auth/register",
  "POST v1/auth/login",
  "POST v1/auth/logout",
  "GET v1/auth/me",
  "POST v1/auth/password-reset/request",
  "POST v1/auth/password-reset/confirm",
  "POST v1/pre-eligibility/dossiers",
  "POST v2/pre-eligibility/dossiers",
]);

async function proxy(request: NextRequest, path: string[]) {
  const route = path.join("/");
  if (!allowedRoutes.has(`${request.method} ${route}`)) {
    return NextResponse.json({ detail: "Not found" }, { status: 404 });
  }
  const baseUrl = process.env.AFOS_API_BASE_URL?.trim().replace(/\/$/, "");
  if (!baseUrl) {
    return NextResponse.json({ detail: "AFOS API is not configured" }, { status: 503 });
  }

  const headers = new Headers({ Accept: "application/json" });
  const cookie = request.headers.get("cookie");
  const contentType = request.headers.get("content-type");
  if (cookie) headers.set("Cookie", cookie);
  if (contentType) headers.set("Content-Type", contentType);

  const upstream = await fetch(`${baseUrl}/${route}`, {
    method: request.method,
    headers,
    body: request.method === "GET" ? undefined : await request.arrayBuffer(),
    cache: "no-store",
  });
  const responseHeaders = new Headers();
  for (const name of ["content-type", "cache-control", "x-content-type-options", "set-cookie"]) {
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
