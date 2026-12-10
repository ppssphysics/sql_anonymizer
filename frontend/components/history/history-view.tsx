"use client";

import { AlertTriangle, Download, FileJson, History as HistoryIcon, Layers, RotateCcw, ShieldAlert, ShieldCheck, Wand2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, downloads, type JobList, type JobSummary } from "@/lib/api";
import { cn } from "@/lib/cn";
import { count, dateTime, relativeTime } from "@/lib/format";
import { placeholderTotal } from "../jobs/job-label";
import { PageHeader } from "../shell/page-header";
import { buttonClasses, ButtonLink } from "../ui/button";
import { Card } from "../ui/card";
import { Chip } from "../ui/chip";
import { EmptyState } from "../ui/empty-state";
import { ErrorAlert } from "../ui/error-alert";
import { Pager } from "../ui/pager";
import { Segmented } from "../ui/segmented";
import { Tooltip } from "../ui/tooltip";

type Kind = "all" | "anonymize" | "restore";

export function HistoryView() {
  const [kind, setKind] = useState<Kind>("all");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<JobList | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    setError(null);
    api.jobs(kind === "all" ? undefined : kind, page).then(setData, setError);
  }, [kind, page]);

  return (
    <>
      <PageHeader
        title="History"
        description="Your own jobs. Stored mappings and SQL are deleted when a job expires; the entry itself stays."
        aside={
          <Segmented
            label="Show"
            value={kind}
            onChange={(k) => {
              setKind(k);
              setPage(1);
            }}
            options={[
              { value: "all", label: "All" },
              { value: "anonymize", label: "Anonymized", icon: Wand2 },
              { value: "restore", label: "Restored", icon: RotateCcw },
            ]}
          />
        }
      />
      <ErrorAlert error={error} />
      {!(error && !data) && (
      <Card className="mt-4 overflow-hidden">
        {data && data.items.length === 0 ? (
          <EmptyState
            icon={HistoryIcon}
            title="No jobs yet"
            action={
              <ButtonLink href="/" variant="primary" icon={Wand2}>
                Anonymize a script
              </ButtonLink>
            }
          >
            Every script you anonymize or restore shows up here.
          </EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] text-sm">
              <thead className="border-b border-border bg-surface-muted text-left text-xs uppercase tracking-[0.06em] text-muted">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Job</th>
                  <th className="px-4 py-2.5 font-medium">Size</th>
                  <th className="px-4 py-2.5 font-medium">Result</th>
                  <th className="px-4 py-2.5 font-medium">Content kept until</th>
                  <th className="px-4 py-2.5 text-right font-medium">Actions</th>
                </tr>
              </thead>
              <tbody>
                {(data?.items ?? []).map((j) => (
                  <Row key={j.job_id} job={j} />
                ))}
              </tbody>
            </table>
            {!data && <div className="h-40 animate-pulse bg-surface-muted" aria-label="Loading" />}
          </div>
        )}
        {data && <Pager page={data.page} pages={data.pages} onPage={setPage} />}
      </Card>
      )}
    </>
  );
}

function Row({ job: j }: { job: JobSummary }) {
  const anonymize = j.kind === "anonymize";
  const r = j.report_counts ?? {};
  const expired = new Date(j.expires_at).getTime() <= Date.now();
  const available = j.has_mapping || j.has_anonymized_sql || j.has_restored_sql;
  return (
    <tr className="border-b border-border-soft align-top last:border-0 hover:bg-surface-muted">
      <td className="max-w-[460px] px-4 py-3">
        <div className="flex items-start gap-3">
          <span
            className={cn(
              "mt-0.5 grid size-7 shrink-0 place-items-center rounded-lg",
              anonymize ? "bg-accent-soft text-accent" : "bg-ok-bg text-ok",
            )}
            title={anonymize ? "Anonymized" : "Restored"}
          >
            {anonymize ? <Wand2 className="size-3.5" aria-hidden /> : <RotateCcw className="size-3.5" aria-hidden />}
          </span>
          <div className="min-w-0">
            <div className="truncate font-mono text-[13px] text-ink">{j.label}</div>
            <div className="mt-0.5 flex items-center gap-1.5 text-xs text-muted" title={dateTime(j.created_at)}>
              {anonymize ? "Anonymized" : "Restored"} {relativeTime(j.created_at)}
              {j.parent_job_id && (
                <span className="inline-flex items-center gap-1 text-faint">
                  · <Layers className="size-3" aria-hidden /> {anonymize ? "extends a mapping" : "from a stored mapping"}
                </span>
              )}
            </div>
          </div>
        </div>
      </td>
      <td className="font-numeric px-4 py-3 text-xs whitespace-nowrap text-muted">
        {count(j.original_chars)} → {count(j.output_chars)}
        <div className="text-faint">characters</div>
      </td>
      <td className="px-4 py-3">
        {anonymize ? (
          <div className="flex flex-wrap items-center gap-1.5">
            {j.leak_ok ? (
              <Chip tone="ok" icon={ShieldCheck}>
                Leak check passed
              </Chip>
            ) : (
              <Chip tone="danger" icon={ShieldAlert}>
                Blocked
              </Chip>
            )}
            <span className="font-numeric text-xs text-muted">{placeholderTotal(j)} placeholders</span>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-1.5">
            <Chip tone="ok">{r.restored ?? 0} restored</Chip>
            {(r.near_misses ?? 0) > 0 && (
              <Chip tone="danger" icon={AlertTriangle}>
                {r.near_misses} near miss{r.near_misses === 1 ? "" : "es"}
              </Chip>
            )}
          </div>
        )}
      </td>
      <td className="px-4 py-3 text-xs whitespace-nowrap" title={dateTime(j.expires_at)}>
        {expired ? <span className="text-faint">Expired</span> : <span className="text-muted">{relativeTime(j.expires_at)}</span>}
      </td>
      <td className="px-4 py-3">
        <div className="flex items-center justify-end gap-1">
          {j.has_mapping && (
            <Link href={`/deanonymize?job=${encodeURIComponent(j.job_id)}`} className={buttonClasses("secondary", "sm")}>
              <RotateCcw className="size-3.5" aria-hidden />
              Restore with this mapping
            </Link>
          )}
          {j.has_anonymized_sql && (
            <IconLink href={downloads.anonymized(j.job_id)} label="Anonymized SQL" icon={Download} />
          )}
          {j.has_mapping && <IconLink href={downloads.mapping(j.job_id)} label="Mapping" icon={FileJson} />}
          {j.has_restored_sql && <IconLink href={downloads.restored(j.job_id)} label="Restored SQL" icon={Download} />}
          {!available && <span className="text-xs text-faint">content not available</span>}
        </div>
      </td>
    </tr>
  );
}

function IconLink({ href, label, icon: Icon }: { href: string; label: string; icon: typeof Download }) {
  return (
    <Tooltip label={`Download ${label.toLowerCase()}`}>
      <a href={href} aria-label={label} className={buttonClasses("ghost", "sm", "px-2")}>
        <Icon className="size-4" aria-hidden />
      </a>
    </Tooltip>
  );
}
