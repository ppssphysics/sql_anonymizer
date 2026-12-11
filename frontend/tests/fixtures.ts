import type { AnonymizeResponse, DeanonymizeResponse } from "@/lib/api";

export function anonymizeResponse(overrides: Partial<AnonymizeResponse> = {}): AnonymizeResponse {
  return {
    job_id: "11111111-2222-3333-4444-555555555555",
    encoding: "pasted text",
    source_text: "SELECT c.CustomerName FROM dbo.Customers c",
    leak_report: { ok: true, findings: [] },
    anonymized_sql: "SELECT a_0001.col_0001 FROM dbo.obj_0001 a_0001",
    prompt_text: "You are optimizing...\n\n```sql\nSELECT a_0001.col_0001 FROM dbo.obj_0001 a_0001\n```\n",
    warnings: [],
    stats: {
      placeholders_by_prefix: { a: 1, col: 1, obj: 1 },
      original_chars: 42,
      stripped_chars: 42,
      anonymized_chars: 48,
      lossy_case_variants: 0,
    },
    kept_words: [{ word: "SELECT", reason: "keyword", count: 1 }],
    mapping_entries: [
      { placeholder: "a_0001", original: "c", original_token: "c", kinds: ["alias"], occurrences: 2 },
      { placeholder: "col_0001", original: "CustomerName", original_token: "CustomerName", kinds: ["column"], occurrences: 1 },
      { placeholder: "obj_0001", original: "Customers", original_token: "Customers", kinds: ["object"], occurrences: 1 },
    ],
    mapping_filename: "mapping_11111111_20261210-1200.json",
    ...overrides,
  };
}

export function job(id: string, label: string, overrides: Record<string, unknown> = {}) {
  return {
    job_id: id, kind: "anonymize", work_item_id: "w-1", created_at: new Date(Date.now() - 3600_000).toISOString(),
    expires_at: new Date(Date.now() + 29 * 86400_000).toISOString(),
    label, leak_ok: true, original_chars: 20, output_chars: 25, placeholder_counts: { col: 1, obj: 1 },
    report_counts: null, parent_job_id: null, has_mapping: true, has_anonymized_sql: true, has_restored_sql: false,
    ...overrides,
  };
}

export const CONFIG = {
  allowlist: ["dbo", "sys"],
  anonymize_numbers: false,
  anonymize_aliases: true,
  max_upload_bytes: 10485760,
  ai_instructions: "You are optimizing...",
  store_mappings: true,
  retention_days: 30,
  semantic_naming: { available: false, reason: "not_implemented" },
};
export const SESSION = { authenticated: true, user: { username: "alice", role: "user", must_change_password: false }, csrf_token: "tok-123" };

export function deanonymizeResponse(overrides: Partial<DeanonymizeResponse> = {}): DeanonymizeResponse {
  return {
    job_id: "99999999-2222-3333-4444-555555555555",
    encoding: "pasted text",
    source_text: "SELECT col_0001 FROM obj_0001",
    restored_sql: "SELECT CustomerName FROM Customers",
    report: {
      near_misses: [],
      warnings: [],
      unknown_identifiers: [],
      unused_placeholders: [],
      ai_comments: [],
      restored_count: 2,
    },
    ...overrides,
  };
}

/** Minimal fetch mock keyed by "METHOD path" (query string ignored). */
export function mockFetch(routes: Record<string, (init?: RequestInit) => { status?: number; body: unknown }>) {
  const calls: { key: string; init?: RequestInit }[] = [];
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    const key = `${init?.method ?? "GET"} ${url.split("?")[0]}`;
    calls.push({ key, init });
    const handler = routes[key];
    if (!handler) return new Response(JSON.stringify({ error: { code: "not_found", message: "Not found." } }), { status: 404 });
    const { status = 200, body } = handler(init);
    if (status === 204) return new Response(null, { status }); // "No Content" must have no body
    return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fn);
  return calls;
}

/** A work item ("job" in the UI). */
export function workItem(id: string, title: string | null, overrides: Record<string, unknown> = {}) {
  return {
    id, title, purpose: "optimization", reference: null, target: null,
    created_at: new Date(Date.now() - 7200_000).toISOString(), updated_at: new Date(Date.now() - 3600_000).toISOString(),
    expires_at: new Date(Date.now() + 29 * 86400_000).toISOString(), status: "draft",
    anonymize_runs: 0, restore_runs: 0, placeholders: null, has_mapping: false,
    latest_anonymize: null, latest_restore: null, ...overrides,
  };
}

export function workItemDetail(id: string, title: string | null, overrides: Record<string, unknown> = {}) {
  return { ...workItem(id, title), notes: null, runs: [], ...overrides };
}
