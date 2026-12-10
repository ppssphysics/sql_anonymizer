"use client";

import { FilePlus2, RotateCcw, Wand2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { workItems } from "@/lib/api";
import { cn } from "@/lib/cn";
import { Button } from "../ui/button";
import { Dialog } from "../ui/dialog";
import { ErrorAlert } from "../ui/error-alert";
import { useToast } from "../ui/toast";
import { EMPTY_JOB, JobForm, toPayload, type JobFormValue } from "./job-form";

type FirstStep = "anonymize" | "restore";

/** Create a job, then go straight to its first step. */
export function NewJobDialog({
  open,
  onClose,
  initialFirst = "anonymize",
}: {
  open: boolean;
  onClose: () => void;
  initialFirst?: FirstStep;
}) {
  const router = useRouter();
  const toast = useToast();
  const [value, setValue] = useState<JobFormValue>(EMPTY_JOB);
  const [first, setFirst] = useState<FirstStep>(initialFirst);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    if (open) {
      setValue(EMPTY_JOB);
      setFirst(initialFirst);
      setError(null);
    }
  }, [open, initialFirst]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const job = await workItems.create(toPayload(value));
      toast("Job created");
      router.push(`/${first === "anonymize" ? "anonymize" : "deanonymize"}?job=${encodeURIComponent(job.id)}`);
      onClose();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={() => !busy && onClose()}
      title="New job"
      description="Describe the work first. Everything you anonymize and restore is kept together in this job."
      icon={FilePlus2}
      size="lg"
    >
      <form onSubmit={submit} className="space-y-5">
        <ErrorAlert error={error} />
        <JobForm value={value} onChange={setValue} />
        <fieldset>
          <legend className="text-sm font-medium text-ink">First step</legend>
          <div role="radiogroup" aria-label="First step" className="mt-1.5 grid gap-2 sm:grid-cols-2">
            {(
              [
                { v: "anonymize", icon: Wand2, title: "Anonymize a script", text: "Start from your T-SQL." },
                { v: "restore", icon: RotateCcw, title: "Restore an AI answer", text: "I already have a mapping JSON." },
              ] as const
            ).map(({ v, icon: Icon, title, text }) => (
              <button
                key={v}
                type="button"
                role="radio"
                aria-checked={first === v}
                onClick={() => setFirst(v)}
                className={cn(
                  "flex items-start gap-2.5 rounded-lg border p-3 text-left transition-colors",
                  first === v ? "border-accent bg-accent-soft ring-2 ring-accent-ring" : "border-border hover:bg-surface-muted",
                )}
              >
                <Icon className={cn("mt-0.5 size-4", first === v ? "text-accent" : "text-muted")} aria-hidden />
                <span>
                  <span className="block text-sm font-medium text-ink">{title}</span>
                  <span className="block text-xs text-muted">{text}</span>
                </span>
              </button>
            ))}
          </div>
        </fieldset>
        <div className="flex justify-end gap-2 border-t border-border-soft pt-4">
          <Button onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" icon={first === "anonymize" ? Wand2 : RotateCcw} loading={busy} disabled={!value.title.trim()}>
            {first === "anonymize" ? "Create and anonymize" : "Create and restore"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
