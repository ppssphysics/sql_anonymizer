"use client";

import { Download, Eraser, FileCode2, MessageSquareText, Sparkles, Upload, Wand2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type DragEvent } from "react";
import { api, downloads, type AnonymizeResponse, type AppConfig, type JobSummary } from "@/lib/api";
import { cn } from "@/lib/cn";
import { count } from "@/lib/format";
import { PageHeader } from "../shell/page-header";
import { WorkflowSteps } from "../shell/workflow-steps";
import { CATEGORY_LABEL, CATEGORY_ORDER, categoryOfPlaceholder } from "../sql/placeholders";
import { SqlEditor, type SqlEditorHandle } from "../sql/sql-editor";
import { Button, ButtonLink } from "../ui/button";
import { Card, CardHeader } from "../ui/card";
import { Chip, Kbd } from "../ui/chip";
import { CopyButton } from "../ui/copy-button";
import { formatBytes } from "../ui/dropzone";
import { EmptyState } from "../ui/empty-state";
import { ErrorAlert } from "../ui/error-alert";
import { useToast } from "../ui/toast";
import { LeakPanel } from "./leak-panel";
import { MappingPanel } from "./mapping-panel";
import { OptionsBar, type AnonymizeOptionsState } from "./options-bar";
import { ResultSummary } from "./result-summary";

const EDITOR_HEIGHT = "h-[clamp(320px,58vh,620px)]";

export function AnonymizeView() {
  const toast = useToast();
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [sql, setSql] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [options, setOptions] = useState<AnonymizeOptionsState>({
    numbers: false,
    aliases: true,
    extraAllowlist: "",
    extendJob: "",
    extendFile: null,
  });
  const [result, setResult] = useState<AnonymizeResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const input = useRef<SqlEditorHandle>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const refreshJobs = useCallback(() => api.jobs("anonymize").then((l) => setJobs(l.items), () => setJobs([])), []);

  useEffect(() => {
    api.config().then(
      (c) => {
        setConfig(c);
        setOptions((o) => ({ ...o, numbers: c.anonymize_numbers, aliases: c.anonymize_aliases }));
      },
      setError,
    );
    void refreshJobs();
  }, [refreshJobs]);

  function takeFile(f: File | null) {
    setFile(f);
    if (fileInput.current) fileInput.current.value = "";
    if (!f) return;
    // Preview only: the server decodes the file itself (UTF-16 / Windows-1252 detection).
    const reader = new FileReader();
    reader.onload = () => typeof reader.result === "string" && setSql(reader.result);
    reader.readAsText(f);
  }

  function onEdit(text: string) {
    setSql(text);
    if (file) setFile(null); // edited by hand: the editor content is now the source
  }

  async function submit() {
    if (busy) return;
    if (!file && !sql.trim()) {
      setError(new Error("Paste a T-SQL script or upload a .sql file first."));
      return;
    }
    const form = new FormData();
    if (file) form.append("sql_file", file);
    else form.append("sql", sql);
    form.append("anonymize_numbers", String(options.numbers));
    form.append("anonymize_aliases", String(options.aliases));
    if (options.extraAllowlist.trim()) form.append("extra_allowlist", options.extraAllowlist);
    if (options.extendFile) form.append("extend_file", options.extendFile);
    else if (options.extendJob) form.append("extend_job", options.extendJob);

    setBusy(true);
    setError(null);
    try {
      const res = await api.anonymize(form);
      setResult(res);
      setSql(res.source_text); // the server-decoded text, also for uploads
      setFile(null);
      if (res.leak_report.ok) toast("Anonymized: no names left in the output");
      void refreshJobs();
    } catch (e) {
      setError(e);
      setResult(null);
    } finally {
      setBusy(false);
    }
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    const f = e.dataTransfer.files?.[0];
    if (f) takeFile(f);
  }

  const lines = sql ? sql.split(/\r\n|\r|\n/).length : 0;
  const ok = result?.leak_report.ok === true && result.anonymized_sql !== null;
  const legend = ok
    ? CATEGORY_ORDER.filter((c) => result!.mapping_entries.some((e) => categoryOfPlaceholder(e.placeholder) === c))
    : [];

  return (
    <>
      <PageHeader
        title="Anonymize a script"
        description="Comments are removed, then every object name, alias, variable and string value is replaced by a placeholder. Paste the result into your AI, then restore the names on the Restore page."
        aside={<WorkflowSteps current={1} />}
      />

      <div className="space-y-4">
        <OptionsBar value={options} onChange={setOptions} config={config} jobs={jobs} />
        <ErrorAlert error={error} onReveal={(l, c) => input.current?.reveal(l, c, 1)} />

        <div className="grid gap-4 lg:grid-cols-2">
          {/* ---------------------------------------------------------------- input */}
          <Card
            className={cn("flex flex-col overflow-hidden transition-shadow", dragging && "ring-2 ring-accent")}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            <CardHeader
              icon={FileCode2}
              title="Your script"
              description={
                file
                  ? `${file.name} · ${formatBytes(file.size)} · decoded on the server`
                  : lines
                    ? `${count(lines)} lines · ${count(sql.length)} characters`
                    : "Paste T-SQL, or drop a .sql / .txt file here"
              }
              actions={
                <>
                  <input
                    ref={fileInput}
                    id="sql_file"
                    type="file"
                    accept=".sql,.txt"
                    aria-label="Upload a .sql or .txt file"
                    className="visually-hidden"
                    onChange={(e) => takeFile(e.target.files?.[0] ?? null)}
                  />
                  <Button size="sm" icon={Upload} onClick={() => fileInput.current?.click()}>
                    Upload
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    icon={Eraser}
                    disabled={!sql && !file}
                    onClick={() => {
                      takeFile(null);
                      setSql("");
                      setResult(null);
                      setError(null);
                    }}
                  >
                    Clear
                  </Button>
                </>
              }
            />
            <div className={cn("relative", EDITOR_HEIGHT)}>
              <SqlEditor
                ref={input}
                label="T-SQL script"
                value={sql}
                onChange={onEdit}
                onSubmit={submit}
                placeholder={"-- Paste your T-SQL here\nSELECT c.CustomerName, SUM(o.Total)\nFROM dbo.Customers c JOIN dbo.Orders o ON o.CustomerId = c.Id\nGROUP BY c.CustomerName;"}
              />
              {dragging && (
                <div className="pointer-events-none absolute inset-0 grid place-items-center bg-accent-soft/80 text-sm font-medium text-accent-strong">
                  Drop the file to load it
                </div>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-3 border-t border-border-soft bg-surface-muted px-4 py-3">
              {result && <Chip tone="neutral">Input: {result.encoding}</Chip>}
              <span className="ml-auto hidden items-center gap-1 text-xs text-muted sm:inline-flex">
                <Kbd>Ctrl</Kbd>/<Kbd>⌘</Kbd>+<Kbd>Enter</Kbd>
              </span>
              <Button variant="primary" size="lg" icon={Wand2} loading={busy} onClick={submit}>
                {busy ? "Anonymizing…" : "Anonymize"}
              </Button>
            </div>
          </Card>

          {/* ---------------------------------------------------------------- output */}
          <Card className="flex flex-col overflow-hidden">
            <CardHeader
              icon={Sparkles}
              title="Anonymized SQL"
              description={ok ? "Hover a placeholder to see the real name it stands for." : "Ready to paste into your AI."}
              actions={
                ok ? (
                  <>
                    <CopyButton size="sm" text={result!.anonymized_sql!} label="Copy" />
                    <ButtonLink
                      size="sm"
                      icon={Download}
                      href={downloads.anonymized(result!.job_id)}
                      onClick={() => toast("Download started", "info")}
                    >
                      .sql
                    </ButtonLink>
                  </>
                ) : undefined
              }
            />
            <div className={cn("relative", EDITOR_HEIGHT)}>
              {result && !ok && <LeakPanel result={result} />}
              {ok && (
                <SqlEditor
                  label="Anonymized SQL"
                  value={result!.anonymized_sql!}
                  readOnly
                  highlightPlaceholders
                  entries={result!.mapping_entries}
                />
              )}
              {!result && (
                <EmptyState icon={Sparkles} title="The anonymized SQL appears here" className="h-full">
                  Table, column and variable names become placeholders such as{" "}
                  <span className="ph ph-object font-mono">tbl_0001</span> or{" "}
                  <span className="ph ph-column font-mono">col_0003</span>, and string values become{" "}
                  <span className="ph ph-string font-mono">&apos;str_0001&apos;</span>.
                </EmptyState>
              )}
              {busy && (
                <div className="absolute inset-0 grid place-items-center bg-surface/70 backdrop-blur-[1px] animate-fade-in">
                  <div className="flex items-center gap-2 text-sm font-medium text-muted">
                    <Wand2 className="size-4 animate-pulse text-accent" aria-hidden />
                    Anonymizing and checking for leaks…
                  </div>
                </div>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2 border-t border-border-soft bg-surface-muted px-4 py-3">
              <div className="flex min-w-0 flex-1 flex-wrap gap-1.5" aria-label="Placeholder colours">
                {legend.map((c) => (
                  <span key={c} className={cn("ph", `ph-${c}`, "cursor-default rounded-full px-2 py-0.5 text-[11px] font-medium")}>
                    {CATEGORY_LABEL[c]}
                  </span>
                ))}
              </div>
              <CopyButton
                variant="primary"
                size="lg"
                icon={MessageSquareText}
                text={ok ? result!.prompt_text! : ""}
                label="Copy with AI instructions"
                toastLabel="Copied with instructions: paste it into your AI"
                disabled={!ok}
              />
            </div>
          </Card>
        </div>

        {result && <ResultSummary result={result} />}
        {result && <MappingPanel result={result} retentionDays={config?.retention_days ?? null} />}
      </div>
    </>
  );
}
