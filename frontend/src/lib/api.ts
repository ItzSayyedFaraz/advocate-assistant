/** Fetch wrapper for the Django API (same-origin via the Vite proxy / reverse proxy). */

export const API_BASE = "/api/v1";

export interface ApiErrorBody {
  detail: string;
  code: string;
  errors: Record<string, string[] | Record<string, unknown>>;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fieldErrors: Record<string, string[]>;

  constructor(status: number, body: Partial<ApiErrorBody> | null) {
    super(body?.detail || `Request failed with status ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.code = body?.code ?? (status === 0 ? "network_error" : "error");
    const fieldErrors: Record<string, string[]> = {};
    for (const [field, value] of Object.entries(body?.errors ?? {})) {
      if (Array.isArray(value)) fieldErrors[field] = value.map(String);
    }
    this.fieldErrors = fieldErrors;
  }
}

function readCookie(name: string): string | undefined {
  const row = document.cookie.split("; ").find((r) => r.startsWith(`${name}=`));
  return row ? decodeURIComponent(row.split("=")[1] ?? "") : undefined;
}

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);
let csrfPromise: Promise<void> | null = null;

/** Make sure the CSRF cookie exists before the first state-changing request. */
export function ensureCsrf(): Promise<void> {
  if (readCookie("csrftoken")) return Promise.resolve();
  csrfPromise ??= fetch(`${API_BASE}/auth/csrf/`, { credentials: "same-origin" })
    .then(() => undefined)
    .finally(() => {
      csrfPromise = null;
    });
  return csrfPromise;
}

type ApiInit = Omit<RequestInit, "body"> & { acceptStatuses?: number[]; json?: unknown; body?: BodyInit };

export async function apiFetch<T>(path: string, init: ApiInit = {}): Promise<T> {
  const { acceptStatuses = [], json, ...requestInit } = init;
  const method = (requestInit.method ?? (json !== undefined ? "POST" : "GET")).toUpperCase();
  const headers = new Headers(requestInit.headers);
  headers.set("Accept", "application/json");
  let body = requestInit.body;
  if (json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(json);
  }
  if (!SAFE_METHODS.has(method)) {
    await ensureCsrf();
    const csrf = readCookie("csrftoken");
    if (csrf) headers.set("X-CSRFToken", csrf);
  }
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...requestInit,
      ...(body !== undefined ? { body } : {}),
      method,
      headers,
      credentials: "same-origin",
    });
  } catch {
    throw new ApiError(0, null);
  }
  if (response.status === 204) return undefined as T;
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok && !acceptStatuses.includes(response.status)) {
    throw new ApiError(response.status, data as Partial<ApiErrorBody> | null);
  }
  return data as T;
}

export const api = {
  get: <T>(path: string) => apiFetch<T>(path),
  post: <T>(path: string, json?: unknown) => apiFetch<T>(path, { method: "POST", json: json ?? {} }),
  patch: <T>(path: string, json: unknown) => apiFetch<T>(path, { method: "PATCH", json }),
  put: <T>(path: string, json: unknown) => apiFetch<T>(path, { method: "PUT", json }),
  upload: <T>(path: string, form: FormData) => apiFetch<T>(path, { method: "POST", body: form }),
  delete: <T>(path: string) => apiFetch<T>(path, { method: "DELETE" }),
};
