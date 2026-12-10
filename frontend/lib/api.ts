/**
 * The only module that talks to the API. Same origin: requests go to /api/* on this server,
 * which forwards them to the Python API.
 *
 * Sensitive data rule: responses are returned to the caller and kept in React state only.
 * Nothing here logs, caches or persists request or response bodies.
 */
import type { components } from "./api-types";

export type Schemas = components["schemas"];
export type SessionInfo = Schemas["SessionInfo"];
export type AppConfig = Schemas["AppConfig"];
export type AnonymizeResponse = Schemas["AnonymizeResponse"];
export type DeanonymizeResponse = Schemas["DeanonymizeResponse"];
export type JobList = Schemas["JobList"];
export type JobSummary = Schemas["JobSummary"];
export type ErrorDetail = Schemas["ErrorDetail"];

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly line?: number | null;
  readonly col?: number | null;

  constructor(status: number, detail: ErrorDetail) {
    super(detail.message);
    this.name = "ApiError";
    this.status = status;
    this.code = detail.code;
    this.line = detail.line;
    this.col = detail.col;
  }
}

let csrfToken: string | null = null;

async function parse<T>(res: Response): Promise<T> {
  if (res.ok) {
    return (await res.json()) as T;
  }
  let detail: ErrorDetail = { code: "http_error", message: `Request failed (HTTP ${res.status}).` };
  try {
    const body = (await res.json()) as { error?: ErrorDetail };
    if (body.error && typeof body.error.message === "string") detail = body.error;
  } catch {
    // non-JSON error body (e.g. a proxy in between): keep the generic message
  }
  if (res.status === 401 && typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
    const next = encodeURIComponent(window.location.pathname);
    window.location.assign(`/login?next=${next}`);
  }
  throw new ApiError(res.status, detail);
}

export async function getSession(): Promise<SessionInfo> {
  const res = await fetch("/api/session", { cache: "no-store", credentials: "same-origin" });
  const session = await parse<SessionInfo>(res);
  csrfToken = session.csrf_token;
  return session;
}

async function token(): Promise<string> {
  if (csrfToken === null) await getSession();
  return csrfToken as string;
}

export async function apiGet<T>(path: string): Promise<T> {
  const res = await fetch(path, { cache: "no-store", credentials: "same-origin" });
  return parse<T>(res);
}

/** POST with the session's CSRF token. Retries once if the token was stale. */
export async function apiPost<T>(path: string, body: FormData | object | null): Promise<T> {
  const send = async (): Promise<Response> => {
    const headers: Record<string, string> = { "X-CSRF-Token": await token() };
    let payload: BodyInit | undefined;
    if (body instanceof FormData) {
      payload = body;
    } else if (body !== null) {
      headers["Content-Type"] = "application/json";
      payload = JSON.stringify(body);
    }
    return fetch(path, { method: "POST", headers, body: payload, cache: "no-store", credentials: "same-origin" });
  };
  let res = await send();
  if (res.status === 403) {
    const peek = (await res.clone().json().catch(() => null)) as { error?: ErrorDetail } | null;
    if (peek?.error?.code === "csrf_failed") {
      csrfToken = null;
      res = await send();
    }
  }
  if (res.status === 204) return undefined as T;
  return parse<T>(res);
}

export const api = {
  session: getSession,
  config: () => apiGet<AppConfig>("/api/config"),
  jobs: (kind?: "anonymize" | "restore", page = 1) =>
    apiGet<JobList>(`/api/jobs?page=${page}${kind ? `&kind=${kind}` : ""}`),
  anonymize: (form: FormData) => apiPost<AnonymizeResponse>("/api/anonymize", form),
  deanonymize: (form: FormData) => apiPost<DeanonymizeResponse>("/api/deanonymize", form),
};

export const downloads = {
  anonymized: (jobId: string) => `/api/jobs/${encodeURIComponent(jobId)}/anonymized.sql`,
  mapping: (jobId: string) => `/api/jobs/${encodeURIComponent(jobId)}/mapping.json`,
  restored: (jobId: string) => `/api/jobs/${encodeURIComponent(jobId)}/restored.sql`,
};

/** "line 3, column 7" when the error points into the SQL. */
export function errorPosition(err: unknown): string | null {
  if (err instanceof ApiError && err.line != null) {
    return err.col != null ? `line ${err.line}, column ${err.col}` : `line ${err.line}`;
  }
  return null;
}
