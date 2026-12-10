"use client";

import type { Purpose, WorkItemIn } from "@/lib/api";
import { cn } from "@/lib/cn";
import { Field, TextInput } from "../ui/field";
import { PURPOSES } from "./purpose";

export type JobFormValue = { title: string; purpose: Purpose; reference: string; target: string; notes: string };

export const EMPTY_JOB: JobFormValue = { title: "", purpose: "optimization", reference: "", target: "", notes: "" };

export function toPayload(v: JobFormValue): WorkItemIn {
  return {
    title: v.title.trim(),
    purpose: v.purpose,
    reference: v.reference.trim() || null,
    target: v.target.trim() || null,
    notes: v.notes.trim() || null,
  };
}

/** Title, reason, reference, target, notes. Shared by "New job" and "Edit job". */
export function JobForm({ value, onChange }: { value: JobFormValue; onChange: (v: JobFormValue) => void }) {
  const set = (patch: Partial<JobFormValue>) => onChange({ ...value, ...patch });
  return (
    <div className="space-y-4">
      <Field label="Title" htmlFor="job-title" hint="What is this about? Shown in My List.">
        <TextInput
          id="job-title"
          required
          autoFocus
          maxLength={200}
          placeholder="e.g. Month-end revenue report is slow"
          value={value.title}
          onChange={(e) => set({ title: e.target.value })}
        />
      </Field>
      <fieldset>
        <legend className="text-sm font-medium text-ink">Reason</legend>
        <div role="radiogroup" aria-label="Reason" className="mt-1.5 flex flex-wrap gap-1.5">
          {PURPOSES.map(({ value: p, label, icon: Icon }) => {
            const active = value.purpose === p;
            return (
              <button
                key={p}
                type="button"
                role="radio"
                aria-checked={active}
                onClick={() => set({ purpose: p })}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors",
                  active ? "border-accent bg-accent-soft text-accent-strong" : "border-border-input text-muted hover:text-ink",
                )}
              >
                <Icon className="size-3.5" aria-hidden />
                {label}
              </button>
            );
          })}
        </div>
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Reference" htmlFor="job-reference" hint="Ticket, change or incident number.">
          <TextInput id="job-reference" maxLength={100} placeholder="e.g. INC-1234" value={value.reference} onChange={(e) => set({ reference: e.target.value })} />
        </Field>
        <Field label="Target database / server" htmlFor="job-target" hint="Where the script runs.">
          <TextInput id="job-target" maxLength={200} placeholder="e.g. SalesDB on PRD-SQL01" value={value.target} onChange={(e) => set({ target: e.target.value })} />
        </Field>
      </div>
      <Field label="Notes" htmlFor="job-notes">
        <textarea
          id="job-notes"
          rows={3}
          maxLength={5000}
          placeholder="What should the AI improve? Anything to remember for later."
          value={value.notes}
          onChange={(e) => set({ notes: e.target.value })}
          className="w-full rounded-lg border border-border-input bg-surface px-3 py-2 text-sm text-ink placeholder:text-faint focus:border-accent focus:ring-2 focus:ring-accent-ring focus:outline-none"
        />
      </Field>
      <p className="text-xs text-faint">Stored encrypted. Kept as long as the job&apos;s content, then deleted.</p>
    </div>
  );
}
