"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, downloads, type JobList, type JobSummary } from "@/lib/api";
import { ErrorBanner } from "./ErrorBanner";

function when(iso: string): string {
  return new Date(iso).toLocaleString([], { dateStyle: "short", timeStyle: "short" });
}

function total(counts: Record<string, number> | null | undefined): number {
  return Object.values(counts ?? {}).reduce((a, b) => a + b, 0);
}

function Outcome({ job }: { job: JobSummary }) {
  if (job.kind === "anonymize") {
    return job.leak_ok ? <span>leak check passed</span> : <strong>leak check failed</strong>;
  }
  const r = job.report_counts ?? {};
  return (
    <span>
      {r.restored ?? 0} restored
      {(r.near_misses ?? 0) > 0 && (
        <>
          , <strong>{r.near_misses} near miss(es)</strong>
        </>
      )}
    </span>
  );
}

export function HistoryView() {
  const [page, setPage] = useState(1);
  const [data, setData] = useState<JobList | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    api.jobs(undefined, page).then(setData, setError);
  }, [page]);

  return (
    <>
      <h1>History</h1>
      <p className="muted">
        Your own jobs only. Stored mappings and SQL are deleted when a job expires; the entry itself stays.
      </p>
      <ErrorBanner error={error} />
      {data && data.items.length === 0 && <p className="muted">No jobs yet.</p>}
      {data && data.items.length > 0 && (
        <>
          <table className="history">
            <thead>
              <tr>
                <th>When</th>
                <th>Kind</th>
                <th>Script</th>
                <th>Size</th>
                <th>Placeholders</th>
                <th>Outcome</th>
                <th>Expires</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((j) => (
                <tr key={j.job_id}>
                  <td>{when(j.created_at)}</td>
                  <td>{j.kind === "anonymize" ? "Anonymize" : "Restore"}</td>
                  <td>
                    <code>{j.label}</code>
                  </td>
                  <td>
                    {j.original_chars} → {j.output_chars}
                  </td>
                  <td>{j.kind === "anonymize" ? total(j.placeholder_counts) : "—"}</td>
                  <td>
                    <Outcome job={j} />
                  </td>
                  <td>{when(j.expires_at)}</td>
                  <td className="actions-cell">
                    {j.has_anonymized_sql && <a href={downloads.anonymized(j.job_id)}>Anonymized SQL</a>}
                    {j.has_mapping && <a href={downloads.mapping(j.job_id)}>Mapping</a>}
                    {j.has_mapping && (
                      <Link href={`/deanonymize?job=${encodeURIComponent(j.job_id)}`}>Restore with this mapping</Link>
                    )}
                    {j.has_restored_sql && <a href={downloads.restored(j.job_id)}>Restored SQL</a>}
                    {!j.has_anonymized_sql && !j.has_mapping && !j.has_restored_sql && (
                      <span className="muted">content not available</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {data.pages > 1 && (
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
          )}
        </>
      )}
    </>
  );
}
