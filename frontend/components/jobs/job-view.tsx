"use client";

import {
  AlertTriangle,
  ArrowLeft,
  Download,
  FileJson,
  Pencil,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  Wand2,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { downloads, workItems, type JobSummary, type WorkItemDetail } from "@/lib/api";
import { cn } from "@/lib/cn";
import { count, dateTime, plural, relativeTime } from "@/lib/format";
import { Button, ButtonLink, buttonClasses } from "../ui/button";
import { Card, SectionLabel } from "../ui/card";
import { Chip } from "../ui/chip";
import { Dialog } from "../ui/dialog";
import { EmptyState } from "../ui/empty-state";
import { ErrorAlert } from "../ui/error-alert";
import { useToast } from "../ui/toast";
import { JobForm, toPayload, type JobFormValue } from "./job-form";
import { JobStatus, statusHint } from "./job-status";
import { purposeMeta } from "./purpose";

export function JobView({ id }: { id: string }) {
  const router = useRouter();
  const toast = useToast();
  const [job, setJob] = useState<WorkItemDetail | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [dialogError, setDialogError] = useState<unknown>(null);
  const [form, setForm] = useState<JobFormValue | null>(null);

  useEffect(() => {
    workItems.get(id).then(setJob, setError);
  }, [id]);

  function startEdit() {
    if (!job) return;
    setForm({
      title: job.title ?? "",
      purpose: job.purpose,
      reference: job.reference ?? "",
      target: job.target ?? "",
      notes: job.notes ?? "",
    });
    setDialogError(null);
    setEditing(true);
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!form) return;
    setBusy(true);
    setDialogError(null);
    try {
      const p = toPayload(form);
      setJob(await workItems.update(id, p));
      setEditing(false);
      toast("Job updated");
    } catch (err) {
      setDialogError(err);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setBusy(true);
    setDialogError(null);
    try {
      await workItems.remove(id);
      toast("Job deleted");
      router.push("/");
    } catch (err) {
      setDialogError(err);
      setBusy(false);
    }
  }

  if (error && !job) {
    return (
      <>
        <BackLink />
        <ErrorAlert error={error} />
      </>
    );
  }
  if (!job) return <div className="h-64 animate-pulse rounded-xl bg-surface-muted" aria-label="Loading" />;

  const p = purposeMeta(job.purpose);
  const PurposeIcon = p.icon;
  const jobParam = `job=${encodeURIComponent(job.id)}`;
  return (
    <>
      <BackLink />
      <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className={cn("text-xl font-semibold tracking-tight", job.title ? "text-ink" : "text-muted italic")}>
            {job.title ?? (job.status === "expired" ? "Expired job" : "Untitled job")}
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <JobStatus status={job.status} />
            <Chip icon={PurposeIcon}>{p.label}</Chip>
            {job.reference && <span className="rounded border border-border bg-surface px-1.5 py-0.5 font-mono text-xs text-ink-soft">{job.reference}</span>}
          </div>
        </div>
        <div className="flex gap-2">
          <Button icon={Pencil} onClick={startEdit} disabled={job.status === "expired" && !job.title}>
            Edit
          </Button>
          <Button
            variant="danger-ghost"
            icon={Trash2}
            onClick={() => {
              setDialogError(null);
              setDeleting(true);
            }}
          >
            Delete
          </Button>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div className="space-y-4">
          <Card className="flex flex-wrap items-center gap-4 p-4">
            <div className="min-w-0 flex-1">
              <SectionLabel>Next step</SectionLabel>
              <p className="mt-1 text-sm text-ink">{statusHint(job.status)}.</p>
            </div>
            <Link href={`/anonymize?${jobParam}`} className={buttonClasses(job.status === "draft" || job.status === "blocked" ? "primary" : "secondary")}>
              <Wand2 className="size-4" aria-hidden />
              {job.anonymize_runs ? "Anonymize a revised script" : "Anonymize a script"}
            </Link>
            <Link
              href={`/deanonymize?${jobParam}`}
              className={buttonClasses(job.status === "anonymized" ? "primary" : "secondary")}
              aria-disabled={!job.has_mapping || undefined}
            >
              <RotateCcw className="size-4" aria-hidden />
              Restore an AI answer
            </Link>
          </Card>

          <Card className="overflow-hidden">
            <div className="border-b border-border-soft px-4 py-3">
              <h2 className="text-sm font-semibold text-ink">Runs</h2>
              <p className="text-xs text-muted">
                {plural(job.anonymize_runs, "anonymization")} · {plural(job.restore_runs, "restore")}. Restored SQL is kept
                for one hour only.
              </p>
            </div>
            {job.runs.length === 0 ? (
              <EmptyState icon={Wand2} title="Nothing run yet" className="py-10">
                Anonymize the script you want to send to your AI.
              </EmptyState>
            ) : (
              <ol className="divide-y divide-border-soft">
                {job.runs.map((r) => (
                  <RunItem key={r.job_id} run={r} />
                ))}
              </ol>
            )}
          </Card>
        </div>

        <Card className="h-fit p-4">
          <h2 className="text-sm font-semibold text-ink">Details</h2>
          <dl className="mt-3 space-y-3 text-sm">
            <Detail label="Reason" value={p.label} />
            <Detail label="Reference" value={job.reference} mono />
            <Detail label="Target database / server" value={job.target} mono />
            <div>
              <dt>
                <SectionLabel>Notes</SectionLabel>
              </dt>
              <dd className="mt-1 whitespace-pre-wrap text-ink-soft">{job.notes ?? <span className="text-faint">—</span>}</dd>
            </div>
            <Detail label="Created" value={dateTime(job.created_at)} />
            <Detail label="Last activity" value={relativeTime(job.updated_at)} />
            <Detail label="Kept until" value={`${dateTime(job.expires_at)} (${relativeTime(job.expires_at)})`} />
          </dl>
          <p className="mt-4 text-xs text-faint">Details and stored content are deleted at that date; it moves forward with each new run.</p>
        </Card>
      </div>

      <Dialog open={editing} onClose={() => !busy && setEditing(false)} title="Edit job" icon={Pencil} size="lg">
        {form && (
          <form onSubmit={save} className="space-y-5">
            <ErrorAlert error={dialogError} />
            <JobForm value={form} onChange={setForm} />
            <div className="flex justify-end gap-2 border-t border-border-soft pt-4">
              <Button onClick={() => setEditing(false)} disabled={busy}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" loading={busy} disabled={!form.title.trim()}>
                Save
              </Button>
            </div>
          </form>
        )}
      </Dialog>

      <Dialog
        open={deleting}
        onClose={() => !busy && setDeleting(false)}
        title="Delete this job?"
        description="Its details, stored mappings and anonymized scripts are deleted now. Downloaded mapping files keep working. The audit log keeps a record that the job existed."
        icon={Trash2}
        tone="danger"
        footer={
          <>
            <Button onClick={() => setDeleting(false)} disabled={busy}>
              Cancel
            </Button>
            <Button variant="danger" loading={busy} onClick={remove}>
              Delete job
            </Button>
          </>
        }
      >
        {dialogError ? <ErrorAlert error={dialogError} /> : null}
      </Dialog>
    </>
  );
}

function BackLink() {
  return (
    <Link href="/" className="mb-3 inline-flex items-center gap-1.5 text-sm text-muted hover:text-ink">
      <ArrowLeft className="size-4" aria-hidden />
      My List
    </Link>
  );
}

function Detail({ label, value, mono = false }: { label: string; value: string | null | undefined; mono?: boolean }) {
  return (
    <div>
      <dt>
        <SectionLabel>{label}</SectionLabel>
      </dt>
      <dd className={cn("mt-1 text-ink-soft", mono && "font-mono text-[13px]")}>{value ?? <span className="font-sans text-faint">—</span>}</dd>
    </div>
  );
}

function RunItem({ run: r }: { run: JobSummary }) {
  const anonymize = r.kind === "anonymize";
  const rc = r.report_counts ?? {};
  const placeholders = Object.values(r.placeholder_counts ?? {}).reduce((a, b) => a + b, 0);
  return (
    <li className="flex flex-wrap items-start gap-3 px-4 py-3">
      <span className={cn("mt-0.5 grid size-8 shrink-0 place-items-center rounded-lg", anonymize ? "bg-accent-soft text-accent" : "bg-ok-bg text-ok")}>
        {anonymize ? <Wand2 className="size-4" aria-hidden /> : <RotateCcw className="size-4" aria-hidden />}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="font-medium text-ink">{anonymize ? "Anonymized" : "Restored"}</span>
          <span className="text-xs text-muted" title={dateTime(r.created_at)}>
            {relativeTime(r.created_at)}
          </span>
          {anonymize ? (
            r.leak_ok ? (
              <Chip tone="ok" icon={ShieldCheck}>
                {count(placeholders)} placeholders
              </Chip>
            ) : (
              <Chip tone="danger" icon={ShieldAlert}>
                Blocked by the leak check
              </Chip>
            )
          ) : (
            <>
              <Chip tone="ok">{count(rc.restored ?? 0)} restored</Chip>
              {(rc.near_misses ?? 0) > 0 && (
                <Chip tone="danger" icon={AlertTriangle}>
                  {plural(rc.near_misses ?? 0, "near miss", "near misses")}
                </Chip>
              )}
            </>
          )}
          {anonymize && r.parent_job_id && <span className="text-xs text-faint">same placeholders as the previous run</span>}
        </div>
        <div className="mt-1 truncate font-mono text-xs text-muted">{r.label}</div>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        {r.has_anonymized_sql && (
          <ButtonLink size="sm" variant="ghost" icon={Download} href={downloads.anonymized(r.job_id)}>
            Anonymized SQL
          </ButtonLink>
        )}
        {r.has_mapping && (
          <ButtonLink size="sm" variant="ghost" icon={FileJson} href={downloads.mapping(r.job_id)}>
            Mapping
          </ButtonLink>
        )}
        {r.has_restored_sql && (
          <ButtonLink size="sm" variant="ghost" icon={Download} href={downloads.restored(r.job_id)}>
            Restored SQL
          </ButtonLink>
        )}
        {!r.has_anonymized_sql && !r.has_mapping && !r.has_restored_sql && <span className="text-xs text-faint">content not kept</span>}
      </div>
    </li>
  );
}
