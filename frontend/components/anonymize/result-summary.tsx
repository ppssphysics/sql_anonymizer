import { ShieldAlert, ShieldCheck } from "lucide-react";
import type { AnonymizeResponse } from "@/lib/api";
import { count, plural } from "@/lib/format";
import { Alert } from "../ui/alert";
import { Kpi } from "../ui/kpi";
import { CATEGORY_LABEL, categoryOfPrefix, type PhCategory } from "../sql/placeholders";

export function categoryCounts(byPrefix: Record<string, number>): Partial<Record<PhCategory, number>> {
  const out: Partial<Record<PhCategory, number>> = {};
  for (const [prefix, n] of Object.entries(byPrefix)) {
    const c = categoryOfPrefix(prefix);
    if (c) out[c] = (out[c] ?? 0) + n;
  }
  return out;
}

export function ResultSummary({ result }: { result: AnonymizeResponse }) {
  const { stats, leak_report: leak } = result;
  const cats = categoryCounts(stats.placeholders_by_prefix);
  const total = Object.values(stats.placeholders_by_prefix).reduce((a, b) => a + b, 0);
  const removed = stats.original_chars - stats.stripped_chars;
  return (
    <section aria-label="Result summary" className="space-y-3 animate-slide-up">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <div
          className={
            leak.ok
              ? "flex items-center gap-3 rounded-xl border border-ok/30 bg-ok-bg px-4 py-3 text-ok-text xl:col-span-2"
              : "flex items-center gap-3 rounded-xl border border-danger/30 bg-danger-bg px-4 py-3 text-danger-text xl:col-span-2"
          }
        >
          {leak.ok ? <ShieldCheck className="size-7 shrink-0 text-ok" aria-hidden /> : <ShieldAlert className="size-7 shrink-0 text-danger" aria-hidden />}
          <div>
            <div className="text-sm font-semibold">{leak.ok ? "Leak check passed" : "Leak check failed"}</div>
            <div className="text-xs">
              {leak.ok
                ? "No original name or value was found in the output."
                : `${plural(leak.findings.length, "original value")} found in the output. Copy and download are blocked.`}
            </div>
          </div>
        </div>
        <Kpi label="Placeholders" value={count(total)} sub={`${result.mapping_entries.length} distinct`} />
        <Kpi label={CATEGORY_LABEL.object} value={count(cats.object ?? 0)} sub={`${count(cats.column ?? 0)} columns`} />
        <Kpi label="String values" value={count(cats.string ?? 0)} sub={`${count(cats.variable ?? 0)} variables`} />
        <Kpi
          label="Comments removed"
          value={removed > 0 ? `−${count(removed)}` : "0"}
          sub={`characters · input ${result.encoding}`}
        />
      </div>
      {result.warnings.map((w, i) => (
        <Alert key={i} tone="warn">
          {w}
        </Alert>
      ))}
    </section>
  );
}
