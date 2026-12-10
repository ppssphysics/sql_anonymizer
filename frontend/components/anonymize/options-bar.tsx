"use client";

import { Layers, ListPlus, Settings2 } from "lucide-react";
import type { AppConfig, JobSummary } from "@/lib/api";
import { Dropzone } from "../ui/dropzone";
import { Select, TextInput } from "../ui/field";
import { Toggle } from "../ui/toggle";
import { formatJob } from "../jobs/job-label";

export type AnonymizeOptionsState = {
  numbers: boolean;
  aliases: boolean;
  extraAllowlist: string;
  extendJob: string;
  extendFile: File | null;
};

export function OptionsBar({
  value,
  onChange,
  config,
  jobs,
}: {
  value: AnonymizeOptionsState;
  onChange: (v: AnonymizeOptionsState) => void;
  config: AppConfig | null;
  jobs: JobSummary[];
}) {
  const set = (patch: Partial<AnonymizeOptionsState>) => onChange({ ...value, ...patch });
  const extendable = jobs.filter((j) => j.has_mapping);
  return (
    <details className="group rounded-xl border border-border bg-surface shadow-card [&_summary::-webkit-details-marker]:hidden">
      <summary className="flex cursor-pointer list-none items-center gap-3 px-4 py-2.5 text-sm">
        <Settings2 className="size-4 text-muted" aria-hidden />
        <span className="font-medium text-ink">Options</span>
        <span className="truncate text-xs text-muted">
          {value.numbers ? "Numbers anonymized" : "Numbers kept"} · {value.aliases ? "aliases anonymized" : "aliases kept"}
          {value.extraAllowlist.trim() && " · extra allowlist"}
          {(value.extendJob || value.extendFile) && " · extending a mapping"}
        </span>
        <span className="ml-auto text-xs text-accent group-open:hidden">Show</span>
        <span className="ml-auto hidden text-xs text-accent group-open:inline">Hide</span>
      </summary>
      <div className="grid gap-5 border-t border-border-soft px-4 py-4 md:grid-cols-3">
        <div className="space-y-3">
          <Toggle
            checked={value.numbers}
            onChange={(numbers) => set({ numbers })}
            label="Anonymize numeric literals"
            description="Numbers are kept by default; they rarely identify anything."
          />
          <Toggle
            checked={value.aliases}
            onChange={(aliases) => set({ aliases })}
            label="Anonymize table aliases"
            description="Turn off to keep short aliases such as o or c readable."
          />
        </div>
        <div>
          <label htmlFor="extra_allowlist" className="flex items-center gap-2 text-sm font-medium text-ink">
            <ListPlus className="size-4 text-muted" aria-hidden />
            Extra allowlist
          </label>
          <TextInput
            id="extra_allowlist"
            className="mt-1.5"
            placeholder="Comma-separated names to keep as they are"
            value={value.extraAllowlist}
            onChange={(e) => set({ extraAllowlist: e.target.value })}
          />
          <p className="mt-1.5 text-xs text-muted">
            Always kept: <span className="font-mono">{config?.allowlist.join(", ") ?? "…"}</span>
          </p>
        </div>
        <div>
          <label htmlFor="extend_job" className="flex items-center gap-2 text-sm font-medium text-ink">
            <Layers className="size-4 text-muted" aria-hidden />
            Extend an existing mapping
          </label>
          <p className="mt-0.5 text-xs text-muted">The same names get the same placeholders across scripts.</p>
          <Select
            id="extend_job"
            className="mt-1.5"
            value={value.extendJob}
            disabled={value.extendFile !== null}
            onChange={(e) => set({ extendJob: e.target.value })}
          >
            <option value="">No, start a new mapping</option>
            {extendable.map((j) => (
              <option key={j.job_id} value={j.job_id}>
                {formatJob(j)}
              </option>
            ))}
          </Select>
          <div className="mt-2">
            <Dropzone
              compact
              accept=".json"
              file={value.extendFile}
              onFile={(extendFile) => set({ extendFile, extendJob: "" })}
              label="Upload a mapping JSON"
            />
          </div>
        </div>
      </div>
    </details>
  );
}
