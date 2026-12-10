"use client";

import { useEffect, useState, type FormEvent } from "react";
import { apiGet, type Schemas } from "@/lib/api";
import { ErrorBanner } from "./ErrorBanner";

type AuditPage = Schemas["AuditPage"];
type Filters = { user: string; action: string; from: string; to: string };

const EMPTY: Filters = { user: "", action: "", from: "", to: "" };

function nextDay(date: string): string {
  const d = new Date(`${date}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

function query(f: Filters, page: number): string {
  const q = new URLSearchParams({ page: String(page) });
  if (f.user.trim()) q.set("user", f.user.trim());
  if (f.action) q.set("action", f.action);
  if (f.from) q.set("from", f.from);
  if (f.to) q.set("to", nextDay(f.to)); // the API's "to" is exclusive; the date picker is inclusive
  return q.toString();
}

function Details({ details }: { details: Record<string, unknown> }) {
  const entries = Object.entries(details);
  if (entries.length === 0) return <span className="muted">—</span>;
  return (
    <span className="small">
      {entries.map(([k, v]) => (
        <span key={k} className="kv">
          {k}={typeof v === "object" && v !== null ? JSON.stringify(v) : String(v)}
        </span>
      ))}
    </span>
  );
}

export function AuditView() {
  const [draft, setDraft] = useState<Filters>(EMPTY);
  const [filters, setFilters] = useState<Filters>(EMPTY);
  const [page, setPage] = useState(1);
  const [data, setData] = useState<AuditPage | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    setError(null);
    apiGet<AuditPage>(`/api/admin/audit?${query(filters, page)}`).then(setData, setError);
  }, [filters, page]);

  function apply(ev: FormEvent) {
    ev.preventDefault();
    setPage(1);
    setFilters(draft);
  }

  return (
    <>
      <h1>Audit log</h1>
      <p className="muted">
        Who did what and when. Metadata only: no SQL, names, values or mappings are recorded or shown here.
      </p>
      <form className="card filters" onSubmit={apply}>
        <label>
          User <input type="text" value={draft.user} onChange={(e) => setDraft({ ...draft, user: e.target.value })} />
        </label>
        <label>
          Action{" "}
          <select value={draft.action} onChange={(e) => setDraft({ ...draft, action: e.target.value })}>
            <option value="">any</option>
            {(data?.actions ?? []).map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>
        </label>
        <label>
          From <input type="date" value={draft.from} onChange={(e) => setDraft({ ...draft, from: e.target.value })} />
        </label>
        <label>
          To <input type="date" value={draft.to} onChange={(e) => setDraft({ ...draft, to: e.target.value })} />
        </label>
        <button type="submit" className="primary">
          Filter
        </button>
        <button
          type="button"
          onClick={() => {
            setDraft(EMPTY);
            setFilters(EMPTY);
            setPage(1);
          }}
        >
          Reset
        </button>
      </form>
      <ErrorBanner error={error} />
      {data && data.items.length === 0 && <p className="muted">No events match.</p>}
      {data && data.items.length > 0 && (
        <>
          <table className="history">
            <thead>
              <tr>
                <th>When (local time)</th>
                <th>User</th>
                <th>Action</th>
                <th>Outcome</th>
                <th>Job</th>
                <th>IP</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((e) => (
                <tr key={e.id} className={e.outcome === "ok" ? undefined : `outcome-${e.outcome}`}>
                  <td>{new Date(e.ts).toLocaleString()}</td>
                  <td>{e.username ?? <span className="muted">—</span>}</td>
                  <td>
                    <code>{e.action}</code>
                  </td>
                  <td>{e.outcome}</td>
                  <td>{e.job_id ? <code title={e.job_id}>{e.job_id.slice(0, 8)}</code> : <span className="muted">—</span>}</td>
                  <td>{e.ip ?? "—"}</td>
                  <td>
                    <Details details={e.details} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="pager">
            <button type="button" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
              Previous
            </button>
            <span>
              Page {data.page} of {data.pages}
            </span>
            <button type="button" disabled={page >= data.pages} onClick={() => setPage((p) => p + 1)}>
              Next
            </button>
          </div>
        </>
      )}
    </>
  );
}
