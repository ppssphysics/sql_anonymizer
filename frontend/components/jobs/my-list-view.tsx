"use client";

import { ArrowRight, Eye, FileJson, ListTodo, Plus, RotateCcw, Search, Wand2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { downloads, workItems, type Purpose, type Schemas, type WorkItem } from "@/lib/api";
import { dateTime, plural, relativeTime } from "@/lib/format";
import { PageHeader } from "../shell/page-header";
import { Button, buttonClasses } from "../ui/button";
import { Card } from "../ui/card";
import { EmptyState } from "../ui/empty-state";
import { ErrorAlert } from "../ui/error-alert";
import { Select, TextInput } from "../ui/field";
import { Pager } from "../ui/pager";
import { Tooltip } from "../ui/tooltip";
import { JobStatus } from "./job-status";
import { NewJobDialog } from "./new-job-dialog";
import { PURPOSES, purposeMeta } from "./purpose";

type List = Schemas["WorkItemList"];

export function MyListView() {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [purpose, setPurpose] = useState<Purpose | "">("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<List | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [creating, setCreating] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    setError(null);
    workItems.list({ q: query, purpose, page }).then(setData, setError);
  }, [query, purpose, page]);

  function onSearch(v: string) {
    setQ(v);
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      setPage(1);
      setQuery(v);
    }, 250);
  }

  const filtered = Boolean(query.trim() || purpose);
  return (
    <>
      <PageHeader
        title="My List"
        description="Your jobs. Each job keeps its details, its anonymized scripts and the AI answers you restored."
        aside={
          <Button variant="primary" icon={Plus} onClick={() => setCreating(true)}>
            New job
          </Button>
        }
      />
      <ErrorAlert error={error} />
      {!(error && !data) && (
        <Card className="overflow-hidden">
          <div className="flex flex-wrap items-center gap-3 border-b border-border-soft px-4 py-3">
            <div className="relative w-72">
              <Search className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-faint" aria-hidden />
              <TextInput aria-label="Search jobs" placeholder="Search title, reference, target, notes" className="pl-8" value={q} onChange={(e) => onSearch(e.target.value)} />
            </div>
            <div className="w-52">
            <Select
              aria-label="Filter by reason"
              value={purpose}
              onChange={(e) => {
                setPage(1);
                setPurpose(e.target.value as Purpose | "");
              }}
            >
              <option value="">All reasons</option>
              {PURPOSES.map((p) => (
                <option key={p.value} value={p.value}>
                  {p.label}
                </option>
              ))}
            </Select>
            </div>
            {data && <span className="ml-auto text-xs text-muted">{plural(data.total, "job")}</span>}
          </div>
          {data && data.items.length === 0 ? (
            filtered ? (
              <EmptyState icon={Search} title="No job matches" />
            ) : (
              <EmptyState
                icon={ListTodo}
                title="No jobs yet"
                action={
                  <Button variant="primary" icon={Plus} onClick={() => setCreating(true)}>
                    Start your first job
                  </Button>
                }
              >
                A job groups one piece of work: you describe it, anonymize the script, ask your AI, then restore the
                real names.
              </EmptyState>
            )
          ) : (
            <div className="overflow-x-auto">
              <table className="jobs w-full min-w-[1040px] text-sm">
                <thead className="border-b border-border bg-surface-muted text-left text-xs uppercase tracking-[0.06em] text-muted">
                  <tr>
                    <th className="px-4 py-2.5 font-medium">Job</th>
                    <th className="px-4 py-2.5 font-medium">Target</th>
                    <th className="px-4 py-2.5 font-medium">Status</th>
                    <th className="px-4 py-2.5 font-medium">Runs</th>
                    <th className="px-4 py-2.5 font-medium">Last activity</th>
                    <th className="px-4 py-2.5 font-medium">Kept until</th>
                    <th className="px-4 py-2.5 text-right font-medium">Next step</th>
                  </tr>
                </thead>
                <tbody>
                  {(data?.items ?? []).map((j) => (
                    <JobRow key={j.id} job={j} />
                  ))}
                </tbody>
              </table>
              {!data && !error && <div className="h-48 animate-pulse bg-surface-muted" aria-label="Loading" />}
            </div>
          )}
          {data && <Pager page={data.page} pages={data.pages} onPage={setPage} />}
        </Card>
      )}
      <NewJobDialog open={creating} onClose={() => setCreating(false)} />
    </>
  );
}

function nextStep(j: WorkItem): { label: string; href: string; icon: typeof Wand2 } {
  const id = encodeURIComponent(j.id);
  switch (j.status) {
    case "draft":
    case "blocked":
      return { label: j.status === "draft" ? "Anonymize" : "Anonymize again", href: `/anonymize?job=${id}`, icon: Wand2 };
    case "anonymized":
      return { label: "Restore", href: `/deanonymize?job=${id}`, icon: RotateCcw };
    case "needs_review":
      return { label: "Review", href: `/jobs/${id}`, icon: Eye };
    default:
      return { label: "Open", href: `/jobs/${id}`, icon: ArrowRight };
  }
}

function JobRow({ job: j }: { job: WorkItem }) {
  const p = purposeMeta(j.purpose);
  const PurposeIcon = p.icon;
  const step = nextStep(j);
  const StepIcon = step.icon;
  const expired = new Date(j.expires_at).getTime() <= Date.now();
  return (
    <tr className="border-b border-border-soft align-top last:border-0 hover:bg-surface-muted">
      <td className="max-w-[420px] px-4 py-3">
        <Link href={`/jobs/${encodeURIComponent(j.id)}`} className="group block">
          <span className={j.title ? "font-medium text-ink group-hover:text-accent" : "font-medium text-muted italic group-hover:text-accent"}>
            {j.title ?? (j.status === "expired" ? "Expired job" : "Untitled job")}
          </span>
        </Link>
        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted">
          <span className="inline-flex items-center gap-1">
            <PurposeIcon className="size-3.5" aria-hidden />
            {p.label}
          </span>
          {j.reference && <span className="rounded border border-border bg-surface px-1.5 font-mono text-[11px] text-ink-soft">{j.reference}</span>}
        </div>
      </td>
      <td className="px-4 py-3 font-mono text-xs text-ink-soft">{j.target ?? <span className="font-sans text-faint">—</span>}</td>
      <td className="px-4 py-3">
        <JobStatus status={j.status} />
      </td>
      <td className="px-4 py-3 text-xs text-muted">
        {j.anonymize_runs + j.restore_runs === 0 ? (
          <span className="text-faint">None yet</span>
        ) : (
          <>
            <div>{plural(j.anonymize_runs, "anonymization")}</div>
            <div>{plural(j.restore_runs, "restore")}</div>
          </>
        )}
      </td>
      <td className="px-4 py-3 text-xs whitespace-nowrap text-muted" title={dateTime(j.updated_at)}>
        {relativeTime(j.updated_at)}
      </td>
      <td className="px-4 py-3 text-xs whitespace-nowrap" title={dateTime(j.expires_at)}>
        {expired ? <span className="text-faint">Expired</span> : <span className="text-muted">{relativeTime(j.expires_at)}</span>}
      </td>
      <td className="px-4 py-3">
        <div className="flex items-center justify-end gap-1">
          {j.latest_anonymize?.has_mapping && (
            <Tooltip label="Download the mapping">
              <a href={downloads.mapping(j.latest_anonymize.job_id)} aria-label="Mapping" className={buttonClasses("ghost", "sm", "px-2")}>
                <FileJson className="size-4" aria-hidden />
              </a>
            </Tooltip>
          )}
          <Link href={step.href} className={buttonClasses(j.status === "anonymized" || j.status === "draft" ? "primary" : "secondary", "sm")}>
            <StepIcon className="size-3.5" aria-hidden />
            {step.label}
          </Link>
        </div>
      </td>
    </tr>
  );
}
