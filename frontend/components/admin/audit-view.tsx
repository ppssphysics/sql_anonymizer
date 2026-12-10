"use client";

import {
  Ban,
  Download,
  FileJson,
  FilterX,
  KeyRound,
  LogIn,
  LogOut,
  RotateCcw,
  ScrollText,
  Search,
  ShieldAlert,
  ShieldCheck,
  Timer,
  UserCheck,
  UserPlus,
  UserX,
  Wand2,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { apiGet, type Schemas } from "@/lib/api";
import { dateTime, relativeTime } from "@/lib/format";
import { PageHeader } from "../shell/page-header";
import { Button } from "../ui/button";
import { Card } from "../ui/card";
import { Chip, type Tone } from "../ui/chip";
import { EmptyState } from "../ui/empty-state";
import { ErrorAlert } from "../ui/error-alert";
import { Field, Select, TextInput } from "../ui/field";
import { Pager } from "../ui/pager";

type AuditPage = Schemas["AuditPage"];
type Filters = { user: string; action: string; from: string; to: string };
const EMPTY: Filters = { user: "", action: "", from: "", to: "" };

const ACTION_META: Record<string, { label: string; icon: LucideIcon }> = {
  login: { label: "Logged in", icon: LogIn },
  login_failed: { label: "Failed login", icon: Ban },
  logout: { label: "Logged out", icon: LogOut },
  password_changed: { label: "Changed password", icon: KeyRound },
  anonymize: { label: "Anonymized a script", icon: Wand2 },
  anonymize_rejected: { label: "Anonymize rejected", icon: Ban },
  leak_blocked: { label: "Output blocked by leak check", icon: ShieldAlert },
  deanonymize: { label: "Restored names", icon: RotateCcw },
  download_anonymized: { label: "Downloaded anonymized SQL", icon: Download },
  download_mapping: { label: "Downloaded mapping", icon: FileJson },
  download_restored: { label: "Downloaded restored SQL", icon: Download },
  mapping_uploaded: { label: "Uploaded a mapping", icon: FileJson },
  job_expired: { label: "Job content expired", icon: Timer },
  user_created: { label: "Account created", icon: UserPlus },
  user_disabled: { label: "Account disabled", icon: UserX },
  user_enabled: { label: "Account enabled", icon: UserCheck },
  password_reset: { label: "Password reset", icon: KeyRound },
  role_changed: { label: "Role changed", icon: ShieldCheck },
};

const OUTCOME_TONE: Record<string, Tone> = { ok: "ok", denied: "danger", error: "warn" };

function nextDay(date: string): string {
  const d = new Date(`${date}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

function query(f: Filters, page: number): string {
  const q = new URLSearchParams({ page: String(page) });
  if (f.user.trim()) q.set("user", f.user.trim());
  if (f.action) q.set("action", f.action);
  if (f.from) q.set("from", f.from);
  if (f.to) q.set("to", nextDay(f.to)); // the API's "to" is exclusive; the date picker is inclusive
  return q.toString();
}

export function AuditView() {
  const [draft, setDraft] = useState<Filters>(EMPTY);
  const [filters, setFilters] = useState<Filters>(EMPTY);
  const [page, setPage] = useState(1);
  const [data, setData] = useState<AuditPage | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    setError(null);
    apiGet<AuditPage>(`/api/admin/audit?${query(filters, page)}`).then(setData, setError);
  }, [filters, page]);

  function apply(ev: FormEvent) {
    ev.preventDefault();
    setPage(1);
    setFilters(draft);
  }

  const filtered = JSON.stringify(filters) !== JSON.stringify(EMPTY);
  return (
    <>
      <PageHeader
        title="Audit log"
        description="Who did what, and when. Metadata only: no SQL, names, values or mappings are recorded or shown here."
      />
      <Card>
        <form onSubmit={apply} className="grid items-end gap-3 p-4 sm:grid-cols-2 lg:grid-cols-[1.2fr_1.6fr_1fr_1fr_auto]">
          <Field label="User" htmlFor="f-user">
            <TextInput id="f-user" placeholder="Username" value={draft.user} onChange={(e) => setDraft({ ...draft, user: e.target.value })} />
          </Field>
          <Field label="Action" htmlFor="f-action">
            <Select id="f-action" value={draft.action} onChange={(e) => setDraft({ ...draft, action: e.target.value })}>
              <option value="">Any action</option>
              {(data?.actions ?? []).map((a) => (
                <option key={a} value={a}>
                  {ACTION_META[a]?.label ?? a}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="From" htmlFor="f-from">
            <TextInput id="f-from" type="date" value={draft.from} onChange={(e) => setDraft({ ...draft, from: e.target.value })} />
          </Field>
          <Field label="To" htmlFor="f-to">
            <TextInput id="f-to" type="date" value={draft.to} onChange={(e) => setDraft({ ...draft, to: e.target.value })} />
          </Field>
          <div className="flex gap-2">
            <Button type="submit" variant="primary" icon={Search}>
              Filter
            </Button>
            <Button
              icon={FilterX}
              aria-label="Reset filters"
              disabled={!filtered && JSON.stringify(draft) === JSON.stringify(EMPTY)}
              onClick={() => {
                setDraft(EMPTY);
                setFilters(EMPTY);
                setPage(1);
              }}
            />
          </div>
        </form>
      </Card>
      <div className="mt-4">
        <ErrorAlert error={error} />
      </div>
      {!(error && !data) && (
      <Card className="mt-4 overflow-hidden">
        {data && data.items.length === 0 ? (
          <EmptyState icon={ScrollText} title={filtered ? "No events match these filters" : "No events yet"} />
        ) : (
          <div className="overflow-x-auto">
            <table className="audit w-full min-w-[980px] text-sm">
              <thead className="border-b border-border bg-surface-muted text-left text-xs uppercase tracking-[0.06em] text-muted">
                <tr>
                  <th className="px-4 py-2.5 font-medium">When</th>
                  <th className="px-4 py-2.5 font-medium">User</th>
                  <th className="px-4 py-2.5 font-medium">Action</th>
                  <th className="px-4 py-2.5 font-medium">Outcome</th>
                  <th className="px-4 py-2.5 font-medium">Job</th>
                  <th className="px-4 py-2.5 font-medium">IP</th>
                  <th className="px-4 py-2.5 font-medium">Details</th>
                </tr>
              </thead>
              <tbody>
                {(data?.items ?? []).map((e) => {
                  const meta = ACTION_META[e.action] ?? { label: e.action, icon: ScrollText };
                  const Icon = meta.icon;
                  return (
                    <tr key={e.id} className="border-b border-border-soft align-top last:border-0 hover:bg-surface-muted">
                      <td className="px-4 py-2.5 whitespace-nowrap" title={dateTime(e.ts)}>
                        <div className="text-ink">{relativeTime(e.ts)}</div>
                        <div className="font-numeric text-[11px] text-faint">{dateTime(e.ts)}</div>
                      </td>
                      <td className="px-4 py-2.5">
                        {e.username ? (
                          <span className="inline-flex items-center gap-2">
                            <span className="grid size-6 place-items-center rounded-full bg-surface-sunken text-[10px] font-semibold text-ink-soft">
                              {e.username.slice(0, 2).toUpperCase()}
                            </span>
                            {e.username}
                          </span>
                        ) : (
                          <span className="text-faint">—</span>
                        )}
                      </td>
                      <td className="px-4 py-2.5">
                        <span className="inline-flex items-center gap-2 text-ink" title={e.action}>
                          <Icon className="size-4 text-muted" aria-hidden />
                          {meta.label}
                        </span>
                      </td>
                      <td className="px-4 py-2.5">
                        <Chip tone={OUTCOME_TONE[e.outcome] ?? "neutral"}>{e.outcome}</Chip>
                      </td>
                      <td className="px-4 py-2.5">
                        {e.job_id ? (
                          <code className="font-mono text-xs text-muted" title={e.job_id}>
                            {e.job_id.slice(0, 8)}
                          </code>
                        ) : (
                          <span className="text-faint">—</span>
                        )}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-xs text-muted">{e.ip ?? "—"}</td>
                      <td className="px-4 py-2.5">
                        <div className="flex max-w-[380px] flex-wrap gap-1">
                          {Object.entries(e.details).map(([k, v]) => (
                            <span key={k} className="rounded border border-border-soft bg-surface-muted px-1.5 py-px font-mono text-[11px] break-all text-ink-soft">
                              <span className="text-faint">{k}=</span>
                              {typeof v === "object" && v !== null
                                ? Object.entries(v as Record<string, unknown>)
                                    .map(([kk, vv]) => `${kk} ${String(vv)}`)
                                    .join(" · ")
                                : String(v)}
                            </span>
                          ))}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {!data && !error && <div className="h-40 animate-pulse bg-surface-muted" aria-label="Loading" />}
          </div>
        )}
        {data && <Pager page={data.page} pages={data.pages} onPage={setPage} />}
      </Card>
      )}
    </>
  );
}
