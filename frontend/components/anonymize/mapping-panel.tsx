"use client";

import { Eye, FileJson, KeyRound, ListChecks, Lock, MessageSquareText, Search, TableProperties } from "lucide-react";
import { useMemo, useState } from "react";
import { downloads, type AnonymizeResponse } from "@/lib/api";
import { cn } from "@/lib/cn";
import { count } from "@/lib/format";
import { CATEGORY_LABEL, CATEGORY_ORDER, categoryOfPlaceholder, type PhCategory } from "../sql/placeholders";
import { ButtonLink } from "../ui/button";
import { Card } from "../ui/card";
import { CopyButton } from "../ui/copy-button";
import { EmptyState } from "../ui/empty-state";
import { TextInput } from "../ui/field";
import { Tabs } from "../ui/tabs";
import { useToast } from "../ui/toast";

type Tab = "mapping" | "kept" | "prompt";

export function MappingPanel({ result, retentionDays }: { result: AnonymizeResponse; retentionDays: number | null }) {
  const [tab, setTab] = useState<Tab>("mapping");
  const toast = useToast();
  return (
    <Card className="overflow-hidden animate-slide-up">
      <div className="flex flex-wrap items-center gap-3 border-b border-border-soft bg-surface-muted px-4 py-3">
        <span className="grid size-8 place-items-center rounded-lg bg-warn-bg text-warn-text">
          <Lock className="size-4" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold text-ink">
            Mapping <span className="font-normal text-muted">· placeholders ↔ real names</span>
          </h2>
          <p className="mt-0.5 text-xs text-warn-text">
            <strong>Confidential: keep internal, never send to the AI.</strong>{" "}
            <span className="text-muted">
              {retentionDays !== null
                ? `Stored encrypted on this server for ${retentionDays} days (see History).`
                : "Kept in this server's memory only; lost when the server restarts."}
            </span>
          </p>
        </div>
        <ButtonLink
          href={downloads.mapping(result.job_id)}
          icon={FileJson}
          onClick={() => toast("Mapping download started", "info")}
        >
          Download mapping (.json)
        </ButtonLink>
      </div>
      <Tabs
        label="Result details"
        value={tab}
        onChange={setTab}
        items={[
          { id: "mapping", label: "Mapping", icon: TableProperties, count: result.mapping_entries.length },
          { id: "kept", label: "Kept words", icon: ListChecks, count: result.kept_words.length },
          { id: "prompt", label: "AI prompt", icon: MessageSquareText },
        ]}
      />
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === "mapping" && <MappingTable result={result} />}
        {tab === "kept" && <KeptWords result={result} />}
        {tab === "prompt" && <PromptPreview result={result} />}
      </div>
    </Card>
  );
}

function MappingTable({ result }: { result: AnonymizeResponse }) {
  const [q, setQ] = useState("");
  const [cat, setCat] = useState<PhCategory | "all">("all");
  const rows = useMemo(
    () => result.mapping_entries.map((e) => ({ ...e, category: categoryOfPlaceholder(e.placeholder) ?? "object" })),
    [result.mapping_entries],
  );
  const present = CATEGORY_ORDER.filter((c) => rows.some((r) => r.category === c));
  const needle = q.trim().toLowerCase();
  const shown = rows.filter(
    (r) =>
      (cat === "all" || r.category === cat) &&
      (!needle || r.placeholder.toLowerCase().includes(needle) || r.original_token.toLowerCase().includes(needle)),
  );
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 px-4 py-3">
        <div className="relative w-64">
          <Search className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-faint" aria-hidden />
          <TextInput
            aria-label="Search the mapping"
            placeholder="Search placeholder or name"
            className="pl-8"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </div>
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by category">
          <FilterChip active={cat === "all"} onClick={() => setCat("all")}>
            All <span className="font-numeric text-faint">{rows.length}</span>
          </FilterChip>
          {present.map((c) => (
            <FilterChip key={c} active={cat === c} onClick={() => setCat(c)}>
              <span className={cn("dot", `dot-${c}`)} aria-hidden />
              {CATEGORY_LABEL[c]} <span className="font-numeric text-faint">{rows.filter((r) => r.category === c).length}</span>
            </FilterChip>
          ))}
        </div>
      </div>
      <div className="max-h-[420px] overflow-auto border-t border-border-soft">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-surface-muted text-left text-xs uppercase tracking-[0.06em] text-muted">
            <tr>
              <th className="px-4 py-2 font-medium">Placeholder</th>
              <th className="px-4 py-2 font-medium">Original</th>
              <th className="px-4 py-2 font-medium">Kinds</th>
              <th className="px-4 py-2 text-right font-medium">Occurrences</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((e) => (
              <tr key={e.placeholder} className="border-t border-border-soft hover:bg-surface-muted">
                <td className="px-4 py-2">
                  <span className={cn("ph", `ph-${e.category}`, "cursor-text font-mono text-[13px]")}>{e.placeholder}</span>
                </td>
                <td className="px-4 py-2 font-mono text-[13px] break-all text-ink">{e.original_token}</td>
                <td className="px-4 py-2 text-xs text-muted">{e.kinds.join(", ")}</td>
                <td className="font-numeric px-4 py-2 text-right text-muted">{count(e.occurrences)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {shown.length === 0 && (
          <EmptyState icon={Search} title="No match" className="py-8">
            Nothing in this mapping matches your search.
          </EmptyState>
        )}
      </div>
    </div>
  );
}

function FilterChip({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors",
        active ? "border-accent bg-accent-soft text-accent-strong" : "border-border-input text-muted hover:text-ink",
      )}
    >
      {children}
    </button>
  );
}

const REASON_LABEL: Record<string, string> = {
  keyword: "Keywords",
  builtin: "Built-in functions",
  type: "Data types",
  hint: "Hints",
  datepart: "Date parts",
  allowlist: "Allowlist",
  system: "System objects",
  "alias (option)": "Aliases (kept by option)",
};

function KeptWords({ result }: { result: AnonymizeResponse }) {
  const groups = useMemo(() => {
    const g = new Map<string, AnonymizeResponse["kept_words"]>();
    for (const k of result.kept_words) {
      const key = k.reason.split(", ")[0]!;
      g.set(key, [...(g.get(key) ?? []), k]);
    }
    return [...g.entries()].sort((a, b) => b[1].length - a[1].length);
  }, [result.kept_words]);
  return (
    <div className="px-4 py-4">
      <div className="flex gap-3 rounded-lg bg-accent-soft px-3 py-2.5 text-sm text-accent-strong">
        <Eye className="mt-0.5 size-4 shrink-0" aria-hidden />
        <p>
          Please review: these words were left unchanged as T-SQL keywords, built-ins, types, hints or allowlisted names.
          If one is really one of your table or column names, put it in brackets in your script (e.g.{" "}
          <code className="font-mono">[Status]</code>) and anonymize again. Bracketed names are always anonymized.
        </p>
      </div>
      {groups.length === 0 && <p className="mt-4 text-sm text-muted">No words were kept.</p>}
      <div className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {groups.map(([reason, words]) => (
          <div key={reason}>
            <div className="text-xs font-semibold uppercase tracking-[0.06em] text-muted">
              {REASON_LABEL[reason] ?? reason} <span className="font-numeric text-faint">{words.length}</span>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {words.map((k) => (
                <span
                  key={k.word}
                  title={`${k.reason} · ${k.count}×`}
                  className="inline-flex items-center gap-1 rounded-md border border-border bg-surface-muted px-1.5 py-0.5 font-mono text-xs text-ink-soft"
                >
                  {k.word}
                  {k.count > 1 && <span className="text-faint">×{k.count}</span>}
                </span>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function PromptPreview({ result }: { result: AnonymizeResponse }) {
  if (result.prompt_text === null) {
    return (
      <EmptyState icon={KeyRound} title="Blocked by the leak check">
        The prompt is not available because the output still contains original values.
      </EmptyState>
    );
  }
  return (
    <div className="px-4 py-4">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm text-muted">This is exactly what “Copy with AI instructions” puts on your clipboard.</p>
        <CopyButton text={result.prompt_text} label="Copy prompt" size="sm" toastLabel="Prompt copied: paste it into your AI" />
      </div>
      <pre className="mt-3 max-h-[360px] overflow-auto rounded-lg border border-border bg-surface-muted p-4 font-mono text-xs leading-relaxed whitespace-pre-wrap text-ink-soft">
        {result.prompt_text}
      </pre>
    </div>
  );
}
