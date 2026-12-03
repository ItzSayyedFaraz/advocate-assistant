import { vi } from "vitest";

type Handler = (init: RequestInit | undefined) => { status?: number; body?: unknown };

/** Stub global fetch with handlers keyed by "METHOD /path" (path without /api/v1). */
export function fakeApi(routes: Record<string, Handler | { status?: number; body?: unknown }>) {
  const calls: { method: string; path: string; query: string; body: unknown }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    const [rawPath = "", query = ""] = url.replace("/api/v1", "").split("?");
    const path = rawPath;
    const method = (init?.method ?? "GET").toUpperCase();
    calls.push({ method, path, query, body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
    const route = routes[`${method} ${path}`];
    if (!route) return new Response(JSON.stringify({ detail: "not mocked", code: "not_found", errors: {} }), { status: 404 });
    const { status = 200, body } = typeof route === "function" ? route(init) : route;
    if (status === 204) return new Response(null, { status });
    return new Response(JSON.stringify(body ?? {}), { status, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetchMock);
  document.cookie = "csrftoken=test-csrf";
  return { fetchMock, calls };
}

export const loggedOut = { status: 403, body: { detail: "Not logged in", code: "not_authenticated", errors: {} } };

export function meFixture(overrides: Record<string, unknown> = {}) {
  return {
    public_id: "u1", email: "senior@example.test", full_name: "Senior Advocate", account_type: "advocate",
    preferred_language: "en", email_verified: true, totp_enabled: false, has_advocate_profile: true,
    can_have_advocate_profile: true,
    membership: {
      public_id: "m1", role: "owner", status: "active", permissions: {},
      chamber: { public_id: "c1", name: "Patil Chambers" },
    },
    ...overrides,
  };
}
