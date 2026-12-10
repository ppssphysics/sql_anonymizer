"use client";

import { Check, Clock, FileJson, History as HistoryIcon, KeyRound } from "lucide-react";
import Link from "next/link";
import type { JobSummary } from "@/lib/api";
import { cn } from "@/lib/cn";
import { relativeTime } from "@/lib/format";
import { placeholderTotal } from "../jobs/job-label";
import { Card, CardHeader } from "../ui/card";
import { Dropzone } from "../ui/dropzone";
import { EmptyState } from "../ui/empty-state";
import { Segmented } from "../ui/segmented";

export type MappingSourceMode = "job" | "file";
const VISIBLE_JOBS = 6;

export function MappingSource({
  mode,
  onMode,
  jobs,
  jobId,
  onJob,
  file,
  onFile,
}: {
  mode: MappingSourceMode;
  onMode: (m: MappingSourceMode) => void;
  jobs: JobSummary[];
  jobId: string;
  onJob: (id: string) => void;
  file: File | null;
  onFile: (f: File | null) => void;
}) {
  const usable = jobs.filter((j) => j.has_mapping);
  // keep a preselected job (from History) visible even if it is older than the first few
  const visible = usable.slice(0, VISIBLE_JOBS);
  const selected = usable.find((j) => j.job_id === jobId);
  if (selected && !visible.includes(selected)) visible.push(selected);

  return (
    <Card>
      <CardHeader
        icon={KeyRound}
        title="Mapping"
        description="The mapping the script was anonymized with."
        actions={
          <Segmented
            label="Mapping source"
            value={mode}
            onChange={onMode}
            options={[
              { value: "job", label: "From my jobs", icon: Clock },
              { value: "file", label: "Upload JSON", icon: FileJson },
            ]}
          />
        }
      />
      <div className="p-4">
        {mode === "file" ? (
          <Dropzone
            accept=".json"
            file={file}
            onFile={onFile}
            icon={FileJson}
            inputId="mapping_file"
            label="Choose the mapping JSON"
            hint="The mapping_….json file downloaded after anonymizing"
          />
        ) : usable.length === 0 ? (
          <EmptyState icon={KeyRound} title="No stored mapping yet" className="py-6">
            Anonymize a script first, or switch to “Upload JSON”.
          </EmptyState>
        ) : (
          <div role="radiogroup" aria-label="Your recent jobs" className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
            {visible.map((j) => {
              const active = j.job_id === jobId;
              return (
                <button
                  key={j.job_id}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  onClick={() => onJob(active ? "" : j.job_id)}
                  className={cn(
                    "group flex items-start gap-3 rounded-lg border p-3 text-left transition-colors",
                    active
                      ? "border-accent bg-accent-soft ring-2 ring-accent-ring"
                      : "border-border bg-surface hover:border-faint hover:bg-surface-muted",
                  )}
                >
                  <span
                    className={cn(
                      "mt-0.5 grid size-4 shrink-0 place-items-center rounded-full border",
                      active ? "border-accent bg-accent text-white" : "border-border-input bg-surface",
                    )}
                  >
                    {active && <Check className="size-3" aria-hidden />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-mono text-xs text-ink">{j.label}</span>
                    <span className="mt-1 flex items-center gap-2 text-xs text-muted">
                      <span>{relativeTime(j.created_at)}</span>
                      <span aria-hidden>·</span>
                      <span>{placeholderTotal(j)} placeholders</span>
                    </span>
                  </span>
                </button>
              );
            })}
          </div>
        )}
        {mode === "job" && usable.length > VISIBLE_JOBS && (
          <Link href="/history" className="mt-3 inline-flex items-center gap-1.5 text-xs font-medium text-accent hover:text-accent-strong">
            <HistoryIcon className="size-3.5" aria-hidden />
            Older jobs are in History
          </Link>
        )}
      </div>
    </Card>
  );
}
