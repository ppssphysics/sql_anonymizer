"use client";

import { ListTodo, Plus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { workItems, type WorkItem } from "@/lib/api";
import { cn } from "@/lib/cn";
import { relativeTime } from "@/lib/format";
import { Button } from "../ui/button";
import { Card, CardHeader } from "../ui/card";
import { EmptyState } from "../ui/empty-state";
import { JobStatus } from "./job-status";
import { NewJobDialog } from "./new-job-dialog";
import { purposeMeta } from "./purpose";

/** Shown on Anonymize / Restore when no job is selected: every run belongs to a job. */
export function JobPicker({ step }: { step: "anonymize" | "restore" }) {
  const router = useRouter();
  const [jobs, setJobs] = useState<WorkItem[] | null>(null);
  const [creating, setCreating] = useState(false);
  const path = step === "anonymize" ? "/anonymize" : "/deanonymize";

  useEffect(() => {
    workItems.list().then((l) => setJobs(l.items), () => setJobs([]));
  }, []);

  const usable = (jobs ?? []).filter((j) => step === "anonymize" || j.has_mapping);
  return (
    <Card>
      <CardHeader
        icon={ListTodo}
        title="Which job is this for?"
        description={step === "anonymize" ? "Pick a job, or start a new one." : "Pick the job whose mapping to use, or start a new one with a mapping JSON."}
        actions={
          <Button variant="primary" icon={Plus} onClick={() => setCreating(true)}>
            New job
          </Button>
        }
      />
      <div className="p-4">
        {jobs && usable.length === 0 ? (
          <EmptyState icon={ListTodo} title={step === "anonymize" ? "No jobs yet" : "No job has a stored mapping"} className="py-6">
            Start a new job to continue.
          </EmptyState>
        ) : (
          <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
            {usable.slice(0, 9).map((j) => {
              const p = purposeMeta(j.purpose);
              const Icon = p.icon;
              return (
                <button
                  key={j.id}
                  type="button"
                  onClick={() => router.push(`${path}?job=${encodeURIComponent(j.id)}`)}
                  className="flex items-start gap-3 rounded-lg border border-border p-3 text-left transition-colors hover:border-accent hover:bg-accent-soft"
                >
                  <Icon className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
                  <span className="min-w-0 flex-1">
                    <span className={cn("block truncate text-sm font-medium", j.title ? "text-ink" : "text-muted italic")}>
                      {j.title ?? "Untitled job"}
                    </span>
                    <span className="mt-1 flex items-center gap-2 text-xs text-muted">
                      <JobStatus status={j.status} />
                      {relativeTime(j.updated_at)}
                    </span>
                  </span>
                </button>
              );
            })}
            {!jobs && <div className="h-20 animate-pulse rounded-lg bg-surface-muted sm:col-span-2 xl:col-span-3" />}
          </div>
        )}
      </div>
      <NewJobDialog open={creating} onClose={() => setCreating(false)} initialFirst={step} />
    </Card>
  );
}
