"use client";

import { AlertTriangle, CheckCircle2, Crosshair, MessageSquare, PackageOpen, Sparkle } from "lucide-react";
import type { DeanonymizeResponse } from "@/lib/api";
import { cn } from "@/lib/cn";
import { count, plural } from "@/lib/format";
import { Alert } from "../ui/alert";
import { Card } from "../ui/card";
import { Chip } from "../ui/chip";

type Report = DeanonymizeResponse["report"];

export function ReportPanel({ report, onReveal }: { report: Report; onReveal: (line: number, col: number, length: number) => void }) {
  const clean = report.near_misses.length === 0 && report.warnings.length === 0;
  return (
    <Card className="overflow-hidden animate-slide-up" aria-label="Report">
      <div className="flex flex-wrap items-center gap-2 border-b border-border-soft bg-surface-muted px-4 py-3">
        <h2 className="mr-2 text-sm font-semibold text-ink">Report</h2>
        <Chip tone="ok" icon={CheckCircle2}>
          {count(report.restored_count)} restored
        </Chip>
        <Chip tone={report.near_misses.length ? "danger" : "neutral"} icon={AlertTriangle}>
          {plural(report.near_misses.length, "near miss", "near misses")}
        </Chip>
        <Chip tone={report.unknown_identifiers.length ? "accent" : "neutral"} icon={Sparkle}>
          {plural(report.unknown_identifiers.length, "new identifier")}
        </Chip>
        <Chip tone={report.ai_comments.length ? "warn" : "neutral"} icon={MessageSquare}>
          {plural(report.ai_comments.length, "AI comment")}
        </Chip>
        <Chip tone="neutral" icon={PackageOpen}>
          {count(report.unused_placeholders.length)} unused
        </Chip>
      </div>
      <div className="space-y-4 p-4">
        {report.near_misses.length > 0 && (
          <Alert tone="danger" title={`${report.near_misses.length} near-miss placeholder${report.near_misses.length === 1 ? "" : "s"}: not restored`}>
            The AI probably changed these names. They are underlined in its answer; fix them before using the script.
            <ul className="mt-2 flex flex-wrap gap-2">
              {report.near_misses.map((n, i) => (
                <li key={i}>
                  <button
                    type="button"
                    onClick={() => onReveal(n.line, n.col, n.text.length)}
                    className="inline-flex items-center gap-1.5 rounded-md border border-danger/30 bg-surface px-2 py-1 font-mono text-xs text-danger-text hover:border-danger"
                  >
                    <Crosshair className="size-3" aria-hidden />
                    {n.text}
                    <span className="font-sans text-faint">
                      {n.line}:{n.col}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </Alert>
        )}
        {report.warnings.map((w, i) => (
          <Alert key={i} tone="warn">
            {w}
          </Alert>
        ))}
        {clean && (
          <Alert tone="ok" title="No placeholder problems found">
            Every placeholder in the AI&apos;s answer matched the mapping exactly.
          </Alert>
        )}

        <div className="grid gap-4 md:grid-cols-3">
          <Section
            title="New identifiers from the AI"
            hint="Kept as written: new aliases, CTEs or temp tables. Please review."
            empty={report.unknown_identifiers.length === 0}
          >
            <div className="flex flex-wrap gap-1.5">
              {report.unknown_identifiers.map((u) => (
                <span key={u} className="rounded-md border border-accent/25 bg-accent-soft px-1.5 py-0.5 font-mono text-xs text-accent-strong">
                  {u}
                </span>
              ))}
            </div>
          </Section>
          <Section title="Comments added by the AI" hint="Kept as they are. Placeholders inside them are not restored." empty={report.ai_comments.length === 0}>
            <ul className="space-y-1.5">
              {report.ai_comments.map((c, i) => (
                <li key={i}>
                  <button
                    type="button"
                    onClick={() => onReveal(c.line, c.col, c.text.length)}
                    className="flex w-full items-start gap-2 rounded-md px-1.5 py-1 text-left hover:bg-surface-sunken"
                  >
                    <span className="font-numeric mt-0.5 text-[11px] text-faint">L{c.line}</span>
                    <span className="min-w-0 truncate font-mono text-xs text-ink-soft">{c.text}</span>
                  </button>
                </li>
              ))}
            </ul>
          </Section>
          <Section title="Unused placeholders" hint="In the mapping but not in the answer: the AI may have removed redundant code." empty={report.unused_placeholders.length === 0}>
            <div className="flex max-h-32 flex-wrap gap-1.5 overflow-auto">
              {report.unused_placeholders.map((u) => (
                <span key={u} className="rounded-md border border-border bg-surface-muted px-1.5 py-0.5 font-mono text-xs text-muted">
                  {u}
                </span>
              ))}
            </div>
          </Section>
        </div>
      </div>
    </Card>
  );
}

function Section({ title, hint, empty, children }: { title: string; hint: string; empty: boolean; children: React.ReactNode }) {
  return (
    <section className={cn("rounded-lg border border-border-soft p-3", empty && "opacity-70")}>
      <h3 className="text-xs font-semibold uppercase tracking-[0.06em] text-muted">{title}</h3>
      <p className="mt-1 text-xs text-faint">{hint}</p>
      <div className="mt-2.5">{empty ? <p className="text-sm text-muted">None.</p> : children}</div>
    </section>
  );
}
