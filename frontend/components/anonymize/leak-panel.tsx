import { ShieldAlert } from "lucide-react";
import type { AnonymizeResponse } from "@/lib/api";

/** Replaces the output editor when the leak check failed: what leaked, and where. */
export function LeakPanel({ result }: { result: AnonymizeResponse }) {
  return (
    <div role="alert" className="flex h-full flex-col overflow-auto bg-danger-bg/40 p-5">
      <div className="flex items-center gap-2 text-danger-text">
        <ShieldAlert className="size-5" aria-hidden />
        <h3 className="text-sm font-semibold">Leak check failed: output blocked</h3>
      </div>
      <p className="mt-2 text-sm text-danger-text">
        These original values were found in the anonymized SQL. Nothing can be copied or downloaded. If a kept word
        is actually one of your names, put it in brackets in your script (for example <code className="font-mono">[Status]</code>) and
        anonymize again.
      </p>
      <table className="mt-4 w-full overflow-hidden rounded-lg border border-danger/20 bg-surface text-sm">
        <thead className="bg-surface-muted text-left text-xs uppercase tracking-[0.06em] text-muted">
          <tr>
            <th className="px-3 py-2 font-medium">Line</th>
            <th className="px-3 py-2 font-medium">Column</th>
            <th className="px-3 py-2 font-medium">Original</th>
            <th className="px-3 py-2 font-medium">Placeholder</th>
            <th className="px-3 py-2 font-medium">Match</th>
          </tr>
        </thead>
        <tbody>
          {result.leak_report.findings.map((f, i) => (
            <tr key={i} className="border-t border-border-soft">
              <td className="font-numeric px-3 py-2">{f.line}</td>
              <td className="font-numeric px-3 py-2">{f.col}</td>
              <td className="px-3 py-2 font-mono font-medium text-danger-text">{f.original}</td>
              <td className="px-3 py-2 font-mono">{f.placeholder}</td>
              <td className="px-3 py-2 text-muted">{f.reason}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
