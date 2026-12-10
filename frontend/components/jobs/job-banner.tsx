import { ArrowLeftRight, ExternalLink } from "lucide-react";
import Link from "next/link";
import type { WorkItemDetail } from "@/lib/api";
import { cn } from "@/lib/cn";
import { buttonClasses } from "../ui/button";
import { JobStatus } from "./job-status";
import { purposeMeta } from "./purpose";

/** "You are working in job X" strip at the top of Anonymize and Restore. */
export function JobBanner({ job, switchHref }: { job: WorkItemDetail; switchHref: string }) {
  const p = purposeMeta(job.purpose);
  const Icon = p.icon;
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-surface px-4 py-3 shadow-card">
      <span className="grid size-9 place-items-center rounded-lg bg-surface-sunken text-ink-soft">
        <Icon className="size-4" aria-hidden />
      </span>
      <div className="min-w-0 flex-1">
        <div className="text-[11px] font-semibold uppercase tracking-[0.07em] text-muted">Job</div>
        <div className={cn("truncate text-sm font-semibold", job.title ? "text-ink" : "text-muted italic")}>
          {job.title ?? "Untitled job"}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <JobStatus status={job.status} />
        <span className="text-muted">{p.label}</span>
        {job.reference && <span className="rounded border border-border px-1.5 font-mono text-ink-soft">{job.reference}</span>}
        {job.target && <span className="font-mono text-muted">{job.target}</span>}
      </div>
      <div className="flex gap-1">
        <Link href={`/jobs/${encodeURIComponent(job.id)}`} className={buttonClasses("ghost", "sm")}>
          <ExternalLink className="size-3.5" aria-hidden />
          Open job
        </Link>
        <Link href={switchHref} className={buttonClasses("ghost", "sm")}>
          <ArrowLeftRight className="size-3.5" aria-hidden />
          Change job
        </Link>
      </div>
    </div>
  );
}
