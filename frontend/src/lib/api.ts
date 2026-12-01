"use client";
// Browser API client. Same-origin only (Next proxies /api/* to FastAPI).
// Auth lives in HttpOnly cookies the JS can't read; we only echo the CSRF token.

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string,
              public details?: unknown, public requestId?: string) {
    super(message);
  }
}

function readCookie(name: string): string | null {
  const m = document.cookie.split("; ").find((c) => c.startsWith(name + "="));
  return m ? decodeURIComponent(m.slice(name.length + 1)) : null;
}

export function csrfToken(): string | null {
  return readCookie("__Host-rc_csrf") ?? readCookie("rc_csrf");
}

let refreshing: Promise<boolean> | null = null;

// Single-flight refresh: concurrent 401s share one rotation, so a rotated refresh token
// is never presented twice (which the server would treat as theft and revoke the session).
function refreshSession(): Promise<boolean> {
  refreshing ??= fetch("/api/auth/refresh", {
    method: "POST", credentials: "same-origin",
    headers: { "x-csrf-token": csrfToken() ?? "" },
  }).then((r) => r.ok).catch(() => false).finally(() => { setTimeout(() => (refreshing = null), 0); });
  return refreshing;
}

type Opts = { method?: string; body?: unknown; query?: Record<string, string | number | undefined | null>; form?: FormData };

export async function api<T = unknown>(path: string, opts: Opts = {}, retried = false): Promise<T> {
  const method = opts.method ?? (opts.body || opts.form ? "POST" : "GET");
  const qs = opts.query
    ? "?" + new URLSearchParams(Object.entries(opts.query).filter(([, v]) => v !== undefined && v !== null && v !== "")
        .map(([k, v]) => [k, String(v)])).toString()
    : "";
  const headers: Record<string, string> = { Accept: "application/json" };
  if (method !== "GET") headers["x-csrf-token"] = csrfToken() ?? "";
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";

  const res = await fetch(path + qs, {
    method, headers, credentials: "same-origin", cache: "no-store",
    body: opts.form ?? (opts.body !== undefined ? JSON.stringify(opts.body) : undefined),
  });

  if (res.status === 401 && !retried && !path.startsWith("/api/auth/")) {
    if (await refreshSession()) return api<T>(path, opts, true);
    if (typeof window !== "undefined" && !location.pathname.startsWith("/login")) {
      location.assign(`/login?next=${encodeURIComponent(location.pathname + location.search)}`);
    }
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    const e = data?.error ?? {};
    throw new ApiError(res.status, e.code ?? "error", e.message ?? `Request failed (${res.status})`, e.details, e.request_id);
  }
  return data as T;
}
